"""Build, verify, or replay a source-bound travel claim run."""
import argparse
from collections import Counter
import csv
from datetime import datetime
import json
from pathlib import Path
import re
from shutil import copyfile
from tempfile import TemporaryDirectory

from jsonschema import Draft202012Validator, FormatChecker

from inputs import digest, dump, read_inputs
from workflow import Workflow

ROOT = Path(__file__).resolve().parents[3]
VALIDATOR = Draft202012Validator(json.loads((ROOT / "snapshot.schema.json").read_text()),
                                 format_checker=FormatChecker())
CSV_FIELDS = "claim_id revision trip_id status allowed_cents paid_cents balance_cents next_owner reason".split()
SOURCE_FIELDS = {
    "policy": ("policy.txt", "Notion page, all policy paragraphs"),
    "registers": ("registers.xlsx", "All workbook tabs"),
    "initial": ("initial.pdf", "All PDF pages"),
    "updates": ("updates.pdf", "All PDF pages"),
    "receipts": ("receipts.pdf", "All PDF pages"),
}


def load_manifest(root):
    manifest = json.loads((root / "sources.json").read_text())
    if len(manifest["files"]) != len(SOURCE_FIELDS) or {r["source_id"] for r in manifest["files"]} != SOURCE_FIELDS.keys():
        raise ValueError("Expected each native source exactly once")
    fixed = manifest.get("fixed_source_manifest")
    if fixed:
        path = root / fixed["path"]
        if not path.resolve().is_relative_to(root.resolve()) or digest(path) != fixed["sha256"]:
            raise ValueError("Retained fixed source manifest changed")
        config = json.loads(path.read_text())
        if (any(manifest[key] != config[key] for key in ("case_clock", "batches", "policy_version", "source_version"))
            or {r["source_id"]: r["url"] for r in manifest["files"]} != config["sources"]):
            raise ValueError("Run source record disagrees with fixed source manifest")
    for source in manifest["files"]:
        if source["status"] != "read":
            raise ValueError(f"{source['source_id']} unavailable: {source['error']}")
        path = root / source["path"]
        if not path.resolve().is_relative_to(root.resolve()) or digest(path) != source["sha256"]:
            raise ValueError(f"Retained source changed: {source['source_id']}")
    return manifest


def retain(root, folder, config, observations, fixed_manifest, supersedes=None):
    files = []
    (root / "retained").mkdir()
    fixed_copy = root / "retained" / "fixed-source-manifest.json"
    copyfile(fixed_manifest, fixed_copy)
    for key, (name, locator) in SOURCE_FIELDS.items():
        observed = observations[key]
        item = dict(source_id=key, url=config["sources"][key], locator=locator, observed_at=observed["observed_at"],
                    status="unavailable", error=observed.get("error"), path=None, sha256=None, version=None)
        path = folder / name
        if path.is_file() and path.stat().st_size and not item["error"]:
            target = root / "retained" / name
            copyfile(path, target)
            item.update(status="read", path=target.relative_to(root).as_posix(), sha256=digest(target),
                        version=observed["version"])
        elif not item["error"]:
            item["error"] = f"Missing or empty fresh export {name}"
        files.append(item)
    dump(root / "sources.json", dict(run_id=root.name, source_version=config["source_version"],
          policy_version=config["policy_version"], case_clock=config["case_clock"],
          batches=config["batches"], files=files, acquisition="fresh native browser reads and exports",
          supersedes=supersedes, fixed_source_manifest=binding(root, fixed_copy)))


def binding(root, path):
    return dict(path=path.relative_to(root).as_posix(), sha256=digest(path))


