"""Collect NHTSA vehicle-safety data and keep the Ford Motor Company records.

Steps (run all by default):
    download  fetch the bulk files into data/raw/ (skips files already there)
    process   parse them, keep Ford/Lincoln/Mercury, write data/processed/*.parquet
    profile   print a short summary of what was collected

Usage:
    python scripts/collect_nhtsa.py                 # all steps
    python scripts/collect_nhtsa.py process profile # re-run later steps only

Source: https://static.nhtsa.gov/odi/ffdd/ (public, updated daily, no key needed).
Field layouts come from the guides published next to each file
(cmpl/CMPL.txt, rcl/RCL.txt, inv/INV.txt, tsbs/TSBS.txt).
"""

from __future__ import annotations

import csv
import io
import json
import sys
import time
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

BASE_URL = "https://static.nhtsa.gov/odi/ffdd/"
USER_AGENT = "nhtsa-data-collector/0.1 (research project)"

# Ford Motor Company brands. Mercury was discontinued in 2011 but has history.
FORD_MAKES = {"FORD", "LINCOLN", "MERCURY"}

SOURCES = {
    "complaints": ["cmpl/FLAT_CMPL.zip"],
    "recalls": ["rcl/FLAT_RCL_PRE_2010.zip", "rcl/FLAT_RCL_POST_2010.zip"],
    "investigations": ["inv/FLAT_INV.zip"],
    "service_bulletins": [
        f"tsbs/TSBS_RECEIVED_{y}-{y + 4}.zip" for y in range(1995, 2025, 5)
    ],
}

# Column names, in file order, from the published field guides.
COMPLAINT_COLS = [
    "cmplid", "odino", "mfr_name", "make", "model", "model_year", "crash",
    "fail_date", "fire", "injured", "deaths", "component", "city", "state",
    "vin", "date_added", "date_received", "miles", "occurrences",
    "description", "cmpl_type", "police_report", "purchase_date",
    "original_owner", "anti_brakes", "cruise_control", "num_cyls",
    "drive_train", "fuel_sys", "fuel_type", "trans_type", "vehicle_speed",
    "tire_dot", "tire_size", "tire_location", "tire_fail_type",
    "original_equipment", "manufacture_date", "seat_type", "restraint_type",
    "dealer_name", "dealer_tel", "dealer_city", "dealer_state", "dealer_zip",
    "prod_type", "repaired", "medical_attention", "towed",
    "state_of_incident", "vehicle_operator",
]
RECALL_COLS = [
    "record_id", "campaign_no", "make", "model", "model_year", "mfr_campaign_no",
    "component", "mfr_name", "mfg_begin_date", "mfg_end_date", "recall_type",
    "potentially_affected", "owner_notified_date", "influenced_by",
    "mfr_of_recalled", "report_received_date", "date_added", "regulation_part",
    "fmvss", "defect_summary", "consequence_summary", "corrective_action",
    "notes", "recall_component_id", "mfr_component_name",
    "mfr_component_desc", "mfr_component_part_no", "do_not_drive",
    "park_outside",
]
INVESTIGATION_COLS = [
    "action_no", "make", "model", "model_year", "component", "mfr_name",
    "date_opened", "date_closed", "campaign_no", "subject", "summary",
]
BULLETIN_COLS = [
    "nhtsa_id", "replacement_bulletin_no", "date_added", "document_id",
    "communication_date", "mfr_campaign_or_software", "communication_type",
    "make", "model", "model_year", "components", "mfr_component_system",
    "mfr_component_subsystem", "summary",
]

# Personal data we have no use for; dropped before anything is written.
PERSONAL_COLS = ["vehicle_operator", "dealer_tel"]

DATE_COLS = {
    "complaints": ["fail_date", "date_added", "date_received", "purchase_date",
                   "manufacture_date"],
    "recalls": ["mfg_begin_date", "mfg_end_date", "owner_notified_date",
                "report_received_date", "date_added"],
    "investigations": ["date_opened", "date_closed"],
    "service_bulletins": ["date_added", "communication_date"],
}
INT_COLS = {
    "complaints": ["injured", "deaths", "miles", "occurrences", "num_cyls",
                   "vehicle_speed"],
    "recalls": ["potentially_affected"],
}


# --------------------------------------------------------------------------
# download
# --------------------------------------------------------------------------

def download() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    manifest_path = RAW / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

    for files in SOURCES.values():
        for rel in files:
            dest = RAW / Path(rel).name
            if dest.exists() and zipfile.is_zipfile(dest):
                print(f"  have   {dest.name}")
                continue
            url = BASE_URL + rel
            print(f"  fetch  {url}", flush=True)
            _fetch(url, dest)
            manifest[dest.name] = {
                "url": url,
                "bytes": dest.stat().st_size,
                "downloaded_at": datetime.now(timezone.utc).isoformat(),
            }
            manifest_path.write_text(json.dumps(manifest, indent=2))


