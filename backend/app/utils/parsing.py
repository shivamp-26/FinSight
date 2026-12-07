"""Validate and normalize transaction ledgers while retaining row provenance."""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

import pandas as pd

ALIASES = {
    "amount": ("amount", "transaction_amount", "value", "net_amount", "invoice_amount", "debit", "credit", "amt", "total"),
    "date": ("date", "transaction_date", "posted_date", "txn_date", "timestamp"),
    "description": ("description", "memo", "narrative", "details", "particulars", "vendor", "payee"),
    "vendor": ("vendor", "payee", "merchant", "supplier", "vendor_name", "merchant_name", "supplier_name"),
    "account": ("account", "account_id", "account_number", "acct", "gl_account"),
    "category": ("category", "type", "transaction_type", "class", "expense_category"),
}
MISSING_TOKENS = {"", "na", "n/a", "null", "none", "nan"}
MAX_AMOUNT = 1e15
MAX_RECORDS = 50_000
MAX_COLUMNS = 128
DATE_PATTERN = r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}(?:[ T].*)?"
AMOUNT_PATTERNS = {
    "decimal_point": r"[+-]?(?:(?:[0-9]+|[0-9]{1,3}(?P<group>[, ])[0-9]{3}(?:(?P=group)[0-9]{3})*)(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?",
    "decimal_comma": r"[+-]?(?:(?:[0-9]+|[0-9]{1,3}(?P<group>[. ])[0-9]{3}(?:(?P=group)[0-9]{3})*)(?:,[0-9]+)?|,[0-9]+)(?:[eE][+-]?[0-9]+)?",
}


class LedgerParseError(ValueError):
    pass


@dataclass
class ParsedLedger:
    df: pd.DataFrame
    amount_col: str
    date_col: str | None
    desc_col: str | None
    account_col: str | None
    category_col: str | None
    vendor_col: str | None
    source_rows: pd.Series
    quality: dict


def _resolve_columns(headers: list[str], mapping: dict[str, str]) -> dict[str, str | None]:
    normalized = {header.casefold(): header for header in headers}
    alias_matches = {}
    for header in headers:
        alias = re.sub(r"[\s-]+", "_", header.casefold())
        alias_matches.setdefault(alias, []).append(header)
    selected = {}
    for field, aliases in ALIASES.items():
        if field in mapping:
            name = mapping[field].strip().casefold()
            if name not in normalized:
                raise LedgerParseError(f"Mapped column for {field} was not found: {mapping[field]}")
            selected[field] = normalized[name]
        else:
            candidates = next((alias_matches[name] for name in aliases if name in alias_matches), [])
            if len(candidates) > 1:
                raise LedgerParseError(f"Multiple columns match {field}. Set an explicit column mapping.")
            selected[field] = candidates[0] if candidates else None
    if "amount" not in mapping and {"debit", "credit"} <= normalized.keys():
        if selected["amount"].casefold() in {"debit", "credit"}:
            raise LedgerParseError("Both debit and credit are present. Map amount to an explicit column or supply a signed amount column.")
    if not selected["amount"]:
        raise LedgerParseError("Could not find an amount column. Use a recognized header or set the amount mapping.")
    columns = [column for field, column in selected.items() if column and field not in {"vendor", "description"}]
    text_columns = {selected["vendor"], selected["description"]} - {None}
    if len(columns) != len(set(columns)) or set(columns) & text_columns:
        raise LedgerParseError("Map each field to a different column. Vendor and description may share a column.")
    return selected


def _amounts(values: pd.Series, number_format: str) -> pd.Series:
    amounts = values.str.replace(r"[\u00A0\u202F]", " ", regex=True)
    amounts = amounts.str.replace(r"^\(\s*(.*?)\s*\)$", r"-\1", regex=True)
    amounts = amounts.str.replace(r"^([+-]?)\s*[$€£₹]\s*", r"\1", regex=True)
    amounts = amounts.str.replace(r"\s*[$€£₹]$", "", regex=True)
    valid = amounts.str.fullmatch(AMOUNT_PATTERNS[number_format])
    amounts = amounts.where(valid).str.replace(" ", "", regex=False)
    if number_format == "decimal_comma":
        amounts = amounts.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    else:
        amounts = amounts.str.replace(",", "", regex=False)
    parsed = pd.to_numeric(amounts, errors="coerce").astype(float)
    return parsed.where(parsed.abs().le(MAX_AMOUNT))


