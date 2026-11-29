"""Current entitlement and human review validation."""
from calendar import monthrange
from collections import defaultdict
from datetime import date
from decimal import Decimal

from inputs import cents, money, split

ROLES = {
    "administration": "Administration reviewer",
    "budget_owner": "Budget owner",
    "supervisor": "Supervisor",
    "director": "Director",
}


def deadline(end):
    year, month = divmod(end.year * 12 + end.month + 1, 12)
    return date(year, month + 1, min(end.day, monthrange(year, month + 1)[1]))


class Review:
    def __init__(self, tables, receipts, manifest):
        self.people = {r["Employee ID"]: r for r in tables["People"]}
        self.trips = {(r["Trip reference"], r["Trip revision"]): r for r in tables["Trips"]}
        self.merchant = defaultdict(list)
        for r in tables["Merchant payments"]:
            self.merchant[r["Expense reference"]].append(r)
        self.rates = {(r["Rate date"].date(), r["Currency"]): r for r in tables["FX"]}
        self.caps = tables["Caps"]
        self.budget = tables["Budget"]
        self.decisions = defaultdict(list)
        for r in tables["Review ledger"]:
            self.decisions[(r["Subject type"], r["Subject reference"], r["Revision"])].append(r)
        self.packets = {r["Decision reference"]: r for r in tables["Review packets"]}
        self.receipts = receipts
        self.policy = manifest["policy_version"]
        self.version = manifest["source_version"]
        self.clock = date.fromisoformat(manifest["case_clock"]["date"])

    def decisions_for(self, kind, subject, revision, trip, person, total, batch,
                      expenses=None, cancellation=None):
        roles = set(ROLES) if total is not None and total > 100000 else set(ROLES) - {"director"}
        approved = {}
        admitted = []
        rejected = []
        returns = {}
        denial = None
        rows = self.decisions[(kind, subject, revision)]
        for r in sorted(rows, key=lambda item: (item["Arrival batch"], item["Decision time (UTC)"], item["row"])):
            if r["Arrival batch"] > batch:
                continue
            key = r["Decision reference"]
            packet = self.packets.get(key, {})
            replied = set(split(r["Review roles"]))
            if (not replied or not replied <= ROLES.keys()
                or len(replied) > 1 and replied != {"budget_owner", "supervisor"}
                or any(person[ROLES[role]] != r["Reviewer"] for role in replied)
                or packet.get("Employee ID") != person["Employee ID"]
                or packet.get("Trip reference") != trip["Trip reference"]
                or packet.get("Trip revision") != trip["Trip revision"]
                or packet.get("Permit reference") != trip["Permit reference"]
                or packet.get("Permit revision") != trip["Permit revision"]
                or packet.get("Policy revision") != self.policy
                or not {self.policy, self.version} <= set(split(r["Source revisions"]))
                or not r["Decision time (UTC)"] or r["Decision time (UTC)"].date() > self.clock
                or kind == "permit" and packet.get("Reviewed estimate (EUR)") != trip["Estimate (EUR)"]
                or expenses is not None and set(expenses) != set(split(packet.get("Expense references")))
                or cancellation and (cancellation["cancellation_id"] not in split(packet.get("Travel cancellation references"))
                                     or r["Decision time (UTC)"] < cancellation["confirmed_raw"])):
                rejected.append(key)
                continue
            admitted.append(key)
            if r["Outcome"] == "reject":
                denial = r
            for role in replied:
                if r["Outcome"] == "approve":
                    approved[role] = r["Decision time (UTC)"]
                    returns.pop(role, None)
                elif r["Outcome"] == "return":
                    approved.pop(role, None)
                    returns[role] = r
        return roles - approved.keys(), admitted, rejected, list({r["row"]: r for r in returns.values()}.values()), denial, approved

    def lines_for(self, claim, trip, person, permit_finding, cancellation, prepaid):
        results = []
        for line in claim["lines"]:
            cost = line["cost"]
            source_ids = ["policy", claim["source"], "registers"]
            findings = []
            matching_receipts = self.receipts.get(line["receipt"], [])
            expected = (cost, claim["employee"], claim["trip"], line["currency"], line["gross"])
            receipt = matching_receipts[0] if len(matching_receipts) == 1 else None
            if not receipt or (
                receipt["Expense reference"], receipt["Employee"], receipt["Trip reference"],
                receipt["Currency"], money(receipt["Gross amount"])
            ) != expected:
                findings.append(("receipt", claim["employee"], f"Supply matching receipt {line['receipt']}"))
                receipt = None
            if matching_receipts:
                source_ids.append("receipts")
            merchants = [m for m in self.merchant[cost] if m["Payment status"] == "settled"
                         and (m["Expense reference"], m["Employee ID"], m["Trip reference"],
                              m["Currency"], money(m["Gross amount"])) == expected
                         and m["Receipt reference"] == line["receipt"]]
            merchant = merchants[0] if len(merchants) == 1 else None
            if not merchant:
                findings.append(("settled-merchant", claim["employee"], f"Supply settled merchant proof for {cost}"))
            filed = date.fromisoformat(line["filed"])
            paid_date = merchant["Paid date"].date() if merchant else None
            if paid_date and filed < paid_date:
                findings.append(("filed_before_payment", person["Administration reviewer"], "Verify original filing and payment dates"))
            eligibility = []
            if filed > deadline(trip["End date"].date()):
                eligibility.append("late_filing")
            if permit_finding:
                eligibility.append(permit_finding)
            if cancellation and cancellation["status"] == "confirmed":
                eligibility.append("travel_cancellation")
                if paid_date and paid_date >= cancellation["confirmed_raw"].date():
                    findings.append(("cancellation_timing", person["Finance officer"], "Verify whether payment preceded cancellation"))
            allowed = None
            category = receipt.get("Category") if receipt else None
            if category and category not in {"personal", "transport", "conference", "lodging", "meals"}:
                findings.append(("category", person["Administration reviewer"], "Resolve expense category"))
            if receipt and merchant:
                rate = Decimal(1) if line["currency"] == "EUR" else None
                rate_row = self.rates.get((paid_date, line["currency"]))
                if rate_row:
                    rate = money(rate_row["EUR per currency unit"])
                if rate is None:
                    findings.append(("fx", person["Finance officer"], "Supply payment-date EUR exchange rate"))
                original = line["gross"]
                if not paid_date.year == self.clock.year or paid_date > self.clock:
                    findings.append(("policy_date", person["Administration reviewer"], "Verify applicable policy date"))
                if category in {"lodging", "meals"}:
                    caps = [c for c in self.caps if (c["Destination"], c["Category"], c["Currency"])
                            == (trip["Destination"], category, line["currency"])
                            and c["Effective from"].date() <= paid_date <= c["Effective to"].date()]
                    units = receipt["Documented units"]
                    if len(caps) == 1 and units.isdecimal() and int(units) > 0:
                        original = min(original, money(caps[0]["Amount per unit"]) * int(units))
                    else:
                        findings.append(("cap", person["Finance officer"], "Supply applicable cap and documented units"))
                if category == "personal":
                    original = Decimal(0)
                exception = claim["exception"]
                covered = set()
                valid = (exception.get("Authorizing Finance officer") == person["Finance officer"]
                         and exception.get("Applies to claim") == claim["id"]
                         and exception.get("Applies to revision") == str(claim["revision"])
                         and exception.get("Expense reference") == cost
                         and exception.get("Exception reason"))
                if valid and category != "personal":
                    covered = {value.strip().lower().replace(" ", "_")
                               for value in exception.get("Covered issues", "").split(",")}
                    if not cancellation or exception.get("Travel cancellation reference") != cancellation["cancellation_id"]:
                        covered.discard("travel_cancellation")
                    original = money(exception["Allowed original amount"])
                    if original < 0:
                        findings.append(("exception", person["Finance officer"], "Correct invalid exception amount"))
                if category != "personal":
                    findings.extend((issue, person["Finance officer"], f"Provide applicable disposition for {issue}")
                                    for issue in eligibility if issue not in covered)
                if rate is not None:
                    allowed = cents(original * rate)
            excluded = category == "personal" or cost in prepaid
            status = "unresolved" if findings else "excluded" if excluded else "supported"
            reason = (", ".join(f[0] for f in findings) if findings else
                      f"Linked prior obligation {prepaid[cost]}" if cost in prepaid else
                      "Personal purchase" if excluded else "Supported by receipt and settled merchant proof")
            results.append(dict(
                cost_id=cost, source_ids=source_ids, status=status,
                allowed_cents=None if findings else 0 if excluded else allowed, reason=reason,
                calculated_cents=allowed,
                findings=findings, eligibility_findings=eligibility,
                exception_locator=f"{claim['source']} p. {claim['page']}" if valid_exception(claim, cost) else None,
                receipt_page=receipt["page"] if receipt else None,
                merchant_row=merchant["row"] if merchant else None
            ))
        return results


def valid_exception(claim, cost):
    return claim["exception"].get("Expense reference") == cost and claim["exception"].get("Authorizing Finance officer")
