# Travel expense claim

This Agent Skill reviews Alderbridge Consulting's fictional travel claims and travel permissions. It computes EUR cents, validates scenario decisions and Finance events, and produces a local handoff. The employees, supervisors, reviewers and Finance officers named by the sources retain business authority.

## Project D entry points

- [Full Project D assignment](https://private-pecorino-70e.notion.site/Travel-expense-claim-Task-and-submission-3da0b700541e81249039eff895f77c98)
- [Starter repository](https://github.com/GitRollTraining/travel-expense-claim)
- [Project D in Work Sim](https://work-sim.catalyte.ai/s/project-d-travel-expense-claim)
- [Setting Up entire.io for a Project](https://classroom.google.com/c/ODcyMjA4NTkwNDk2/m/ODc0NzI2NzQzMzQ2/details)

**Interview rule.** Conduct the stakeholder interview yourself, using your own questions. Do not connect a coding agent or other AI to run, script, or automate the interview. Keep one complete original Work Sim Markdown export per session in `interviews/`, unchanged. The facilitator assesses the interview and coding-session capture separately.

## Setup and source acquisition

Use Python 3.11 or newer. From the repository root:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r skills/travel-expense-claim/requirements.txt
```

Read the project-authored [fixed source manifest](skills/travel-expense-claim/fixed-source-manifest.json) before acquiring inputs. It specifies the five approved native locations, the case clock, and the arrival batches. This is the pre-run input required by POL-2026.2. The runner uses it by default.

For every fresh run, open all five listed URLs. Download the workbook as XLSX and the three binders as PDFs, and retain the full Notion policy text. Use a fresh input directory with `policy.txt`, `registers.xlsx`, `initial.pdf`, `updates.pdf`, and `receipts.pdf`. Copy the [observations example](skills/travel-expense-claim/source-observations.example.json) into that directory as `observations.json`. Record actual UTC observation times and observed versions, and record an `error` for a missing or incomplete source.

After acquisition, the runner writes `artifacts/runs/<run-id>/sources.json`. It records what the run actually read and used, including source status, versions, locators, retained paths, and SHA-256 hashes. It also binds the retained copy of the fixed source manifest. Historical sealed reports preserve their wording at the time of the run.

## Run and verify

```sh
python skills/travel-expense-claim/scripts/run.py run --run-id review-001 \
  --folder /path/to/fresh-inputs --observations /path/to/fresh-inputs/observations.json
python skills/travel-expense-claim/scripts/run.py verify artifacts/runs/review-001
python skills/travel-expense-claim/scripts/run.py replay artifacts/runs/review-001
```

The run consumes the configured arrival batches in order. For the supplied exercise use batches 1–4 and 2026-11-15 in Europe/Amsterdam. A successful run may have open issues. A missing or incompatible source package records an unavailable source or failure and stops the projection. Case-level gaps hold affected work while other work continues. Sealed snapshots, sources and replay records are immutable. If a new projection changes a sealed result, use a new run ID and `--supersedes <prior-run-id>` to preserve the prior manifest link.

For an authorized later delivery, acquire the updated official source package and keep its earlier history. Verify its versions, identities and arrival boundaries. Add the new batch to a versioned copy of the fixed source manifest, pass it with `--fixed-manifest`, run under a new linked ID, then review the affected obligations, repairs, and decisions against the prior sealed run. If a required historic source or event is missing, contact Travel Administration or the facilitator rather than backfilling it from memory.

## Run to submit

Submit **`project-d-submission`**. It is the fresh run linked to the preserved `project-d-verified` run and binds the project-authored fixed source manifest. See its [handoff report](artifacts/runs/project-d-submission/report.md).

Run the supplied-data checks against the submission run:

```sh
python skills/travel-expense-claim/scripts/check_project_d.py artifacts/runs/project-d-submission
python skills/travel-expense-claim/scripts/run.py replay artifacts/runs/project-d-submission
```

The checks cover the supplied outcomes and isolated invalid deliveries and partial evidence updates. See the [verified handoff](artifacts/runs/project-d-submission/report.md) for current owners and [offline replay evidence](artifacts/runs/project-d-submission/offline-replay.json) for output hashes. An offline replay reads the retained native exports and compares each regenerated output byte for byte. It performs no fresh acquisition.

## Handoff

Start with the latest run's `report.md`, then use `claims.csv` for one row per claim and the batch JSON for exact evidence, decisions and obligations. Open repairs are grouped by claim and revision. An employee document and a routine approval or payment wait have different evidence and ownership. A permit-only cancellation leaves the trip active. A confirmed trip cancellation can appear in the handoff even when there is no claim.

Take unresolved claims to the owner listed in the report. Provide the exact claim or cancellation reference, revision, cost, missing fact and source locator. Finance must supply confirmation for payment, refund, cancellation of an accepted request, or other outstanding financial resolution. Any future submission also needs the exact commit, run ID, report path and real Entire checkpoint references.
