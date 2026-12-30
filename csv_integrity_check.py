"""Read-only CSV integrity checks; standard library only."""
from __future__ import annotations

import argparse
import csv
import io
import os
import stat
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 50_000
MAX_CELLS = 250_000
MAX_COLUMNS = 1_000
MAX_FIELD = 64_000
MAX_DIAGNOSTICS = 100

@dataclass(frozen=True)
class Diagnostic:
    code: str
    line: int
    column: int
    message: str

@dataclass
class Report:
    issues: list[Diagnostic] = field(default_factory=list)
    total: int = 0
    rows: int = 0
    incomplete: bool = False

    def add(self, code: str, line: int, column: int, message: str) -> None:
        self.total += 1
        if len(self.issues) < MAX_DIAGNOSTICS:
            self.issues.append(Diagnostic(code, line, column, message))

def possible_formula(value: str) -> bool:
    """Conservative prefix heuristic; does not evaluate any expression."""
    normalized = unicodedata.normalize("NFKC", value)
    if normalized.startswith(("\t", "\r", "\n")):
        return True
    pos = 0
    while pos < len(normalized):
        c = normalized[pos]
        if not (c.isspace() or unicodedata.category(c) in ("Cc", "Cf")):
            break
        pos += 1
    return pos < len(normalized) and normalized[pos] in "=+-@"

def check_bytes(raw: bytes, sku_column: str = "SKU", delimiter: str = ",") -> Report:
    """Validate bounded CSV bytes. Diagnostics contain no source field values."""
    report = Report()
    if len(raw) > MAX_BYTES:
        report.add("SIZE_LIMIT", 0, 0, "Input exceeds the byte limit.")
        report.incomplete = True
        return report
    try:
        text = raw.decode("utf-8-sig", errors="strict")
    except UnicodeError:
        report.add("INVALID_UTF8", 0, 0, "Input is not valid UTF-8.")
        report.incomplete = True
        return report
    if "\x00" in text:
        report.add("NUL_BYTE", 0, 0, "Input contains a NUL character.")
        report.incomplete = True
        return report
    if not sku_column.strip() or delimiter not in (",", ";", "\t"):
        raise ValueError("Invalid checker options.")
    old_limit = csv.field_size_limit(MAX_FIELD)
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
        try:
            header = next(reader)
        except StopIteration:
            report.add("MISSING_HEADER", 1, 0, "Expected a header record.")
            return report
        if not header:
            report.add("MISSING_HEADER", 1, 0, "Expected a nonempty header record.")
            return report
        if len(header) > MAX_COLUMNS:
            report.add("COLUMN_LIMIT", 1, 0, "Too many columns.")
            report.incomplete = True
            return report
        names = {}
        for col, value in enumerate(header, 1):
            key = value.strip().casefold()
            if not key:
                report.add("EMPTY_HEADER", 1, col, "Column name is empty.")
            elif key in names:
                report.add("DUPLICATE_HEADER", 1, col, "Column name is repeated.")
            else:
                names[key] = col
            if possible_formula(value):
                report.add("FORMULA_PREFIX", 1, col, "Potential spreadsheet formula prefix.")
        sku_key = sku_column.strip().casefold()
        sku_matches = [i for i, value in enumerate(header, 1) if value.strip().casefold() == sku_key]
        sku_index = sku_matches[0] if len(sku_matches) == 1 else None
        if sku_index is None:
            report.add("SKU_HEADER", 1, 0, "Configured SKU column is missing or ambiguous.")
        seen = {}
        cells = len(header)
        while True:
            line = reader.line_num + 1
            try:
                row = next(reader)
            except StopIteration:
                break
            report.rows += 1
            cells += len(row)
            if report.rows > MAX_ROWS or len(row) > MAX_COLUMNS or cells > MAX_CELLS:
                report.add("WORKLOAD_LIMIT", line, 0, "Row, column or cell limit exceeded.")
                report.incomplete = True
                break
            if len(row) != len(header):
                report.add("ROW_WIDTH", line, 0, "Record width differs from the header.")
            for col, value in enumerate(row, 1):
                if possible_formula(value):
                    report.add("FORMULA_PREFIX", line, col, "Potential spreadsheet formula prefix.")
            if sku_index is not None and sku_index <= len(row):
                value = row[sku_index - 1]
                if not value.strip():
                    report.add("EMPTY_SKU", line, sku_index, "SKU is blank.")
                elif value in seen:
                    report.add("DUPLICATE_SKU", line, sku_index, "SKU repeats an earlier record.")
                else:
                    seen[value] = line
    except csv.Error:
        report.add("CSV_PARSE", max(1, reader.line_num), 0, "Malformed CSV or field exceeds limit.")
        report.incomplete = True
    finally:
        csv.field_size_limit(old_limit)
    return report

def check_path(path: Path, sku_column: str, delimiter: str) -> Report:
    """Read one regular file without modifying it; limit bytes actually read."""
    report = Report()
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise OSError("Not a regular file")
        with path.open("rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise OSError("Not a regular file")
            raw = handle.read(MAX_BYTES + 1)
    except OSError:
        report.add("READ_ERROR", 0, 0, "Cannot read input as a regular file.")
        report.incomplete = True
        return report
    return check_bytes(raw, sku_column, delimiter)

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a CSV without modifying or displaying its values.")
    parser.add_argument("file", type=Path, help="Local UTF-8 CSV")
    parser.add_argument("--sku-column", default="SKU", help="Header name (default: SKU)")
    parser.add_argument("--delimiter", choices=("comma", "semicolon", "tab"), default="comma")
    args = parser.parse_args(argv)
    if not args.sku_column.strip():
        parser.error("SKU column must not be blank")
    delimiters = {"comma": ",", "semicolon": ";", "tab": "\t"}
    result = check_path(args.file, args.sku_column, delimiters[args.delimiter])
    for issue in result.issues:
        print(f"{issue.code} line={issue.line} column={issue.column}: {issue.message}")
    if result.total > len(result.issues):
        print(f"{result.total - len(result.issues)} additional findings omitted.")
    print(f"Rows visited: {result.rows}; findings: {result.total}; complete: {'no' if result.incomplete else 'yes'}.")
    return 2 if result.incomplete else 1 if result.total else 0

if __name__ == "__main__":
    sys.exit(main())
