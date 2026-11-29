---
name: travel-expense-claim
description: Review Alderbridge Consulting travel expense claims, trip permissions and cancellations across source arrival batches. Use for evidence matching, review validation, reimbursement reconciliation, local repair queues, batch handoff, or offline replay.
---

# Travel expense claims

Read the repository [README](../../README.md) for exact commands, the source locations, and retry behavior. Read [fixed-source-manifest.json](fixed-source-manifest.json) before each fresh run for the approved locations, case clock, and arrival batches. Record actual UTC observations during acquisition. The runner then writes `sources.json` with what it used, including observed versions and retained-content hashes.

1. Open all five native locations and export the full workbook and three PDFs. Retain the entire Notion policy text as displayed and record source errors or partial access. Use a fresh run ID. Use retained inputs only for labeled offline replay.
2. Run the script through all authorized arrival batches. Check the schema, predecessor hashes, source bindings, claim line evidence, and Finance and cancellation identities. Read the final report before handing off.
3. Work on independent claims and travel cancellations when individual evidence is missing. Recompute and require current approvals after any material revision, including when the amount is unchanged. Keep historical obligations available for reconciliation.
4. Track each repair by subject, revision, cost or decision, evidence kind, owner and next action. Close only the item matched by newly received evidence. Keep routine approval and Finance waits on their own records.
5. Use supplied authorized replies and Finance events. Prepare local proposals and repair work. Employees, supervisors, reviewers and Finance retain their authority. Send no requests, book no travel and move no money.
6. Preserve sealed runs on retry. Use a new linked run for changed output and label a replay that uses retained inputs. Report the affected scope and owner when a source or evidence is missing. Import later authorized arrivals via a new versioned source package and replay the retained history up to the new arrival boundary.
