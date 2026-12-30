# csv-integrity-check

A small, offline Python 3.10+ CLI to check CSV files before importing them into a spreadsheet or inventory system. No dependencies, account, file upload or automatic repair.

## Usage

From this folder:

    python csv_integrity_check.py examples/clean.csv
    python csv_integrity_check.py examples/findings.csv
    python csv_integrity_check.py examples/semicolon.csv --sku-column Item --delimiter semicolon

The first record is expected to be the header (the tool cannot infer whether the first record is actually data). Checks report empty or repeated column names (trimmed and case-insensitive), missing or ambiguous configured SKU column, blank SKUs, duplicate SKUs (exact case-sensitive string equality, including spaces and leading zeros), unequal record widths and potential spreadsheet-formula prefixes. The optional delimiter is explicit, not guessed. UTF-8 with or without BOM is supported.

Formula warnings are deliberately conservative: after Unicode NFKC normalization and leading whitespace/control/format characters, =, +, -, or @ are flagged; initial tab, carriage return or newline are also flagged. Ordinary signed numbers can generate warnings. These warnings do **not** determine malicious intent, cover every spreadsheet interpretation, evaluate formulas, or make a file safe. Inspect warnings in a text editor, not by directly opening an untrusted CSV in a spreadsheet. Quoting a cell is not a reliable formula mitigation. This tool never rewrites or sanitizes the input.

Diagnostics omit field values and filenames. Line is the physical starting line of a record (for a parse error, parser progress); column is the 1-based field position. Zero means not applicable. The first 100 findings are printed, plus a total. The program reads at most 8 MiB + one detection byte, and checks up to 50,000 data records, 250,000 total fields, 1,000 fields per record and 64,000 characters per parsed field. An invalid encoding, malformed CSV, read failure or exceeded limit results in an incomplete check. Data remains in the process's memory during checking; no file contents are deliberately retained or logged. OS paging, shell history and other external environment behavior are outside the tool's control.

Exit status:

- 0: complete check, no findings
- 1: complete check with findings (including warnings)
- 2: incomplete or usage error; do not treat this as a clean result

## Development

    python -B -m unittest -v

Tests use synthetic fixtures and temporary local files. Licensed under MIT. No claim of spreadsheet or store import compatibility.
