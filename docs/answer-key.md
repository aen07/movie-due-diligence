# Answer key: complaints filed before each Ford recall

Ticket: VDEW-6 ([#6](https://github.com/aen07/vehicle-defect-early-warning/issues/6)). Use case UC-06, requirement FR-03.

The answer key lists every Ford recall with the owner complaints that came before it. Detectors are scored against it: a detector can only be expected to flag a recall early if complaints about that defect existed before the recall was filed.

Build it with:

```
python scripts/build_answer_key.py
```

It reads `data/processed/ford_complaints.parquet` and `ford_recalls.parquet` and writes:

| File | One row per | Main columns |
|---|---|---|
| `data/processed/answer_key.parquet` | recall campaign | vehicles, systems, `complaints_3m`, `complaints_6m`, `complaints_12m`, `complaints_prior_year`, `first_complaint_days_before`, `crash_or_fire_12m`, `has_prior_complaints`, `lift_12m_vs_prior` |
| `data/processed/answer_key_lines.parquet` | campaign x vehicle (make, model, model year) x system | the same counts per vehicle line |

## Scope

- **Vehicle recalls filed by Ford Motor Company** since 1 January 2000: 994 campaigns.
- **Excluded: recalls filed by other companies on Ford vehicles.** Van converters, ambulance builders and other upfitters file recalls that list a Ford make for parts they added. There were 183 of them, mostly 2005–2014. Owners almost never report those parts to NHTSA, and Ford cannot act on them. Including them made 2005–2009 look like a period with almost no early signal (18% of recalls with prior complaints, against 37% for Ford-filed recalls).
- **Excluded: equipment, tyre and child-seat recalls**, and recalls before 2000 (complaints start in 1995, so earlier recalls have little or no look-back).

## Matching rule (v1)

A complaint matches a recall when all of these hold:

1. **Same vehicle:** make, model and model year are equal.
2. **Same component system:** the top level of NHTSA's component path is equal, after merging systems NHTSA renamed or split over the years (for example `ENGINE AND ENGINE COOLING` and `ENGINE`, or the hydraulic, air and electric service brakes). The full alias list is `SYSTEM_ALIASES` in the script.
3. **Before the recall:** the complaint was received before the recall's report date (the date NHTSA received Ford's Part 573 defect report).

Also:

- **Excluded complaint sources:** complaints created by the recall or petition process itself (source codes RC, RP, DP), so the outcome cannot leak into the counts. This removed 699 complaints.
- **Excluded systems:** complaints and recall components with a vague system ("UNKNOWN OR OTHER", "OTHER/I AM NOT SURE") are not matched.
- **Counting:** each complaint is counted once per campaign, however many components or vehicle lines it matches.

**Why the top-level system and not the full component path:** 63% of complaint rows carry only the top level (for example `POWER TRAIN`), while recalls usually name a sub-component (`POWER TRAIN:AUTOMATIC TRANSMISSION:GEAR POSITION INDICATION`). Matching on the full path would drop most complaints.

## Results

| Measure | Value |
|---|---|
| Ford-filed vehicle recalls since 2000 | 994 |
| With at least one matching complaint in the 12 months before | 596 (60%) |
| With 5 or more in the 12 months before | 386 (39%) |
| With 5 or more in the 3 months before | 241 (24%) |
| Median matching complaints in the 12 months before | 2 |

Share of recalls with prior complaints, by who started the recall:

| Initiator | Recalls | With prior complaints |
|---|---|---|
| Ford (MFR) | 837 | 54% |
| NHTSA investigation (ODI) | 137 | 96% |
| NHTSA compliance office (OVSC) | 20 | 75% |

The 96% for NHTSA-initiated recalls is a useful sanity check: those recalls usually start from complaints, so nearly all of them should match.

By period:

| Recall filed | Recalls | With prior complaints |
|---|---|---|
| 2000–2004 | 140 | 65% |
| 2005–2009 | 62 | 37% |
| 2010–2014 | 98 | 54% |
| 2015–2019 | 176 | 56% |
| 2020–2024 | 282 | 58% |
| 2025–2026 | 236 | 71% |

Recalls with no prior complaints at all (398) include many on brand-new model years (recalls filed in or before the model year match less often), compliance and labelling issues (for example, a wrong tyre-pressure label), or defects found in Ford's own testing. No complaint-based detector can catch those, so detector coverage should be reported separately for recalls that had prior complaints.

## Match quality review

**Method:** 30 recalls were sampled, up to 5 per five-year period, among recalls with 3 or more matching complaints in the 12 months before. For each recall, 3 matched complaints were picked at random and judged against the recall's defect summary:

- **R:** the complaint describes the recalled defect.
- **P:** the complaint is about an earlier recall of the same defect, usually waiting for parts.
- **N:** unrelated to the defect.

The sample is reproduced by `scripts/sample_answer_key_review.py` (fixed seed). The judgements are in [review/answer_key_review.csv](review/answer_key_review.csv).

**Who reviewed:** Claude (an AI assistant) made these judgements, not a vehicle engineer. A human spot-check of the CSV is recommended before quoting the figures.

| Result | Value |
|---|---|
| Matched complaints that describe the recalled defect (R) | 32 of 90 (36%) |
| About an earlier recall of the same defect (P) | 8 of 90 (9%) |
| Unrelated (N) | 50 of 90 (56%) |
| Recalls with at least one relevant complaint among the 3 checked | 14 of 30 |

Precision rises with volume:

| Matching complaints in the 12 months before | Recalls reviewed | Share relevant |
|---|---|---|
| 3–10 | 9 | 15% |
| 11–50 | 9 | 33% |
| 51 or more | 12 | 53% |

What the review shows:

- **Matching on vehicle and system is coarse.** A popular vehicle receives a steady stream of complaints in every system. Two examples: a 2013 fuel delivery module crack matched complaints about fuel gauges and stalling, and a seat-belt pretensioner fire matched door-latch complaints under the same `STRUCTURE` system.
- **Defects that owners notice match well.** Examples: steering assist loss, door latches, cracked wheels, cruise-control switch fires and unexpected downshifts. In these cases all three sampled complaints described the defect, often months before the recall.
- **Some complaints are about earlier recalls.** Owners write to NHTSA when a recall exists but parts are unavailable. These complaints follow a recall rather than precede one, but they still count toward the next, related recall (for example, Takata airbag campaigns that were extended several times).

## How to use the answer key

- **Treat counts as upper bounds** of the real early signal, especially below about 10 complaints.
- **Score detectors on timing, not on raw counts:** did the detector flag the recalled vehicle and system before the recall date, and how early? The `answer_key_lines` table gives the vehicle and system to compare against.
- **Report two coverage numbers:** over all 994 recalls, and over the 596 with prior complaints.

## Planned improvements (v2)

- Match on the sub-component when both the complaint and the recall have one.
- Flag complaints that cite an existing recall or campaign number, and report counts with and without them.
- Use failure-mode tags from the LLM tagger (VDEW-13) and text similarity to the defect summary, then repeat this review to measure the change in precision.
