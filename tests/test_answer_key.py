import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_answer_key import build, prepare_complaints, prepare_recalls, to_system  # noqa: E402

RECALL_DATE = pd.Timestamp("2024-06-01")


def recall(**over):
    row = dict(record_id=1, campaign_no="24V001000", make="FORD", model="F-150", model_year=2021,
               component="POWER TRAIN:AUTOMATIC TRANSMISSION", mfr_name="Ford Motor Company",
               recall_type="V", report_received_date=RECALL_DATE, mfr_campaign_no="24S01",
               influenced_by="MFR", potentially_affected=1000, defect_summary="Transmission downshift.")
    row.update(over)
    return row


def complaint(odino, days_before, **over):
    row = dict(odino=odino, make="FORD", model="F-150", model_year=2021, component="POWER TRAIN",
               date_received=RECALL_DATE - pd.Timedelta(days=days_before), cmpl_type="IVOQ",
               crash="N", fire="N", injured=0, deaths=0)
    row.update(over)
    return row


def run(recalls, complaints):
    camp, lines = build(prepare_recalls(pd.DataFrame(recalls)), prepare_complaints(pd.DataFrame(complaints)))
    return camp.set_index("campaign_no"), lines


def test_to_system_merges_renamed_systems():
    s = pd.Series(["ENGINE AND ENGINE COOLING:ENGINE", "ENGINE", "SERVICE BRAKES, HYDRAULIC:ABS", None])
    assert to_system(s).tolist() == ["ENGINE", "ENGINE", "SERVICE BRAKES", ""]


def test_counts_only_complaints_before_the_recall_in_each_window():
    camp, _ = run([recall()], [
        complaint(1, 30), complaint(2, 120), complaint(3, 300), complaint(4, 500),
        complaint(5, 0), complaint(6, -10),  # same day and after: not counted
    ])
    row = camp.loc["24V001000"]
    assert (row.complaints_3m, row.complaints_6m, row.complaints_12m) == (1, 2, 3)
    assert row.complaints_prior_year == 1
    assert row.first_complaint_days_before == 300
    assert row.has_prior_complaints


@pytest.mark.parametrize("over", [
    {"model_year": 2020},               # other model year
    {"model": "RANGER"},                # other model
    {"component": "AIR BAGS"},          # other system
    {"cmpl_type": "RC"},                # created by a recall investigation
    {"component": "UNKNOWN OR OTHER"},  # too vague to match
])
def test_non_matching_complaints_are_ignored(over):
    camp, _ = run([recall()], [complaint(1, 30, **over)])
    assert camp.loc["24V001000"].complaints_12m == 0
    assert not camp.loc["24V001000"].has_prior_complaints


def test_renamed_system_still_matches():
    camp, _ = run([recall(component="ENGINE:CYLINDER HEAD")],
                  [complaint(1, 30, component="ENGINE AND ENGINE COOLING")])
    assert camp.loc["24V001000"].complaints_12m == 1


def test_complaint_with_two_matching_components_counts_once():
    camp, _ = run([recall()], [
        complaint(1, 30, component="POWER TRAIN"),
        complaint(1, 30, component="POWER TRAIN:AUTOMATIC TRANSMISSION"),
    ])
    assert camp.loc["24V001000"].complaints_12m == 1


def test_complaint_counts_once_per_campaign_across_vehicle_lines_and_systems():
    camp, lines = run(
        [recall(record_id=1), recall(record_id=2, component="ELECTRICAL SYSTEM"),
         recall(record_id=3, model="EXPEDITION")],
        [complaint(1, 30, component="POWER TRAIN"), complaint(1, 30, component="ELECTRICAL SYSTEM"),
         complaint(2, 30, model="EXPEDITION")])
    assert camp.loc["24V001000"].complaints_12m == 2
    assert len(lines) == 3


def test_recalls_not_filed_by_ford_and_old_recalls_are_excluded():
    camp, _ = run(
        [recall(), recall(campaign_no="24V002000", mfr_name="MOBILITY WORKS"),
         recall(campaign_no="99V001000", report_received_date=pd.Timestamp("1999-05-01")),
         recall(campaign_no="24E001000", recall_type="E")],
        [complaint(1, 30)])
    assert list(camp.index) == ["24V001000"]


def test_lift_is_missing_without_prior_year_complaints():
    camp, _ = run([recall()], [complaint(1, 30)])
    assert pd.isna(camp.loc["24V001000"].lift_12m_vs_prior)
