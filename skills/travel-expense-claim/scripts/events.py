"""Admit immutable business and Finance deliveries within their arrival boundaries."""
from collections import defaultdict
from datetime import timezone

from inputs import cents


def timestamp(value):
    return value.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z") if value else None


def issue(key, owner, reason, action):
    return dict(record_id=key, reason=reason, owner=owner, resolution_needed=action)


def payload(row):
    return {k: v for k, v in row.items() if k not in {"row", "Arrival batch"}}


def cancellations(review, rows, batch):
    deliveries = {}
    problems = {}
    for row in rows:
        if row["Arrival batch"] > batch:
            continue
        key = row["Cancellation activity reference"]
        if key in deliveries and payload(row) != payload(deliveries[key]):
            problems[key] = issue(key, "Travel Administration", "Conflicting cancellation redelivery", "Confirm original payload")
        deliveries.setdefault(key, row)
    processes = {}
    for row in sorted(deliveries.values(), key=lambda r: (r["Action"] != "requested", r["row"])):
        key = row["Cancellation activity reference"]
        process = row["Cancellation reference"]
        trip = review.trips.get((row["Trip reference"], row["Trip revision"]))
        if not trip:
            problems[key] = issue(key, "Travel Administration", "Unknown cancellation trip revision", "Supply current trip record")
            continue
        person = review.people[trip["Employee ID"]]
        actor = row["Acting employee or supervisor"]
        target = row["Cancelled subject"]
        when = row["Activity time (UTC)"]
        effective = row["Effective time (UTC)"]
        initiation = row["Initiation activity reference"]
        request = processes.get(process)
        valid_target = (target in {"trip", "permit"} and (target != "permit" or trip["Permit reference"])
                        and trip["Permit reference"] == row["Permit reference"]
                        and trip["Permit revision"] == row["Permit revision"])
        if valid_target and when and when.date() <= review.clock:
            if row["Action"] == "requested" and not request and actor == person["Employee ID"] and not initiation and not effective:
                processes[process] = dict(
                    cancellation_id=process, target_type=target, trip_id=trip["Trip reference"],
                    trip_revision=int(trip["Trip revision"]), permit_id=trip["Permit reference"],
                    permit_revision=int(trip["Permit revision"]) if trip["Permit revision"] else None,
                    status="requested", admitted_cancellation_event_ids=[key],
                    requested_at=timestamp(when), confirmed_at=None, effective_at=None,
                    requested_raw=when, confirmed_raw=None, next_owner=person["Supervisor"]
                )
                continue
            if (row["Action"] == "confirmed" and request and request["status"] == "requested"
                and initiation == request["admitted_cancellation_event_ids"][0] and actor == person["Supervisor"]
                and when == effective and when > request["requested_raw"]
                and (target, row["Trip reference"], row["Trip revision"], row["Permit reference"], row["Permit revision"])
                == (request["target_type"], request["trip_id"], request["trip_revision"],
                    request["permit_id"], request["permit_revision"])):
                request.update(status="confirmed", confirmed_at=timestamp(when), effective_at=timestamp(when), confirmed_raw=when)
                request["admitted_cancellation_event_ids"].append(key)
                continue
        problems[key] = issue(key, person["Supervisor"], "Unmatched or invalid cancellation delivery",
                              "Supply matching initiation, target, actor and effective time")
    return list(processes.values()), problems