def _fetch(url: str, dest: Path, attempts: int = 4) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as out:
                total = int(resp.headers.get("Content-Length") or 0)
                done, last = 0, time.monotonic()
                while chunk := resp.read(1 << 20):
                    out.write(chunk)
                    done += len(chunk)
                    if time.monotonic() - last > 10:
                        pct = f" ({done / total:.0%})" if total else ""
                        print(f"         {done / 1e6:,.0f} MB{pct}", flush=True)
                        last = time.monotonic()
            if not zipfile.is_zipfile(tmp):
                raise IOError("downloaded file is not a valid zip")
            tmp.replace(dest)
            print(f"         done, {dest.stat().st_size / 1e6:,.1f} MB", flush=True)
            return
        except Exception as exc:  # network resets are common on large files
            print(f"         attempt {attempt} failed: {exc}", flush=True)
            if attempt == attempts:
                raise
            time.sleep(5 * attempt)


# --------------------------------------------------------------------------
# process
# --------------------------------------------------------------------------

def _members(zip_path: Path, suffixes: tuple[str, ...]) -> list[str]:
    with zipfile.ZipFile(zip_path) as zf:
        return [n for n in zf.namelist() if n.lower().endswith(suffixes)]


def _read_tab_file(zip_path: Path, member: str, cols: list[str], make_col: str,
                   stats: dict) -> pd.DataFrame:
    """Read a tab-delimited, header-less NHTSA file and keep Ford-family rows.

    Lines are split by hand rather than with pandas' parser: free-text fields
    contain stray quotes, and older records can have fewer fields than the
    current layout. Short rows are padded; rows with too many fields are
    counted and dropped.
    """
    make_idx = cols.index(make_col)
    n = len(cols)
    keep: list[list[str]] = []
    with zipfile.ZipFile(zip_path) as zf, zf.open(member) as fh:
        text = io.TextIOWrapper(fh, encoding="cp1252", errors="replace", newline="")
        for line in text:
            stats["lines"] += 1
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) <= make_idx or parts[make_idx].strip().upper() not in FORD_MAKES:
                continue
            if len(parts) > n:
                stats["too_many_fields"] += 1
                continue
            if len(parts) < n:
                stats["padded"] += 1
                parts += [""] * (n - len(parts))
            keep.append(parts)
    return pd.DataFrame(keep, columns=cols)


def _read_bulletins(zip_path: Path, stats: dict) -> pd.DataFrame:
    """Service-bulletin zips hold a tab-separated flat file (preferred) and/or a CSV."""
    tsv = _members(zip_path, (".txt", ".tsv"))
    if tsv:
        frames = [_read_tab_file(zip_path, m, BULLETIN_COLS, "make", stats) for m in tsv]
        df = pd.concat(frames, ignore_index=True)
        # Some extracts include a header row; drop it if present.
        return df[df["nhtsa_id"].str.strip().str.upper() != "NHTSA ID NUMBER"]

    frames = []
    for member in _members(zip_path, (".csv",)):
        with zipfile.ZipFile(zip_path) as zf, zf.open(member) as fh:
            df = pd.read_csv(fh, dtype=str, encoding="cp1252", encoding_errors="replace",
                             keep_default_na=False)
        stats["lines"] += len(df)
        df.columns = [c.strip().lower() for c in df.columns]
        frames.append(df)
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if "make" in df.columns:
        df = df[df["make"].str.strip().str.upper().isin(FORD_MAKES)]
    return df


def _clean(name: str, df: pd.DataFrame) -> pd.DataFrame:
    df = df.drop(columns=[c for c in PERSONAL_COLS if c in df.columns])
    for col in df.columns:
        # pandas 3 stores text as "str", older versions as object; handle both.
        if pd.api.types.is_string_dtype(df[col]) or df[col].dtype == object:
            df[col] = df[col].str.strip().replace("", pd.NA)
    for col in DATE_COLS.get(name, []):
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], format="%Y%m%d", errors="coerce")
    for col in INT_COLS.get(name, []):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    if "model_year" in df.columns:
        year = pd.to_numeric(df["model_year"], errors="coerce").astype("Int64")
        df["model_year"] = year.where(year != 9999)
    for col in ("make", "model", "component"):
        if col in df.columns:
            df[col] = df[col].str.upper()
    return df.drop_duplicates()


