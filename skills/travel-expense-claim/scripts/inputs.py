"""Read the retained native exports, preserving record locators."""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
import re

from openpyxl import load_workbook
from pypdf import PdfReader


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def money(value):
    return Decimal(str(value))


def cents(value):
    return int((money(value) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def split(value):
    return str(value).splitlines() if value else []


def pdf_pages(path):
    for index, page in enumerate(PdfReader(path).pages, 1):
        yield index, page.extract_text(extraction_mode="layout")


def fields(text):
    return dict(re.findall(r"^\s*([^:\n]+):[ \t]*(.+)$", text, re.M))


def read_inputs(root, manifest):
    paths = {item["source_id"]: root / item["path"] for item in manifest["files"]}
    policy = paths["policy"].read_text()
    if manifest["policy_version"] not in policy or manifest["case_clock"]["date"] not in policy:
        raise ValueError("Retained policy lacks the configured revision or case clock")
    sheets = load_workbook(paths["registers"], read_only=True, data_only=True)
    tables = {}
    for sheet in sheets:
        rows = iter(sheet.values)
        for _ in range(4):
            next(rows)
        headers = next(rows)
        tables[sheet.title] = [
            dict(zip(headers, values), row=number)
            for number, values in enumerate(rows, 6) if values and values[0]
        ]
    sheets.close()
    claims = defaultdict(list)
    for source in ("initial", "updates"):
        for page, content in pdf_pages(paths[source]):
            data = fields(content)
            lines = [
                dict(cost=cost, receipt=receipt, filed=filed, gross=money(amount), currency=currency)
                for cost, receipt, filed, amount, currency in re.findall(
                    r"^\s*\d+[ \t]+(\S+)[ \t]+(\S+)[ \t]+(\d{4}-\d\d-\d\d)[ \t]+([\d.]+)[ \t]+([A-Z]{3})\s*$",
                    content, re.M
                )
            ]
            claim = data["Claim reference"]
            claims[claim].append(dict(
                id=claim, revision=int(data["Revision"]), batch=int(data["Arrival batch"]),
                employee=data["Employee"], trip=data["Trip reference"],
                trip_revision=int(data["Trip revision"]), status=data["Status"],
                related=re.findall(r"C\d+", data["Related earlier claims"]),
                source=source, page=page, lines=lines, exception=data
            ))
    receipts = defaultdict(list)
    for page, content in pdf_pages(paths["receipts"]):
        for block in re.split(r"(?=Receipt reference:)", content)[1:]:
            data = fields(block)
            receipts[data["Receipt reference"]].append(dict(data, page=page))
    return tables, dict(claims), dict(receipts)
