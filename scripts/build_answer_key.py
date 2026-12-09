"""Build the recall-to-complaint answer key.

For every Ford-family vehicle recall filed since 2000, count the owner complaints
received *before* the recall about the same vehicle and the same component system.
This table is the ground truth that detectors are scored against: a detector can
only be expected to flag a recall early if complaints existed before it.

Scope: vehicle recalls filed by Ford Motor Company since 2000.

Matching rule (v1), documented in docs/answer-key.md:
    same make, model and model year
    + same component system (top level of NHTSA's component path, with renamed
      systems merged; see SYSTEM_ALIASES)
    + complaint received before the recall's report date (Part 573 received date)

Inputs:  data/processed/ford_complaints.parquet, ford_recalls.parquet
Outputs: data/processed/answer_key.parquet          one row per recall campaign
         data/processed/answer_key_lines.parquet    one row per campaign x vehicle x system

Usage:   python scripts/build_answer_key.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"

FIRST_RECALL_DATE = pd.Timestamp("2000-01-01")  # complaints start in 1995; leave room for look-back
FILER_PATTERN = "FORD MOTOR"  # the company that filed the recall (Part 573 report)
WINDOWS_DAYS = {"3m": 91, "6m": 182, "12m": 365}
BASELINE_WINDOW_DAYS = (365, 730)  # months 13-24 before the recall, for comparison

# Complaint sources created by the recall or petition process itself, not by owners
# reporting a problem. Excluded so they cannot leak the outcome into the answer key.
EXCLUDED_COMPLAINT_TYPES = {"RC", "RP", "DP"}

# NHTSA renamed and split several systems over the years. Map each top-level
# name to one system so 2005 and 2020 complaints about the same part match.
SYSTEM_ALIASES = {
    "ENGINE AND ENGINE COOLING": "ENGINE",
    "SERVICE BRAKES, HYDRAULIC": "SERVICE BRAKES",
    "SERVICE BRAKES, AIR": "SERVICE BRAKES",
    "SERVICE BRAKES, ELECTRIC": "SERVICE BRAKES",
    "FUEL SYSTEM, GASOLINE": "FUEL/PROPULSION SYSTEM",
    "FUEL SYSTEM, DIESEL": "FUEL/PROPULSION SYSTEM",
    "FUEL SYSTEM, OTHER": "FUEL/PROPULSION SYSTEM",
    "HYBRID PROPULSION SYSTEM": "FUEL/PROPULSION SYSTEM",
    "VISIBILITY/WIPER": "VISIBILITY",
    "ELECTRONIC STABILITY CONTROL (ESC)": "ELECTRONIC STABILITY CONTROL",
    "TRACTION CONTROL SYSTEM": "ELECTRONIC STABILITY CONTROL",
    "CHEST CLIP, BUCKLE, HARNESS": "CHILD SEAT",
    "CARRY HANDLE, SHELL, BASE": "CHILD SEAT",
    "TETHER, LOWER ANCHOR (ON CAR SEAT OR VEHICLE)": "CHILD SEAT",
    "INSERT, PADDING": "CHILD SEAT",
}
# Systems too vague to match on.
UNMATCHABLE_SYSTEMS = {"UNKNOWN OR OTHER", "OTHER/I AM NOT SURE", "NONE"}


def to_system(component: pd.Series) -> pd.Series:
    top = component.fillna("").str.split(":").str[0].str.strip()
    return top.replace(SYSTEM_ALIASES)


def load_recalls() -> pd.DataFrame:
    return prepare_recalls(pd.read_parquet(PROCESSED / "ford_recalls.parquet"))


def prepare_recalls(r: pd.DataFrame) -> pd.DataFrame:
    r = r[(r["recall_type"] == "V") & (r["report_received_date"] >= FIRST_RECALL_DATE)]
    # Keep recalls Ford itself filed. Converters and upfitters (wheelchair vans,
    # ambulances, buses) also file recalls that list a Ford make for parts they
    # added; owners rarely report those parts, and Ford cannot act on them.
    r = r[r["mfr_name"].str.contains(FILER_PATTERN, case=False, na=False)]
    r = r[r["model_year"].notna()].copy()
    r["system"] = to_system(r["component"])
    return r


def load_complaints() -> pd.DataFrame:
    return prepare_complaints(pd.read_parquet(
        PROCESSED / "ford_complaints.parquet",
        columns=["odino", "make", "model", "model_year", "component", "date_received",
                 "cmpl_type", "crash", "fire", "injured", "deaths"],
    ))


def prepare_complaints(c: pd.DataFrame) -> pd.DataFrame:
    c = c[~c["cmpl_type"].isin(EXCLUDED_COMPLAINT_TYPES) & c["model_year"].notna()].copy()
    c["system"] = to_system(c["component"])
    c = c[~c["system"].isin(UNMATCHABLE_SYSTEMS)]
    # A complaint lists one row per component; keep one row per complaint and system.
    return c.drop_duplicates(["odino", "system"])


def match(recalls: pd.DataFrame, complaints: pd.DataFrame) -> pd.DataFrame:
    """Return one row per recalled vehicle line x system x matching complaint (24-month look-back)."""
    lines = recalls.drop_duplicates(["campaign_no", "make", "model", "model_year", "system"])[
        ["campaign_no", "make", "model", "model_year", "system", "report_received_date"]
    ]
    lines = lines[~lines["system"].isin(UNMATCHABLE_SYSTEMS)]
    m = lines.merge(complaints, on=["make", "model", "model_year", "system"], how="inner")
    m["days_before"] = (m["report_received_date"] - m["date_received"]).dt.days
    return m[(m["days_before"] > 0) & (m["days_before"] <= BASELINE_WINDOW_DAYS[1])]


def build(recalls: pd.DataFrame, complaints: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build the per-campaign and per-line tables from prepared recalls and complaints."""
    matches = match(recalls, complaints)

    def counts(frame: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
        # A complaint can match a campaign through several vehicle lines only if
        # the campaign lists the same vehicle twice; count unique complaints.
        out = {}
        for name, days in WINDOWS_DAYS.items():
            sel = frame[frame["days_before"] <= days]
            out[f"complaints_{name}"] = sel.groupby(keys)["odino"].nunique()
        lo, hi = BASELINE_WINDOW_DAYS
        base = frame[(frame["days_before"] > lo) & (frame["days_before"] <= hi)]
        out["complaints_prior_year"] = base.groupby(keys)["odino"].nunique()
        in12 = frame[frame["days_before"] <= WINDOWS_DAYS["12m"]]
        out["first_complaint_days_before"] = in12.groupby(keys)["days_before"].max()
        sev = in12.drop_duplicates(keys + ["odino"])
        out["crash_or_fire_12m"] = sev.assign(
            f=(sev["crash"] == "Y") | (sev["fire"] == "Y")).groupby(keys)["f"].sum()
        return pd.DataFrame(out)

    # --- per vehicle line x system -----------------------------------------
    line_keys = ["campaign_no", "make", "model", "model_year", "system"]
    lines = recalls.drop_duplicates(line_keys)[line_keys + ["report_received_date"]]
    lines = lines.merge(counts(matches, line_keys), left_on=line_keys, right_index=True, how="left")

    # --- per campaign ------------------------------------------------------
    camp = (recalls.sort_values("record_id")
            .groupby("campaign_no")
            .agg(report_received_date=("report_received_date", "first"),
                 mfr_campaign_no=("mfr_campaign_no", "first"),
                 influenced_by=("influenced_by", "first"),
                 potentially_affected=("potentially_affected", "max"),
                 components=("component", lambda s: " | ".join(sorted(s.dropna().unique()))),
                 systems=("system", lambda s: " | ".join(sorted(s.dropna().unique()))),
                 vehicles=("model", lambda s: ", ".join(sorted(s.dropna().unique()))),
                 model_years=("model_year", lambda s: f"{int(s.min())}-{int(s.max())}"),
                 vehicle_lines=("model_year", "size"),
                 defect_summary=("defect_summary", "first")))
    camp = camp.join(counts(matches, ["campaign_no"]), how="left")

    count_cols = [c for c in camp.columns if c.startswith("complaints_") or c == "crash_or_fire_12m"]
    for frame in (camp, lines):
        cols = [c for c in count_cols if c in frame.columns]
        frame[cols] = frame[cols].fillna(0).astype(int)

    camp["only_unmatchable_systems"] = camp["systems"].apply(
        lambda s: all(x in UNMATCHABLE_SYSTEMS for x in s.split(" | ")))
    camp["has_prior_complaints"] = camp["complaints_12m"] > 0
    # Lift: complaints in the year before the recall versus the year before that.
    camp["lift_12m_vs_prior"] = np.where(
        camp["complaints_prior_year"] > 0,
        camp["complaints_12m"] / camp["complaints_prior_year"].replace(0, np.nan),
        np.nan)
    camp = camp.reset_index().sort_values("report_received_date")
    return camp, lines


def summarize(camp: pd.DataFrame) -> None:
    n = len(camp)
    print(f"Ford-filed vehicle recall campaigns since 2000: {n:,}")
    print(f"  with at least one complaint in the 12 months before: "
          f"{int(camp['has_prior_complaints'].sum()):,} ({camp['has_prior_complaints'].mean():.0%})")
    for k in ("3m", "6m", "12m"):
        col = camp[f"complaints_{k}"]
        print(f"  complaints_{k}: median {col.median():.0f}, mean {col.mean():.1f}, "
              f">=5: {int((col >= 5).sum()):,}")
    print("  by recall initiator (share with prior complaints):")
    for who, g in camp.groupby("influenced_by"):
        print(f"    {who:<5} {len(g):>4} campaigns, {g['has_prior_complaints'].mean():.0%}")
    print("  by period (share with prior complaints):")
    period = (camp["report_received_date"].dt.year // 5) * 5
    for p, g in camp.groupby(period):
        print(f"    {p}-{p + 4}: {len(g):>4} campaigns, {g['has_prior_complaints'].mean():.0%}")


if __name__ == "__main__":
    camp, lines = build(load_recalls(), load_complaints())
    camp.to_parquet(PROCESSED / "answer_key.parquet", index=False)
    lines.to_parquet(PROCESSED / "answer_key_lines.parquet", index=False)
    summarize(camp)