def process() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    report = {}
    readers = {
        "complaints": (COMPLAINT_COLS, "make"),
        "recalls": (RECALL_COLS, "make"),
        "investigations": (INVESTIGATION_COLS, "make"),
    }
    for name, files in SOURCES.items():
        stats = {"lines": 0, "padded": 0, "too_many_fields": 0}
        frames = []
        for rel in files:
            path = RAW / Path(rel).name
            if not path.exists():
                print(f"  missing {path.name}; run the download step first")
                continue
            print(f"  read   {path.name}", flush=True)
            if name == "service_bulletins":
                frames.append(_read_bulletins(path, stats))
            else:
                cols, make_col = readers[name]
                for member in _members(path, (".txt",)):
                    frames.append(_read_tab_file(path, member, cols, make_col, stats))
        if not frames:
            continue
        df = _clean(name, pd.concat(frames, ignore_index=True))
        out = PROCESSED / f"ford_{name}.parquet"
        df.to_parquet(out, index=False)
        stats["ford_rows"] = len(df)
        report[name] = stats
        print(f"         {stats['lines']:,} lines read, {len(df):,} Ford rows -> {out.name}")
        if stats["too_many_fields"]:
            print(f"         {stats['too_many_fields']:,} malformed Ford rows dropped")
    (PROCESSED / "processing_report.json").write_text(json.dumps(report, indent=2))


# --------------------------------------------------------------------------
# profile
# --------------------------------------------------------------------------

def profile() -> None:
    def load(name: str) -> pd.DataFrame | None:
        path = PROCESSED / f"ford_{name}.parquet"
        return pd.read_parquet(path) if path.exists() else None

    cmpl = load("complaints")
    if cmpl is not None:
        unique = cmpl.drop_duplicates("odino")
        print("\nCOMPLAINTS")
        print(f"  rows {len(cmpl):,} (one per complaint x component), "
              f"unique complaints {len(unique):,}")
        print(f"  received {unique['date_received'].min():%Y-%m-%d} to "
              f"{unique['date_received'].max():%Y-%m-%d}")
        print(f"  with crash {int((unique['crash'] == 'Y').sum()):,}, "
              f"fire {int((unique['fire'] == 'Y').sum()):,}, "
              f"injuries {int(unique['injured'].fillna(0).sum()):,}, "
              f"deaths {int(unique['deaths'].fillna(0).sum()):,}")
        print("  per year received (last 10):")
        per_year = unique["date_received"].dt.year.value_counts().sort_index().tail(10)
        print("   ", ", ".join(f"{int(y)}: {c:,}" for y, c in per_year.items()))
        print("  top components:")
        for comp, c in cmpl["component"].value_counts().head(10).items():
            print(f"    {c:>8,}  {comp}")
        print("  top models (model, year):")
        top = unique.groupby(["model", "model_year"]).size().nlargest(10)
        for (model, year), c in top.items():
            print(f"    {c:>8,}  {model} {year}")

    rcl = load("recalls")
    if rcl is not None:
        camps = rcl.drop_duplicates("campaign_no")
        print("\nRECALLS")
        print(f"  campaigns {len(camps):,}, campaign x vehicle rows {len(rcl):,}")
        print(f"  vehicles potentially affected (sum over campaigns) "
              f"{int(camps['potentially_affected'].fillna(0).sum()):,}")
        per_year = camps["report_received_date"].dt.year.value_counts().sort_index().tail(10)
        print("  campaigns per year (last 10):")
        print("   ", ", ".join(f"{int(y)}: {c:,}" for y, c in per_year.items()))

    inv = load("investigations")
    if inv is not None:
        actions = inv.drop_duplicates("action_no")
        print("\nINVESTIGATIONS")
        print(f"  investigations {len(actions):,}, "
              f"of which led to a recall {int(actions['campaign_no'].notna().sum()):,}")

    tsb = load("service_bulletins")
    if tsb is not None:
        key = "nhtsa_id" if "nhtsa_id" in tsb.columns else tsb.columns[0]
        print("\nSERVICE BULLETINS")
        print(f"  communications {tsb[key].nunique():,}, rows {len(tsb):,}")
        if "communication_type" in tsb.columns:
            for t, c in tsb.drop_duplicates(key)["communication_type"].value_counts().head(6).items():
                print(f"    {c:>8,}  {t}")


STEPS = {"download": download, "process": process, "profile": profile}

if __name__ == "__main__":
    requested = sys.argv[1:] or list(STEPS)
    unknown = [s for s in requested if s not in STEPS]
    if unknown:
        sys.exit(f"unknown step(s): {unknown}; choose from {list(STEPS)}")
    for step in requested:
        print(f"== {step}")
        STEPS[step]()
