"""Classical audit heuristics: duplicate detection and round-number bias.

These are cheap, explainable checks that complement the statistical (Benford)
and ML-based (isolation forest) signals.
"""
from __future__ import annotations

import pandas as pd

from app.utils.parsing import ParsedLedger


def flag_duplicates(parsed: ParsedLedger) -> pd.Series:
    """Flag every row that shares its amount and mapped context with another row."""
    df = parsed.df
    key_cols = [parsed.amount_col]
    for column in (parsed.date_col, parsed.desc_col, parsed.vendor_col, parsed.account_col, parsed.category_col):
        if column and column not in key_cols:
            key_cols.append(column)
    keys = df[key_cols].replace("", pd.NA)
    return keys.duplicated(keep=False)


def flag_round_numbers(parsed: ParsedLedger) -> pd.Series:
    """Amounts that are suspiciously 'round' (multiples of 100/1000) occur far
    more often in fabricated figures than genuine, itemized transactions."""
    amounts = parsed.df[parsed.amount_col].abs()
    is_nonzero = amounts > 0
    is_round_100 = (amounts % 100 == 0) & is_nonzero
    is_round_1000 = (amounts % 1000 == 0) & is_nonzero
    return is_round_100 | is_round_1000


def round_number_rate(parsed: ParsedLedger) -> float:
    flags = flag_round_numbers(parsed)
    return float(flags.mean()) if len(flags) else 0.0
