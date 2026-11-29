"""Deterministic batch projection. Human decisions enter only through retained records."""
from collections import defaultdict

from events import Finance, cancellations, issue
from inputs import cents
from review import Review, ROLES


class Workflow:
    def __init__(self, tables, versions, receipts, manifest):
        self.review = Review(tables, receipts, manifest)
        self.tables = tables
        self.versions = versions
        self.finance = Finance()
        self.queue = {}

    def permits(self, batch, processes):
        result = {}
        for key, trip in self.review.trips.items():
            permit = trip["Permit reference"]
            if not permit:
                continue
            person = self.review.people[trip["Employee ID"]]
            revision = int(trip["Permit revision"])
            missing, ids, invalid, returns, rejection, approved = self.review.decisions_for(
                "permit", permit, revision, trip, person, cents(trip["Estimate (EUR)"]), batch)
            stop = next((p for p in processes if (p["trip_id"], p["trip_revision"]) == key), None)
            commit = trip["First commitment date"]
            if missing or rejection:
                qualification = "permit_unapproved"
            elif commit and max(approved.values()).date() >= commit.date():
                qualification = "late_permit"
            else:
                qualification = None
            result[key] = dict(permit_id=permit, revision=revision, trip_id=key[0], trip_revision=key[1],
                               estimate_cents=cents(trip["Estimate (EUR)"]), decision_ids=ids,
                               invalid_decision_ids=invalid, authority_finding=qualification,
                               status=("cancelled" if stop["status"] == "confirmed" else "cancel-pending") if stop
                               else "rejected" if rejection else "returned" if returns
                               else "pending" if missing else "late" if qualification else "approved",
                               waits=[dict(role=role, owner=person[ROLES[role]]) for role in sorted(missing)],
                               returns=[dict(id=r["Decision reference"], owner=r["Reviewer"],
                                             action=r["Repair requested"] or r["Reason"],
                                             row=r["row"]) for r in returns])
        return result

    def active(self, batch):
        active = {}
        for key, history in self.versions.items():
            available = [r for r in history if r["batch"] <= batch]
            if available:
                active[key] = max(available, key=lambda r: r["revision"])
        return active

    def case(self, raw, batch, permits, processes):
        claim_id = raw["id"]
        person = self.review.people[raw["employee"]]
        trip = self.review.trips[(raw["trip"], raw["trip_revision"])]
        target = (raw["trip"], raw["trip_revision"])
        stop = next((p for p in processes if (p["trip_id"], p["trip_revision"]) == target), None)
        permit = permits.get(target)
        requests = self.finance.for_claim(claim_id)
        prepaid = {cost: request["request_id"] for request in self.finance.requests.values()
                   if claim_id != request["claim_id"] and request["accepted_at"]
                   and (request["status"] != "cancelled" or request["paid_cents"])
                   for cost in request["cost_ids"]}
        lines = self.review.lines_for(raw, trip, person, permit["authority_finding"] if permit else None, stop, prepaid)
        allowed = (sum(line["allowed_cents"] for line in lines)
                   if all(line["allowed_cents"] is not None for line in lines) else None)
        missing, decisions, invalid, returned, rejected, approved = self.review.decisions_for(
            "claim", claim_id, raw["revision"], trip, person, allowed, batch,
            expenses=[line["cost"] for line in raw["lines"]],
            cancellation=stop if stop and stop["status"] == "confirmed" else None)
        paid = self.finance.paid(claim_id)
        finance_owner = person["Finance officer"]
        accepted = [request for request in requests if request["accepted_at"]]
        authorized = sum(request["amount_cents"] for request in accepted if request["status"] != "cancelled") if accepted else None
        if not accepted and not missing and not returned and not rejected and not stop:
            authorized = allowed
        open_requests = [r for r in requests if r["accepted_at"] and r["status"] != "cancelled"]
        historical = [r for r in requests if r["accepted_at"] and r["revision"] != raw["revision"]]
        changed_requests = [r for r in requests if r["accepted_at"] and stop and stop["confirmed_at"]
                            and stop["confirmed_at"] >= r["accepted_at"]]
        needs_resolution = [r for r in requests if r["requires_resolution"] or r in changed_requests
                            or r in historical and r["status"] != "cancelled"]
        unresolved = [r for r in needs_resolution if r["resolution_cents"] != allowed or not r["resolved_at"]
                      or (approved and r["resolved_at"] < max(t.isoformat() + "Z" for t in approved.values()))
                      or (stop and stop["confirmed_at"] and r["resolved_at"] < stop["confirmed_at"])]
        old_live = any(r["revision"] != raw["revision"] and r["resolved_at"] is None for r in open_requests)
        issues = []
        repairs = []
        waits = []
        for line in lines:
            for kind, owner, action in line.pop("findings"):
                key = f"{claim_id}/r{raw['revision']}/{line['cost_id']}/{kind}"
                issues.append(issue(key, owner, kind, action))
                if kind in {"receipt", "settled-merchant"}:
                    repairs.append(dict(item_id=key, subject=claim_id, revision=raw["revision"],
                                        cost_id=line["cost_id"], kind=kind, owner=owner, next_action=action,
                                        evidence=f"{raw['source']} p. {raw['page']}; Merchant payments; Receipts"))
        for r in returned:
            key = f"{claim_id}/r{raw['revision']}/return/{r['Decision reference']}"
            owner = raw["employee"] if "employee" in (r["Repair requested"] or "").lower() or "evidence" in (r["Repair requested"] or "").lower() else r["Reviewer"]
            action = r["Repair requested"] or r["Reason"]
            issues.append(issue(key, owner, r["Reason"], action))
            repairs.append(dict(item_id=key, subject=claim_id, revision=raw["revision"], cost_id=None,
                                kind="return", owner=owner, next_action=action,
                                evidence=f"Review ledger row {r['row']}"))
        status = "pending"
        owner = finance_owner
        reason = "Awaiting confirmed Finance payment outcome"
        if self.finance.problem_claims[claim_id]:
            status, reason = "held", "Unmatched or conflicting Finance activity"
        elif paid and (allowed is not None and paid > allowed or any(r["status"] == "cancelled" and r["paid_cents"] for r in requests)):
            status, reason = "held", "Overpayment or late transfer on a cancelled request"
        elif issues:
            status, owner, reason = "held", issues[0]["owner"], issues[0]["reason"]
        elif stop and stop["status"] == "requested":
            status, owner, reason = "held", stop["next_owner"], "Awaiting supervisor cancellation decision"
        elif rejected or raw["status"] == "withdrawn" or allowed == 0:
            if paid or open_requests:
                status, reason = "held", "Non-payment closure requires Finance reconciliation"
            else:
                status, owner, reason = "closed-no-payment", None, ("Authoritative rejection" if rejected else
                                            "Clean withdrawal" if raw["status"] == "withdrawn" else "Zero entitlement")
        elif missing:
            role = next(role for role in ROLES if role in missing)
            owner, reason = person[ROLES[role]], f"Awaiting {role} decision"
            if unresolved or old_live:
                status, owner, reason = "held", finance_owner, "Prior accepted obligation requires Finance resolution"
        elif unresolved or old_live:
            status, reason = "held", "Prior accepted obligation requires Finance resolution"
        elif allowed is not None and allowed > 0 and paid == allowed:
            status, owner, reason = "closed-reimbursed", None, "Current entitlement equals confirmed net payment"
        elif not open_requests:
            status, reason = "ready", "Eligible for local Finance proposal"
        if status == "closed-no-payment":
            authorized = 0
        if status in {"ready", "closed-reimbursed"}:
            authorized = allowed
        if status == "held" and not issues:
            issues.append(issue(f"{claim_id}/r{raw['revision']}/hold", owner, reason, "Obtain the named authority's current evidence or resolution"))
        if missing and not repairs and not issues and status == "pending":
            waits.append(dict(kind="approval", owner=owner, fact=reason))
        if status in {"pending", "ready"} and not missing:
            waits.append(dict(kind="payment", owner=owner, fact=reason))
        if any(r["failed"] for r in requests):
            reason = "Awaiting Finance retry authorization"
            waits = [dict(kind="payment", owner=finance_owner, fact=reason)]
        return dict(claim_id=claim_id, revision=raw["revision"], trip_id=raw["trip"],
                    trip_revision=raw["trip_revision"], status=status, lines=lines, allowed_cents=allowed,
                    paid_cents=paid, authorized_cents=authorized,
                    balance_cents=authorized-paid if authorized is not None else None,
                    decision_ids=decisions, invalid_decision_ids=invalid, next_owner=owner, reason=reason,
                    source_locator=f"{raw['source']} p. {raw['page']}", waits=waits), issues, repairs

    def batch(self, batch):
        active = self.active(batch)
        processes, cancellation_issues = cancellations(self.review, self.tables["Travel cancellations"], batch)
        permits = self.permits(batch, processes)
        for key, raw in sorted(active.items()):
            view, _, _ = self.case(raw, batch, permits, processes)
            if view["status"] != "ready":
                continue
            person = self.review.people[raw["employee"]]
            if any(r["revision"] == raw["revision"] for r in self.finance.for_claim(key)):
                continue
            self.finance.propose(raw, view["allowed_cents"], person["Payee ID"], view["decision_ids"],
                                 [r["cost_id"] for r in view["lines"] if r["status"] == "supported"],
                                 [person[key] for key in ("Department", "Project", "Budget period")])
        rows = [r for r in self.tables["Finance activity"] if r["Arrival batch"] == batch]
        for row in sorted(rows, key=lambda r: (r["Activity time (UTC)"], r["row"])):
            raw = active.get(row["Claim reference"])
            self.finance.admit(row, self.review.people[raw["employee"]] if raw else None, self.review.clock)
        views = {}
        issues = list(cancellation_issues.values()) + list(self.finance.failures.values())
        repairs = {}
        for key, raw in sorted(active.items()):
            view, findings, items = self.case(raw, batch, permits, processes)
            views[key] = view
            issues.extend(findings)
            repairs.update((item["item_id"], item) for item in items)
        for permit in permits.values():
            for item in permit["returns"]:
                key = f"{permit['permit_id']}/r{permit['revision']}/return/{item['id']}"
                repairs[key] = dict(item_id=key, subject=permit["permit_id"], revision=permit["revision"],
                                    cost_id=None, owner=item["owner"], kind="return", next_action=item["action"],
                                    evidence=f"Review ledger row {item['row']}")
        self.update_queue(repairs, views, batch)
        for process in processes:
            process.pop("requested_raw")
            process.pop("confirmed_raw")
            target = (process["trip_id"], process["trip_revision"])
            affected = sorted(key for key, history in self.versions.items()
                              if any((r["trip"], r["trip_revision"]) == target and r["batch"] <= batch for r in history))
            original = [r for r in self.finance.requests.values() if (r["trip_id"], r["trip_revision"]) == target
                        and r["accepted_at"] and (not process["confirmed_at"] or r["accepted_at"] <= process["confirmed_at"])]
            case_issues = [i["record_id"] for i in issues if any(i["record_id"].startswith(key + "/") or
                           i["record_id"] in self.finance.problem_claims[key] for key in affected)]
            case_issues.extend(key for key in cancellation_issues
                               if any(r["Cancellation activity reference"] == key and r["Cancellation reference"] == process["cancellation_id"]
                                      for r in self.tables["Travel cancellations"]))
            resolved = bool(affected) and not case_issues and all(views[key]["status"].startswith("closed") for key in affected)
            if process["status"] == "requested":
                status, reason = "unresolved", "Awaiting supervisor confirmation"
            elif not affected and not original and not case_issues:
                status, reason = "no-financial-effect", "Confirmed without affected claim or reimbursement obligation"
            elif resolved:
                status, reason = "resolved", "Confirmed cancellation and financial consequence reconciled"
            else:
                status, reason = "unresolved", "Confirmed cancellation with outstanding financial or evidence work"
            if status != "unresolved":
                process["next_owner"] = None
            elif process["status"] == "confirmed":
                person = self.review.people[self.review.trips[target]["Employee ID"]]
                process["next_owner"] = person["Finance officer"]
            process.update(affected_claim_ids=affected, original_request_ids=[r["request_id"] for r in original],
                           issue_record_ids=sorted(set(case_issues)), financial_status=status, reason=reason)
        return dict(claims=list(views.values()), requests=list(self.finance.requests.values()), travel_cancellations=processes,
                    admitted_event_ids=sorted(self.finance.events), issues=issues, permits=list(permits.values()),
                    repair_queue=list(self.queue.values()), budgets=self.budgets(),
                    trips=[dict(trip_id=key[0], revision=int(key[1]), employee=row["Employee ID"],
                                permit_id=row["Permit reference"], status=self.trip_status(key, processes))
                           for key, row in self.review.trips.items()],
                    claim_revision_history=[dict(claim_id=r["id"], revision=r["revision"], trip_id=r["trip"],
                                                trip_revision=r["trip_revision"], source=f"{r['source']} p. {r['page']}")
                                            for history in self.versions.values() for r in history if r["batch"] <= batch])

    @staticmethod
    def trip_status(key, processes):
        for process in processes:
            if (process["trip_id"], process["trip_revision"]) != key:
                continue
            if process["target_type"] == "trip" and process["status"] == "confirmed":
                return "cancelled"
            if process["status"] == "requested":
                return "arrangements-paused"
        return "active"

    def update_queue(self, repairs, views, batch):
        for key, item in repairs.items():
            self.queue.setdefault(key, dict(item, opened_batch=batch, status="open"))
        for key, item in self.queue.items():
            if key in repairs or item["status"] != "open":
                continue
            view = views.get(item["subject"])
            if not view:
                continue
            line = next((line for line in view["lines"] if line["cost_id"] == item["cost_id"]), None)
            locator = (line["merchant_row"] if item["kind"] == "settled-merchant" else line["receipt_page"]) if line else None
            if locator:
                label = "Merchant payments row" if item["kind"] == "settled-merchant" else "Receipts page"
                item.update(status="satisfied", updated_batch=batch, resolution_evidence=f"{label} {locator}")
            elif item["kind"] == "return" and view["revision"] == item["revision"]:
                if view["status"] != "held" and view["decision_ids"]:
                    item.update(status="satisfied", updated_batch=batch,
                                resolution_evidence="Current review ledger decisions: " + ", ".join(view["decision_ids"]))
            elif view["revision"] != item["revision"]:
                item.update(status="superseded", updated_batch=batch, resolution_evidence=view["source_locator"])

    def budgets(self):
        budgets = defaultdict(lambda: dict(allocated_cents=0, settled_cents=0, committed_remaining_cents=0))
        for row in self.review.budget:
            key = tuple(row[name] for name in ("Department", "Project", "Budget period"))
            entry = budgets[key]
            amount = cents(row["Allocation or commitment (EUR)"])
            if row["Entry type"] == "allocation":
                entry["allocated_cents"] += amount
            else:
                paid = cents(row["Settled (EUR)"]) - cents(row["Refunded (EUR)"])
                entry["settled_cents"] += paid
                entry["committed_remaining_cents"] += max(0, amount - paid)
        for r in self.finance.requests.values():
            if not r["accepted_at"]:
                continue
            entry = budgets[tuple(r["budget_key"])]
            entry["settled_cents"] += r["paid_cents"]
            if r["status"] != "cancelled":
                entry["committed_remaining_cents"] += max(0, r["amount_cents"] - r["paid_cents"])
        return [dict(values, ledger=key, available_cents=values["allocated_cents"] - values["settled_cents"]
                     - values["committed_remaining_cents"]) for key, values in sorted(budgets.items())]