class Finance:
    def __init__(self):
        self.requests = {}
        self.events = {}
        self.failures = {}
        self.problem_claims = defaultdict(set)
        self.transfers = {}
        self.refunds = defaultdict(int)

    def for_claim(self, claim):
        return [r for r in self.requests.values() if r["claim_id"] == claim]

    def paid(self, claim):
        return sum(r["paid_cents"] for r in self.for_claim(claim))

    def propose(self, claim, amount, payee, decision_ids, cost_ids, budget_key):
        base = f"REQ-{claim['id']}"
        key = base if base not in self.requests else f"{base}-R{claim['revision']}"
        return self.requests.setdefault(key, dict(
            request_id=key, claim_id=claim["id"], revision=claim["revision"],
            amount_cents=amount, original_amount_cents=amount, payee=payee, currency="EUR",
            status="proposed", decision_ids=decision_ids, cost_ids=cost_ids, budget_key=budget_key,
            trip_id=claim["trip"], trip_revision=claim["trip_revision"],
            paid_cents=0, accepted_at=None, resolved_at=None, resolution_cents=None,
            finance_officer=None, requires_resolution=False, failed=False
        ))

    def admit(self, row, person, clock):
        key = row["Activity reference"]
        claim = row["Claim reference"]
        if key in self.events and payload(self.events[key]) == payload(row):
            return
        request = self.requests.get(row["Request reference"])
        action = row["Activity type"]
        when = row["Activity time (UTC)"]
        amount = cents(row["Amount (EUR)"]) if row["Amount (EUR)"] is not None else None
        obligation = cents(row["Obligation (EUR)"]) if row["Obligation (EUR)"] is not None else None

        def fail(reason):
            self.failures[key] = issue(key, person["Finance officer"] if person else "Finance",
                                       reason, f"Reconcile Finance activity row {row['row']}")
            self.problem_claims[claim].add(key)

        if key in self.events:
            fail("Conflicting Finance event payload")
            return
        officer = request["finance_officer"] if request else None
        if (not request or not person or request["claim_id"] != claim
            or row["Finance officer"] != (officer or person["Finance officer"])
            or row["Payee ID"] != request["payee"] or row["Currency"] != "EUR"
            or not when or when.date() > clock or not row["Reason"]):
            fail("Unmatched Finance request, actor, payee, currency or time")
            return
        if action == "accepted" and request["status"] == "proposed" and obligation == request["amount_cents"]:
            request.update(status="accepted", accepted_at=timestamp(when), finance_officer=row["Finance officer"])
        elif not request["accepted_at"] or timestamp(when) < request["accepted_at"]:
            fail("Finance effect lacks earlier acceptance")
            return
        elif action == "settled" and amount is not None and amount > 0 and not request["failed"]:
            request["requires_resolution"] |= request["status"] == "cancelled"
            request["paid_cents"] += amount
            self.transfers[key] = (request["request_id"], amount, when)
            request["requires_resolution"] |= request["paid_cents"] > request["amount_cents"]
            if request["status"] not in {"cancelled", "cancel-pending"}:
                request["status"] = "settled" if request["paid_cents"] >= request["amount_cents"] else "dispatched"
        elif action == "refund":
            prior = row["Original activity reference"]
            transfer = self.transfers.get(prior)
            if (not transfer or transfer[0] != request["request_id"] or when < transfer[2]
                or amount is None or not 0 < amount <= transfer[1] - self.refunds[prior]):
                fail("Refund lacks a compatible prior settlement or exceeds unrecovered amount")
                return
            self.refunds[prior] += amount
            request["paid_cents"] -= amount
        elif action == "failed":
            request.update(status="held", failed=True)
        elif action == "retry_authorized" and request["failed"]:
            request.update(status="dispatched", failed=False)
        elif action == "cancellation_requested" and request["status"] != "cancelled":
            request["status"] = "cancel-pending"
        elif action == "cancelled":
            request["status"] = "cancelled"
        elif action == "adjustment" and obligation is not None and obligation >= 0:
            request.update(amount_cents=obligation, requires_resolution=True, resolved_at=None, resolution_cents=None)
        elif action == "resolution" and obligation == request["amount_cents"] and request["paid_cents"] == obligation:
            request.update(resolved_at=timestamp(when), resolution_cents=obligation, status="settled")
        else:
            fail("Finance event inconsistent with the request state or money")
            return
        self.events[key] = row
