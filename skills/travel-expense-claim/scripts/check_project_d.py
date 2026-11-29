"""Check supplied Project D scenarios and isolated partial-evidence/event variants."""
from copy import deepcopy
import json
from pathlib import Path
import sys

from events import cancellations
from inputs import read_inputs
from run import verify
from workflow import Workflow


def check(root):
    manifest = verify(root)
    batches = {
        i: json.loads((root / "batches" / f"{i}.json").read_text()) for i in manifest["batches"]
    }
    claims = {i: {c["claim_id"]: c for c in s["claims"]} for i, s in batches.items()}
    requests = {i: {r["request_id"]: r for r in s["requests"]} for i, s in batches.items()}

    def outcome(i, key, status, paid, balance):
        c = claims[i][key]
        assert (c["status"], c["paid_cents"], c["balance_cents"]) == (status, paid, balance), c

    assert [len(claims[i]) for i in batches] == [120, 120, 121, 121]
    outcome(1, "C01", "pending", 0, 10000)
    outcome(2, "C01", "closed-reimbursed", 10000, 0)
    assert requests[1]["REQ-C01"]["status"] == "accepted"
    assert requests[2]["REQ-C01"]["status"] == "settled"
    assert len(claims[2]["C01"]["decision_ids"]) == 3
    assert requests[4]["REQ-C01"]["paid_cents"] == 10000
    assert batches[4]["admitted_event_ids"].count("F-C01-1") == 1
    assert len(requests[4]) == 104
    assert len(batches[4]["admitted_event_ids"]) == 219
    assert sum(c["paid_cents"] for c in claims[4].values()) == 1203415

    for key, amount in {
        "C02": 54000, "C03": 20000, "C04": 10000, "C05": 100000, "C06": 100001,
        "C07": 30000, "C11": 6000, "C100": 100000, "C101": 100001,
        "C102": 14999, "C103": 15000, "C104": 15000, "C105": 3999, "C106": 4000,
        "C107": 4000, "C108": 208, "C109": 208, "C110": 2500, "C111": 2500, "C115": 1500,
    }.items():
        outcome(4, key, "closed-reimbursed", amount, 0)
    assert len(claims[4]["C04"]["decision_ids"]) == 2
    assert len(claims[4]["C05"]["decision_ids"]) == 3
    assert len(claims[4]["C06"]["decision_ids"]) == 4
    assert len(claims[4]["C119"]["decision_ids"]) == 3
    assert claims[4]["C119"]["waits"][0]["owner"] == "DIR-01"

    for key, expected in {
        "C08": "settled-merchant", "C10": "late_permit", "C22": "fx", "C23": "cap",
        "C25": "permit_unapproved", "C112": "late_filing", "C113": "filed_before_payment",
        "C114": "settled-merchant", "C116": "cap", "C117": "category",
    }.items():
        outcome(4, key, "held", 0, None)
        assert claims[4][key]["reason"] == expected
    for key, reason in {"C13": "Clean withdrawal", "C14": "Authoritative rejection",
                        "C15": "Zero entitlement", "C118": "Zero entitlement"}.items():
        outcome(4, key, "closed-no-payment", 0, 0)
        assert claims[4][key]["reason"] == reason
        assert f"REQ-{key}" not in requests[4]
    assert claims[4]["C26"]["waits"][0]["kind"] == "approval"

    outcome(1, "C09", "held", 0, None)
    outcome(3, "C09", "pending", 0, 8000)
    assert claims[1]["C09"]["allowed_cents"] == claims[3]["C09"]["allowed_cents"]
    assert (claims[1]["C09"]["trip_id"], claims[3]["C09"]["trip_id"]) == ("T09", "T09B")
    assert set(claims[1]["C09"]["decision_ids"]).isdisjoint(claims[3]["C09"]["decision_ids"])
    outcome(4, "C09", "closed-reimbursed", 8000, 0)
    outcome(1, "C12", "held", 0, None)
    outcome(4, "C12", "closed-reimbursed", 7000, 0)
    assert claims[4]["C12"]["lines"][0]["eligibility_findings"] == ["late_filing"]
    outcome(2, "C16", "pending", 4000, 6000)
    outcome(3, "C16", "closed-reimbursed", 10000, 0)
    outcome(2, "C17", "pending", 0, 10000)
    assert requests[2]["REQ-C17"]["failed"]
    assert not requests[3]["REQ-C17"]["failed"]
    outcome(4, "C17", "closed-reimbursed", 10000, 0)
    outcome(4, "C18", "held", 10000, -10000)
    assert requests[2]["REQ-C18"]["status"] == "cancel-pending"
    assert requests[3]["REQ-C18"]["status"] == "cancelled"
    assert requests[4]["REQ-C18"]["status"] == "cancelled"
    assert requests[4]["REQ-C18"]["trip_id"] == "T18" and claims[4]["C18"]["trip_id"] == "T18B"
    outcome(2, "C19", "closed-reimbursed", 10000, 0)
    outcome(3, "C19", "held", 10000, -2000)
    outcome(4, "C19", "closed-reimbursed", 8000, 0)
    outcome(2, "C20", "held", 11000, -1000)
    outcome(3, "C20", "held", 10000, 0)
    outcome(4, "C20", "closed-reimbursed", 10000, 0)
    outcome(4, "C24", "closed-reimbursed", 5000, 0)
    assert claims[4]["C24"]["lines"][0]["status"] == "excluded"
    assert "REQ-C03" in claims[4]["C24"]["lines"][0]["reason"]
    outcome(2, "C120", "pending", 3000, 4500)
    outcome(3, "C120", "closed-reimbursed", 7500, 0)
    outcome(4, "C121", "closed-reimbursed", 2000, 0)

    processes = {p["cancellation_id"]: p for p in batches[4]["travel_cancellations"]}
    assert processes["TC122"]["financial_status"] == "no-financial-effect"
    assert processes["TC122"]["affected_claim_ids"] == [] and "C122" not in claims[4]
    assert processes["TC122"]["admitted_cancellation_event_ids"] == ["TC122-requested", "TC122-confirmed"]
    assert processes["TC121"]["financial_status"] == "resolved"
    assert processes["TC121"]["target_type"] == "permit"
    assert processes["TC018"]["original_request_ids"] == ["REQ-C18"]
    assert processes["TC018"]["financial_status"] == "unresolved"
    assert processes["TC019"]["financial_status"] == "resolved"
    trips = {r["trip_id"]: r for r in batches[4]["trips"]}
    assert trips["T121"]["status"] == "active"
    assert trips["T122"]["status"] == "cancelled"
    assert trips["T18B"]["status"] == "active"
    permits = {p["permit_id"]: p for p in batches[4]["permits"]}
    assert permits["P121"]["status"] == permits["P122"]["status"] == "cancelled"
    assert permits["P02"]["status"] == "approved" and len(permits["P02"]["decision_ids"]) == 4
    assert permits["P10"]["status"] == "late"
    assert permits["P25"]["status"] == "pending"
    assert batches[4]["budgets"][0]["available_cents"] == 296585

    items = {r["item_id"]: r for r in batches[4]["repair_queue"]}
    first_key = "C08/r1/COST-08/settled-merchant"
    second_key = "C114/r1/COST-114-2/settled-merchant"
    assert items[first_key]["owner"] == "EMP-01" and items[first_key]["status"] == "open"
    assert items[second_key]["owner"] == "EMP-03" and items[second_key]["status"] == "open"
    assert claims[4]["C114"]["lines"][0]["status"] == "supported"
    assert claims[4]["C114"]["lines"][1]["status"] == "unresolved"
    assert any(item["subject"] == "C09" and item.get("updated_batch") == 3 for item in items.values())

    tables, versions, receipts = read_inputs(root, manifest)
    engine = Workflow(tables, versions, receipts, manifest)
    engine.batch(1)
    receipt = receipts["R-COST-08"][0]
    merchant = dict(next(r for r in tables["Merchant payments"] if r["Expense reference"] == "COST-07"))
    merchant.update({"Expense reference": "COST-08", "Receipt reference": "R-COST-08",
                     "Employee ID": receipt["Employee"], "Trip reference": receipt["Trip reference"],
                     "Gross amount": receipt["Gross amount"], "Currency": receipt["Currency"], "row": 207})
    engine.review.merchant["COST-08"].append(merchant)
    updated = {r["item_id"]: r for r in engine.batch(2)["repair_queue"]}
    assert updated[first_key]["status"] == "satisfied"
    assert updated[first_key]["resolution_evidence"] == "Merchant payments row 207"
    assert updated[second_key]["status"] == "open"

    copy_rows = deepcopy(tables["Travel cancellations"])
    next(r for r in copy_rows if r["Cancellation activity reference"] == "TC122-requested")["Arrival batch"] = 3
    assert "TC122-confirmed" in cancellations(engine.review, copy_rows, 2)[1]
    assert "TC122-confirmed" not in cancellations(engine.review, copy_rows, 3)[1]
    next(r for r in copy_rows if r["row"] == 14)["Business reason"] = "Conflicting delivery"
    assert "TC122-confirmed" in cancellations(engine.review, copy_rows, 4)[1]

    event = deepcopy(next(r for r in tables["Finance activity"] if r["Activity reference"] == "F-C01-1"))
    event["Amount (EUR)"] = 200
    engine.finance.admit(event, engine.review.people["EMP-01"], engine.review.clock)
    assert engine.finance.paid("C01") == 10000
    assert "F-C01-1" in engine.finance.problem_claims["C01"]
    print("Project D checks passed across four batches and isolated partial-evidence and conflicting-delivery cases.")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
