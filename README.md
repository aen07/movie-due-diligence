# Ford early defect warning

Finds emerging Ford vehicle defects in owner complaints before they become recalls,
using public NHTSA (US road-safety regulator) data.

## Data

All data comes from NHTSA's public bulk files at https://static.nhtsa.gov/odi/ffdd/
(updated daily, no key needed). Collect it with:

```
python scripts/collect_nhtsa.py            # download, process, profile
python scripts/collect_nhtsa.py process    # re-process files already downloaded
```

Raw zips go to `data/raw/` (~480 MB) and Ford, Lincoln and Mercury records to
`data/processed/*.parquet`. Both folders are git-ignored.

| File | Contents | Ford rows |
|---|---|---|
| `ford_complaints.parquet` | Owner complaints, 1995 onward, one row per complaint and component | 437,864 (332,256 complaints) |
| `ford_recalls.parquet` | Recall campaigns, one row per campaign and vehicle | 20,607 (2,012 campaigns) |
| `ford_investigations.parquet` | NHTSA defect investigations, linked to recalls by campaign number | 11,860 (710 investigations) |
| `ford_service_bulletins.parquet` | Ford service bulletins and other communications to dealers | 143,345 (16,274 communications) |

Counts are from the 2026-12-09 download.

Notes:
- The owner's name and the dealer phone number are dropped during processing.
- Service bulletins are only published up to December 2024; NHTSA has no 2025+ bulk file yet.
- Complaint counts depend on how many of each model are on the road, so trends need normalising.

## Answer key

`python scripts/build_answer_key.py` links each Ford recall since 2000 to the owner complaints filed before it.
Detectors are scored against this table. The method, results and a match-quality review are in
[docs/answer-key.md](docs/answer-key.md).

## Tests

```
python -m pytest tests
```
