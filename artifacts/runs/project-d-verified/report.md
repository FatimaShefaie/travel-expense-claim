# Travel reimbursement handoff — project-d-verified

Case clock 2026-11-15 (Europe/Amsterdam).
Retained sources and hashes are listed in [sources.json](sources.json).
Revised projection linked to [prior run project-d-primary](../project-d-primary/sources.json).
Each linked snapshot includes decisions, permit state, claims, Finance requests, budgets and repair work.

## Results by batch

- [Batch 1](batches/1.json) — 120 changed claims; 4 closed-no-payment, 14 held, 102 pending
- [Batch 2](batches/2.json) — 101 changed claims; 4 closed-no-payment, 95 closed-reimbursed, 16 held, 5 pending
- [Batch 3](batches/3.json) — 10 changed claims; 4 closed-no-payment, 96 closed-reimbursed, 13 held, 8 pending
  - C09 r2 pending (paid 0, balance 8000)
  - C12 r2 pending (paid 0, balance 7000)
  - C120 r1 closed-reimbursed (paid 7500, balance 0)
  - C121 r2 pending (paid 0, balance 2000)
  - C16 r1 closed-reimbursed (paid 10000, balance 0)
  - C17 r1 pending (paid 0, balance 10000)
  - C18 r2 pending (paid 0, balance 0)
  - C19 r2 held (paid 10000, balance -2000)
  - C20 r1 held (paid 10000, balance 0)
  - C24 r1 pending (paid 0, balance 5000)
- [Batch 4](batches/4.json) — 8 changed claims; 4 closed-no-payment, 103 closed-reimbursed, 12 held, 2 pending
  - C09 r2 closed-reimbursed (paid 8000, balance 0)
  - C12 r2 closed-reimbursed (paid 7000, balance 0)
  - C121 r2 closed-reimbursed (paid 2000, balance 0)
  - C17 r1 closed-reimbursed (paid 10000, balance 0)
  - C18 r2 held (paid 10000, balance -10000)
  - C19 r3 closed-reimbursed (paid 8000, balance 0)
  - C20 r1 closed-reimbursed (paid 10000, balance 0)
  - C24 r1 closed-reimbursed (paid 5000, balance 0)

## Current amounts and owners

121 current claims; 103 closed reimbursed; 4 closed without payment.
Confirmed net paid across claims is 1203415 EUR cents.
Amounts and complete per-claim balances are in [claims.csv](claims.csv). Unknown balances are blank.

| Claim | Status | Allowed cents | Paid cents | Balance cents | Owner | Next step |
|---|---|---:|---:|---:|---|---|
| C08 r1 | held | None | 0 | None | EMP-01 | settled-merchant |
| C10 r1 | held | None | 0 | None | FIN-01 | late_permit |
| C112 r1 | held | None | 0 | None | FIN-01 | late_filing |
| C113 r1 | held | None | 0 | None | ADMIN-01 | filed_before_payment |
| C114 r1 | held | None | 0 | None | EMP-03 | settled-merchant |
| C116 r1 | held | None | 0 | None | FIN-01 | cap |
| C117 r1 | held | None | 0 | None | ADMIN-01 | category |
| C119 r1 | pending | 100001 | 0 | None | DIR-01 | Awaiting director decision |
| C18 r2 | held | 10000 | 10000 | -10000 | FIN-01 | Overpayment or late transfer on a cancelled request |
| C21 r1 | held | 8000 | 0 | None | LEAD-01 | Budget owner requests a funding review before committing. |
| C22 r1 | held | None | 0 | None | FIN-01 | fx |
| C23 r1 | held | None | 0 | None | FIN-01 | cap |
| C25 r1 | held | None | 0 | None | FIN-01 | permit_unapproved |
| C26 r1 | pending | 10000 | 0 | None | ADMIN-01 | Awaiting administration decision |

## Trip and permit cancellations

- **TC122** trip T122 r1 — confirmed, no-financial-effect. Confirmed without affected claim or reimbursement obligation. Claims none; original requests none; owner none.
- **TC121** permit T121 r1 — confirmed, resolved. Confirmed cancellation and financial consequence reconciled. Claims C121; original requests none; owner none.
- **TC018** trip T18 r1 — confirmed, unresolved. Confirmed cancellation with outstanding financial or evidence work. Claims C18; original requests REQ-C18; owner FIN-01.
- **TC019** trip T19 r1 — confirmed, resolved. Confirmed cancellation and financial consequence reconciled. Claims C19; original requests REQ-C19; owner none.

## Repair queue

- **C08/r1/COST-08/settled-merchant** — open, opened in batch 1; EMP-01; Supply settled merchant proof for COST-08; initial p. 8; Merchant payments; Receipts.
- **C09/r1/return/D-C09-1-claim-budget_owner-1** — superseded, opened in batch 1; EMP-01; Provide revised trip evidence.; Review ledger row 32; batch 3 updates p. 1.
- **C114/r1/COST-114-2/settled-merchant** — open, opened in batch 1; EMP-03; Supply settled merchant proof for COST-114-2; initial p. 113; Merchant payments; Receipts.
- **C21/r1/return/D-C21-1-claim-budget_owner-1** — open, opened in batch 1; LEAD-01; Obtain funding decision.; Review ledger row 57.

Routine approval and payment waits are recorded on each claim in the snapshots.

## Outstanding issues

- **C08/r1/COST-08/settled-merchant** — settled-merchant. EMP-01 owns the next step. Supply settled merchant proof for COST-08.
- **C10/r1/COST-10/late_permit** — late_permit. FIN-01 owns the next step. Provide applicable disposition for late_permit.
- **C112/r1/COST-112-1/late_filing** — late_filing. FIN-01 owns the next step. Provide applicable disposition for late_filing.
- **C113/r1/COST-113-1/filed_before_payment** — filed_before_payment. ADMIN-01 owns the next step. Verify original filing and payment dates.
- **C114/r1/COST-114-2/settled-merchant** — settled-merchant. EMP-03 owns the next step. Supply settled merchant proof for COST-114-2.
- **C116/r1/COST-116-1/cap** — cap. FIN-01 owns the next step. Supply applicable cap and documented units.
- **C116/r1/COST-116-2/fx** — fx. FIN-01 owns the next step. Supply payment-date EUR exchange rate.
- **C117/r1/COST-117-1/category** — category. ADMIN-01 owns the next step. Resolve expense category.
- **C18/r2/hold** — Overpayment or late transfer on a cancelled request. FIN-01 owns the next step. Obtain the named authority's current evidence or resolution.
- **C21/r1/return/D-C21-1-claim-budget_owner-1** — Budget owner requests a funding review before committing.. LEAD-01 owns the next step. Obtain funding decision..
- **C22/r1/COST-22/fx** — fx. FIN-01 owns the next step. Supply payment-date EUR exchange rate.
- **C23/r1/COST-23/cap** — cap. FIN-01 owns the next step. Supply applicable cap and documented units.
- **C25/r1/COST-25/permit_unapproved** — permit_unapproved. FIN-01 owns the next step. Provide applicable disposition for permit_unapproved.

## Authority and source follow-up

The retained policy requires a fixed source manifest before each run. The project input configuration fixes the five locations, clock and arrival batches. The facilitator still needs to confirm whether there is a separate trainer-issued manifest.
All replies and payments in this run are synthetic source facts. Travel Administration, reviewers, supervisors and Finance retain their assigned authority.