def parse_ledger_csv(
    file_bytes: bytes,
    filename: str = "upload.csv",
    *,
    column_mapping: dict[str, str] | None = None,
    number_format: str = "decimal_point",
    day_first: bool = False,
) -> ParsedLedger:
    if not file_bytes:
        raise LedgerParseError("Uploaded file is empty.")
    if number_format not in AMOUNT_PATTERNS:
        raise LedgerParseError("Unknown number format.")
    mapping = {} if column_mapping is None else column_mapping
    if not isinstance(mapping, dict) or not all(
        field in ALIASES and isinstance(header, str) and header.strip() for field, header in mapping.items()
    ):
        raise LedgerParseError("Column mapping must map supported field names to nonempty CSV headers.")

    try:
        reader = csv.reader(io.StringIO(file_bytes.decode("utf-8-sig"), newline=""), strict=True)
        headers = [header.strip() for header in next(reader, [])]
        if len(headers) > MAX_COLUMNS:
            raise LedgerParseError(f"The CSV may contain at most {MAX_COLUMNS} columns.")
        if not headers or any(not header or "\x00" in header for header in headers):
            raise LedgerParseError("CSV headers must be nonempty names.")
        if len({header.casefold() for header in headers}) != len(headers):
            raise LedgerParseError("CSV headers must be unique, ignoring case and surrounding spaces.")
        selected = _resolve_columns(headers, mapping)
        records = {}
        for row_number, row in enumerate(reader, start=2):
            if not row or (len(row) == 1 and not row[0].strip() and len(headers) > 1):
                continue
            if len(row) > len(headers):
                raise LedgerParseError(f"CSV record {row_number} has more fields than the header.")
            if len(records) >= MAX_RECORDS:
                raise LedgerParseError(f"The CSV may contain at most {MAX_RECORDS:,} records.")
            records[row_number] = [value.strip() for value in row] + [""] * (len(headers) - len(row))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise LedgerParseError(f"Could not read '{filename}' as a UTF-8 CSV.") from exc

    if not records:
        raise LedgerParseError("The CSV has no rows.")
    df = pd.DataFrame.from_dict(records, orient="index", columns=headers)
    missing_fields = {}
    missing_rows = pd.Series(False, index=df.index)
    invalid_rows = missing_rows.copy()
    invalid_fields = {}
    duplicate_records = int(df.duplicated(keep=False).sum())

    for field, column in selected.items():
        if column:
            missing = df[column].eq("")
            if field in {"amount", "date"}:
                missing = df[column].str.casefold().isin(MISSING_TOKENS)
            missing_fields[field] = int(missing.sum())
            missing_rows |= missing

    amount_col = selected["amount"]
    raw_amounts = df[amount_col]
    df[amount_col] = _amounts(raw_amounts, number_format)
    invalid_amount = df[amount_col].isna() & ~raw_amounts.str.casefold().isin(MISSING_TOKENS)
    invalid_rows |= invalid_amount
    invalid_fields["amount"] = int(invalid_amount.sum())

    date_col = selected["date"]
    if date_col:
        raw_dates = df[date_col]
        dates = pd.to_datetime(
            raw_dates.where(raw_dates.str.fullmatch(DATE_PATTERN)), errors="coerce",
            format="mixed", dayfirst=day_first, utc=True,
        )
        invalid_date = dates.isna() & ~raw_dates.str.casefold().isin(MISSING_TOKENS)
        invalid_rows |= invalid_date
        invalid_fields["date"] = int(invalid_date.sum())
        df[date_col] = dates.dt.tz_convert(None).dt.normalize()

    valid = df[amount_col].notna()
    if not valid.any():
        raise LedgerParseError("No rows had a valid numeric amount. Check the amount mapping and number format.")
    df = df.loc[valid]
    source_rows = df.index.to_series().reset_index(drop=True)
    df = df.reset_index(drop=True)
    dropped = len(records) - len(df)
    df.attrs["dropped_rows"] = dropped
    return ParsedLedger(
        df=df,
        amount_col=amount_col,
        date_col=date_col if date_col and df[date_col].notna().any() else None,
        desc_col=selected["description"],
        account_col=selected["account"],
        category_col=selected["category"],
        vendor_col=selected["vendor"],
        source_rows=source_rows,
        quality={
            "input_records": len(records), "analyzed_records": len(df), "dropped_records": dropped,
            "records_with_missing_fields": int(missing_rows.sum()),
            "records_with_invalid_fields": int(invalid_rows.sum()),
            "duplicate_records": duplicate_records, "missing_by_field": missing_fields,
            "invalid_by_field": invalid_fields, "columns": selected,
        },
    )