def render_report(path, manifest, snapshots):
    last = snapshots[-1]
    claims = last["claims"]
    counts = Counter(c["status"] for c in claims)
    sections = [f"# Travel reimbursement handoff — {manifest['run_id']}", "",
                f"Case clock {manifest['case_clock']['date']} ({manifest['case_clock']['zone']}).",
                "Retained sources and hashes are listed in [sources.json](sources.json).",
                "Each linked snapshot includes decisions, permit state, claims, Finance requests, budgets and repair work.", "",
                "## Results by batch", ""]
    if manifest.get("supersedes"):
        old = manifest["supersedes"]["run_id"]
        sections[4:4] = [f"Revised projection linked to [prior run {old}](../{old}/sources.json)."]
    previous = {}
    for snap in snapshots:
        batch = snap["batch_id"]
        changes = [f"{c['claim_id']} r{c['revision']} {c['status']} (paid {c['paid_cents']}, balance {c['balance_cents']})"
                   for c in snap["claims"] if c != previous.get(c["claim_id"])]
        previous = {c["claim_id"]: c for c in snap["claims"]}
        sections.append(f"- [Batch {batch}](batches/{batch}.json) — {len(changes)} changed claims; " +
                        ", ".join(f"{n} {s}" for s, n in sorted(Counter(c["status"] for c in snap["claims"]).items())))
        if len(changes) < 25:
            sections.extend(f"  - {change}" for change in changes)
    sections.extend(["", "## Current amounts and owners", "",
                     f"{len(claims)} current claims; {counts['closed-reimbursed']} closed reimbursed; "
                     f"{counts['closed-no-payment']} closed without payment.",
                     f"Confirmed net paid across claims is {sum(c['paid_cents'] for c in claims)} EUR cents.",
                     "Amounts and complete per-claim balances are in [claims.csv](claims.csv). Unknown balances are blank.", "",
                     "| Claim | Status | Allowed cents | Paid cents | Balance cents | Owner | Next step |",
                     "|---|---|---:|---:|---:|---|---|"])
    for c in claims:
        if not c["status"].startswith("closed"):
            sections.append(f"| {c['claim_id']} r{c['revision']} | {c['status']} | {c['allowed_cents']} | "
                            f"{c['paid_cents']} | {c['balance_cents']} | {c['next_owner']} | {c['reason']} |")
    sections.extend(["", "## Trip and permit cancellations", ""])
    for p in last["travel_cancellations"]:
        sections.append(f"- **{p['cancellation_id']}** {p['target_type']} {p['trip_id']} r{p['trip_revision']} — "
                        f"{p['status']}, {p['financial_status']}. {p['reason']}. "
                        f"Claims {', '.join(p['affected_claim_ids']) or 'none'}; original requests "
                        f"{', '.join(p['original_request_ids']) or 'none'}; owner {p['next_owner'] or 'none'}.")
    sections.extend(["", "## Repair queue", ""])
    for item in last["repair_queue"]:
        detail = (f"; batch {item['updated_batch']} {item.get('resolution_evidence', '')}"
                  if item.get("updated_batch") else "")
        sections.append(f"- **{item['item_id']}** — {item['status']}, opened in batch {item['opened_batch']}; "
                        f"{item['owner']}; {item['next_action']}; {item['evidence']}{detail}.")
    sections.extend(["", "Routine approval and payment waits are recorded on each claim in the snapshots.", "",
                     "## Outstanding issues", ""])
    for item in last["issues"]:
        sections.append(f"- **{item['record_id']}** — {item['reason']}. {item['owner']} owns the next step. "
                        f"{item['resolution_needed']}.")
    sections.extend(["", "## Authority and source follow-up", "",
                     ("The [fixed source manifest](retained/fixed-source-manifest.json) specifies approved source locations, "
                      "the case clock and arrival boundaries. [sources.json](sources.json) records what this run read and retained."
                      if manifest.get("fixed_source_manifest") else
                      "The retained policy requires a fixed source manifest before each run. "
                      "The project input configuration fixes the five locations, clock and arrival batches. "
                      "The facilitator still needs to confirm whether there is a separate trainer-issued manifest."),
                     "All replies and payments in this run are synthetic source facts. "
                     "Travel Administration, reviewers, supervisors and Finance retain their assigned authority.", ""])
    path.write_text("\n".join(sections), encoding="utf-8")


