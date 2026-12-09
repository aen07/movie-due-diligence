"""Draw the sample used to check answer-key match quality.

Picks up to 5 recalls per 5-year period among recalls with 3 or more matched
complaints in the 12 months before, keeps 30, and prints each recall's defect
summary next to 3 randomly chosen matched complaints for review. The judgements
are recorded in docs/review/answer_key_review.csv.

Usage: python scripts/sample_answer_key_review.py > review.txt
"""

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from build_answer_key import PROCESSED, load_complaints, load_recalls, match  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SEED = 7


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    matches = match(load_recalls(), load_complaints())
    matches = matches[matches["days_before"] <= 365]
    key = pd.read_parquet(PROCESSED / "answer_key.parquet")
    eligible = key[key["complaints_12m"] >= 3].copy()
    eligible["period"] = (eligible["report_received_date"].dt.year // 5) * 5
    sample = eligible.groupby("period", group_keys=False).apply(
        lambda g: g.sample(min(len(g), 5), random_state=SEED))
    if len(sample) > 30:
        sample = sample.sample(30, random_state=SEED)
    desc = (pd.read_parquet(PROCESSED / "ford_complaints.parquet", columns=["odino", "description"])
            .drop_duplicates("odino").set_index("odino")["description"])

    picked = []
    for _, row in sample.sort_values("report_received_date").iterrows():
        m = (matches[matches["campaign_no"] == row["campaign_no"]]
             .drop_duplicates("odino").sample(frac=1, random_state=3).head(3))
        print(f"\n### {row['campaign_no']} {row['report_received_date']:%Y-%m-%d} | {row['vehicles']} "
              f"{row['model_years']} | {row['systems']} | 12m={row['complaints_12m']}")
        print("DEFECT:", (row["defect_summary"] or "")[:350])
        for _, x in m.iterrows():
            print(f"  - {x['odino']} [{x['model']} {int(x['model_year'])} | {x['component']} | "
                  f"{x['days_before']}d before]: {str(desc.get(x['odino'], ''))[:260]}")
        picked.append({"campaign_no": row["campaign_no"], "complaints": m["odino"].tolist()})
    (ROOT / "docs" / "review" / "answer_key_review_sample.json").write_text(json.dumps(picked, indent=1))


if __name__ == "__main__":
    main()
