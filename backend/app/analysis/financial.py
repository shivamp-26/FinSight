"""Ledger-level financial aggregates and filtered views over fixed audit signals."""
from datetime import date

import numpy as np
import pandas as pd

from app.analysis.heuristics import flag_duplicates
from app.utils.parsing import ParsedLedger

RISK_LEVELS = ("low", "medium", "high")
FLAG_LIMIT = 200


def build_analytics_frame(parsed: ParsedLedger, anomaly: dict, flagged: list[dict], expense_sign: str) -> pd.DataFrame:
    df = parsed.df
    score = np.asarray(anomaly["risk_score"])
    amount = df[parsed.amount_col]
    frame = pd.DataFrame({
        "amount": amount,
        "expenditure": (amount if expense_sign == "positive" else -amount).clip(lower=0),
        "date": df[parsed.date_col] if parsed.date_col else pd.NaT,
        "vendor": df[parsed.vendor_col].replace("", None) if parsed.vendor_col else None,
        "category": df[parsed.category_col].replace("", None) if parsed.category_col else None,
        "risk": np.select([score >= 75, score >= 40], ["high", "medium"], default="low"),
        "outlier": np.select(
            [anomaly["features"]["zscore_amount"] <= -3, anomaly["features"]["zscore_amount"] >= 3],
            ["below", "above"], default="within",
        ),
        "duplicate": flag_duplicates(parsed),
        "flagged": df.index.isin([row["row_index"] for row in flagged]),
    })
    return frame


def filter_options(frame: pd.DataFrame) -> dict:
    dates = frame["date"].dropna()
    return {
        "date_start": dates.min().date().isoformat() if len(dates) else None,
        "date_end": dates.max().date().isoformat() if len(dates) else None,
        "vendors": sorted(frame["vendor"].dropna().unique(), key=lambda value: (value.casefold(), value)),
        "risk_levels": list(RISK_LEVELS),
    }


def filter_transactions(
    frame: pd.DataFrame, start_date: date | None, end_date: date | None, vendor: str | None, risk: str | None,
) -> pd.DataFrame:
    mask = pd.Series(True, index=frame.index)
    if start_date:
        mask &= frame["date"].ge(pd.Timestamp(start_date))
    if end_date:
        mask &= frame["date"].le(pd.Timestamp(end_date))
    if vendor is not None:
        mask &= frame["vendor"].eq(vendor)
    if risk:
        mask &= frame["risk"].eq(risk)
    return frame.loc[mask]


def _group_totals(frame: pd.DataFrame, field: str) -> list[dict]:
    grouped = frame.groupby(field, dropna=False, sort=False).agg(
        expenditure=("expenditure", "sum"),
        transaction_value=("absolute_value", "sum"),
        transaction_count=("amount", "size"),
    )
    grouped = grouped.reset_index().sort_values(["expenditure", field], ascending=[False, True])
    return grouped.astype(object).where(grouped.notna(), None).to_dict("records")


def summarize_finances(frame: pd.DataFrame, options: dict, has_category: bool) -> dict:
    count = len(frame)
    amount = frame["amount"]
    high = frame["risk"].eq("high")
    risk_counts = frame["risk"].value_counts().reindex(RISK_LEVELS, fill_value=0)
    outlier_counts = frame["outlier"].value_counts().reindex(("below", "within", "above"), fill_value=0)
    dated = frame.loc[frame["date"].notna()].assign(high_risk=high)
    monthly = []
    unusual_frequency = []
    if not dated.empty:
        month = dated["date"].dt.strftime("%Y-%m").rename("month")
        monthly = dated.groupby(month).agg(
            expenditure=("expenditure", "sum"),
            high_risk_count=("high_risk", "sum"),
            transaction_count=("amount", "size"),
        ).reset_index().to_dict("records")
        group_fields = ["date", "amount"]
        if options["vendors"]:
            group_fields.append("vendor")
        counts = dated.groupby(group_fields, dropna=False)["amount"].transform("size")
        unusual_frequency = (
            dated.loc[counts.ge(3)].groupby(month).size().rename("count").reset_index().to_dict("records")
        )
    valued = frame.assign(absolute_value=amount.abs())
    vendors = _group_totals(valued, "vendor") if options["vendors"] else []
    return {
        "kpis": {
            "total_transaction_count": count,
            "total_transaction_value": float(amount.sum()),
            "average_transaction_value": float(amount.mean()) if count else None,
            "median_transaction_value": float(amount.median()) if count else None,
            "suspicious_transaction_count": int(frame["flagged"].sum()),
            "high_risk_percentage": 100 * int(high.sum()) / count if count else 0,
            "high_risk_transaction_value": float(amount.loc[high].sum()),
            "flagged_transaction_value": float(amount.loc[frame["flagged"]].sum()),
            "duplicate_transaction_count": int(frame["duplicate"].sum()),
        },
        "risk_distribution": [{"level": level, "count": int(risk_counts[level])} for level in RISK_LEVELS],
        "monthly": monthly,
        "vendors": vendors,
        "categories": _group_totals(valued, "category") if has_category else [],
        "top_vendors": sorted(
            (row for row in vendors if row["vendor"] is not None),
            key=lambda row: (-row["transaction_value"], row["vendor"]),
        )[:10],
        "unusual_frequency": unusual_frequency,
        "outlier_distribution": [{"band": band, "count": int(value)} for band, value in outlier_counts.items()],
    }