def project(root, output):
    manifest = load_manifest(root)
    data = read_inputs(root, manifest)
    workflow = Workflow(*data, manifest)
    (output / "batches").mkdir()
    snapshots = []
    predecessor = None
    for batch in manifest["batches"]:
        snapshot = dict(schema_version="travel-claim-snapshot/2", run_id=manifest["run_id"], batch_id=str(batch),
                        predecessor=predecessor, source_binding=binding(root, root / "sources.json"),
                        **workflow.batch(batch))
        VALIDATOR.validate(snapshot)
        target = output / "batches" / f"{batch}.json"
        dump(target, snapshot)
        predecessor = binding(output, target)
        snapshots.append(json.loads(target.read_text()))
    with (output / "claims.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(snapshots[-1]["claims"])
    render_report(output / "report.md", manifest, snapshots)
    return snapshots


def verify(root):
    manifest = load_manifest(root)
    expected_source = binding(root, root / "sources.json")
    previous_run = manifest.get("supersedes")
    if previous_run:
        target = root / previous_run["path"]
        if target.resolve() != (root.parent / previous_run["run_id"] / "sources.json").resolve() or digest(target) != previous_run["sha256"]:
            raise ValueError("Prior run manifest binding is invalid")
    predecessor = None
    for batch in manifest["batches"]:
        target = root / "batches" / f"{batch}.json"
        snapshot = json.loads(target.read_text())
        VALIDATOR.validate(snapshot)
        if (snapshot["predecessor"], snapshot["source_binding"], snapshot["batch_id"], snapshot["run_id"]) != (
            predecessor, expected_source, str(batch), manifest["run_id"]
        ):
            raise ValueError(f"Broken snapshot identity or binding at batch {batch}")
        issues = {r["record_id"] for r in snapshot["issues"]}
        source_ids = {r["source_id"] for r in manifest["files"]}
        for claim in snapshot["claims"]:
            for line in claim["lines"]:
                if not set(line["source_ids"]) <= source_ids:
                    raise ValueError(f"Unknown source ID for {line['cost_id']}")
        for process in snapshot["travel_cancellations"]:
            if (not set(process["issue_record_ids"]) <= issues or
                set(process["admitted_cancellation_event_ids"]) & set(snapshot["admitted_event_ids"])):
                raise ValueError(f"Invalid cancellation references for {process['cancellation_id']}")
        predecessor = binding(root, target)
    with (root / "claims.csv").open(encoding="utf-8", newline="") as stream:
        expected = [{k: "" if c[k] is None else str(c[k]) for k in CSV_FIELDS} for c in snapshot["claims"]]
        if list(csv.DictReader(stream)) != expected:
            raise ValueError("claims.csv does not agree with the final snapshot")
    return manifest


def replay(root, record=None):
    manifest = verify(root)
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        project(root, tmp)
        checks = {}
        for original in sorted((root / "batches").glob("*.json")) + [root / "claims.csv", root / "report.md"]:
            relative = original.relative_to(root)
            expected = digest(original)
            observed = digest(tmp / relative)
            checks[str(relative)] = dict(primary_sha256=expected, offline_sha256=observed, identical=expected == observed)
        if not all(result["identical"] for result in checks.values()):
            raise ValueError("Replay changed sealed outputs. Preserve the original and use a new linked run for the changed projection.")
    result = dict(kind="offline-replay", source_run=manifest["run_id"], fresh_access=False, outputs=checks)
    if record:
        with record.open("x", encoding="utf-8") as file:
            json.dump(result, file, indent=2)
            file.write("\n")
    print(f"Offline replay: {len(checks)} byte-identical outputs, including obligation IDs, event IDs and amounts.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    fresh = commands.add_parser("run")
    fresh.add_argument("--run-id", required=True)
    fresh.add_argument("--folder", type=Path, required=True)
    fresh.add_argument("--fixed-manifest", type=Path, default=Path(__file__).resolve().parents[1] / "fixed-source-manifest.json")
    fresh.add_argument("--observations", type=Path, required=True)
    fresh.add_argument("--supersedes", help="ID of prior sealed run retained alongside this run")
    for mode in ("verify", "replay"):
        cmd = commands.add_parser(mode)
        cmd.add_argument("run", type=Path)
        if mode == "replay":
            cmd.add_argument("--record", type=Path)
    args = parser.parse_args()
    if args.mode == "run":
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.run_id):
            parser.error("Use a stable run ID made of letters, digits, underscores and hyphens")
        runs = ROOT / "artifacts" / "runs"
        root = runs / args.run_id
        supersedes = None
        if args.supersedes:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.supersedes):
                parser.error("Invalid prior run ID")
            prior = runs / args.supersedes
            verify(prior)
            supersedes = dict(run_id=args.supersedes, path=f"../{args.supersedes}/sources.json",
                              sha256=digest(prior / "sources.json"),
                              reason="Separate projection after verification review")
        config = json.loads(args.fixed_manifest.read_text())
        observations = json.loads(args.observations.read_text())
        if set(config["sources"]) != SOURCE_FIELDS.keys() or set(observations) != SOURCE_FIELDS.keys():
            parser.error("The fixed manifest and observations must cover the five source IDs")
        root.mkdir(parents=True)
        retain(root, args.folder, config, observations, args.fixed_manifest, supersedes)
        try:
            project(root, root)
            verify(root)
        except Exception as error:
            dump(root / "failure.json", dict(status="failed", error=str(error)))
            raise
        print(root)
    elif args.mode == "verify":
        verify(args.run)
        print("Source and predecessor hashes, schemas, cancellation references and CSV verified.")
    else:
        replay(args.run, args.record)


if __name__ == "__main__":
    main()
