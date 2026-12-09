# Use case: vehicle defect early warning

| | |
|---|---|
| **Document** | Use-case and requirements specification |
| **Project** | Vehicle defect early warning (`vehicle-defect-early-warning`) |
| **First customer scenario** | Ford Motor Company vehicles (Ford, Lincoln, Mercury) |
| **Status** | Draft v0.1 |
| **Last updated** | 2026-12-09 |
| **Tracker** | GitHub Project board linked to this repository |

> This is a portfolio project run as a simulated customer engagement. It uses only public NHTSA data and is not affiliated with, endorsed by, or built for Ford Motor Company. "Customer" below means the simulated quality-engineering team the system is designed for.

---

## 1. Summary

Owners report vehicle problems to NHTSA, the US road-safety regulator, long before many of those problems become recalls. The signal is real but buried: hundreds of thousands of free-text complaints, coarse component labels, and dozens of models and years.

This project builds a system that reads every complaint, detects failure patterns that are rising faster than normal, gathers the evidence behind each one, and hands a quality engineer a cited risk brief to accept or dismiss. Success is measured by replaying history: for real recalls, would the system have raised the alarm, and how many weeks before the recall was filed?

## 2. Business problem

### 2.1 Context

- **Recalls are frequent and large.** The collected data has 247 Ford recall campaigns filed with NHTSA from January 2025 to November 2026, 152 of them in 2025 alone, against roughly 35 to 70 a year from 2017 to 2024. Those 247 campaigns list about 28 million potentially affected vehicles (summed across campaigns, so vehicles in more than one recall are counted more than once).
- **Most recalls are started by the manufacturer.** 208 of those 247 campaigns were manufacturer-initiated, so a manufacturer that finds a defect sooner can act sooner.
- **Warranty and recall cost is a known profit issue.** Ford has publicly named warranty and quality costs as a significant drag on earnings.
- **The early signal is public.** Ford owners filed 15,940 complaints with NHTSA in 2025 and 13,621 in 2026 up to 7 December.

### 2.2 Why the signal is missed today

| Pain point | Effect |
|---|---|
| Complaints are free text written by owners, with typos and vague wording | Hard to count reliably by failure type |
| NHTSA component labels are coarse (for example "POWER TRAIN", "ELECTRICAL SYSTEM") | Distinct failures are lumped together, so a small rising pattern is hidden inside a large, stable category |
| Volume differs hugely by model and year | A raw count increase may just mean more vehicles on the road |
| Evidence is spread across complaints, past recalls, investigations and service bulletins | Investigating one suspected issue means manual searching across several sources |
| Decisions and their reasons are not recorded in one place | Hard to explain later why a signal was or was not acted on |

## 3. Stakeholders and personas

| Persona | Role | What they need from the system |
|---|---|---|
| **Quality engineer** (primary user) | Monitors field quality for a vehicle line and investigates suspected defects | A short list of emerging issues worth investigating, with the evidence already gathered |
| **Field quality manager** | Owns the decision to escalate an issue | A clear brief with risk, affected vehicles and similar past cases; a record of decisions |
| **Product safety and compliance lead** | Responsible for regulatory reporting and recall decisions | Traceability: why each issue was raised, who decided what, and when |
| **Warranty finance analyst** | Forecasts warranty and recall cost | An estimate of exposure (vehicles affected) for issues that are escalated |
| **Data and platform team** (internal) | Runs the system | Reliable daily ingestion, monitoring, cost control |

## 4. Current and future process

### 4.1 Today (as-is)

1. Engineers periodically search complaint data by model and component.
2. They read complaints by hand to judge whether a pattern is real.
3. They search past recalls and service bulletins separately for similar cases.
4. Findings are written up in email or slides; decisions are not tracked in one place.

### 4.2 With the system (to-be)

1. New complaints are ingested daily and each one is tagged with a specific failure mode.
2. The detector flags model, year and failure-mode combinations whose complaint rate is rising abnormally.
3. Each flag opens a **signal** with the supporting complaints, a trend chart, and similar past recalls and bulletins.
4. The engineer investigates with the analyst assistant, which answers questions with cited records.
5. The engineer escalates or dismisses the signal, with a reason. Escalation produces a recall-risk brief.
6. Every action is recorded in an audit log.

The system recommends; people decide. It never files, publishes or acts on a recall itself.

## 5. Use cases

### UC-01 Ingest daily data

| | |
|---|---|
| **Actor** | Scheduler (system) |
| **Trigger** | Daily schedule |
| **Main flow** | Download new NHTSA files, keep Ford-family records, clean and validate them, load them into the database, record row counts and data freshness |
| **Alternative flows** | Download fails: retry, then alert the data team and keep serving the last good data. Schema changes: stop the load and alert rather than load bad data |
| **Outcome** | Database is current to the latest NHTSA publication, with a load report |

### UC-02 Tag complaints with a failure mode

| | |
|---|---|
| **Actor** | System |
| **Trigger** | New complaints loaded |
| **Main flow** | For each complaint, assign a specific failure mode from a fixed taxonomy (for example "rear camera: image black or frozen"), plus symptom, conditions (speed, weather) and severity flags. Store the tag with a confidence score and model version |
| **Alternative flows** | Low confidence: tag as "unclear" and keep the coarse NHTSA component |
| **Outcome** | Every complaint has a structured, versioned failure-mode tag |

### UC-03 Detect an emerging defect signal

| | |
|---|---|
| **Actor** | System |
| **Trigger** | Tags updated |
| **Main flow** | Aggregate complaints by model, model year and failure mode per month; compare against the expected level from history and similar vehicles; open a signal when the increase is significant. Attach severity factors (crashes, fires, injuries) |
| **Alternative flows** | Signal already open: add the new evidence to it instead of opening a duplicate |
| **Outcome** | A ranked list of open signals |

### UC-04 Investigate a signal

| | |
|---|---|
| **Actor** | Quality engineer |
| **Trigger** | Engineer opens a signal |
| **Main flow** | See the trend, the most representative complaints, and similar past recalls, investigations and service bulletins. Ask the analyst assistant questions such as "Do these complaints mention a specific speed range?" or "Was there a similar recall on the previous generation?" Every answer cites the records it used |
| **Alternative flows** | The assistant cannot find support for an answer: it says so instead of guessing |
| **Outcome** | The engineer understands the issue and its evidence |

### UC-05 Decide: escalate or dismiss

| | |
|---|---|
| **Actor** | Quality engineer, field quality manager |
| **Trigger** | Investigation complete |
| **Main flow** | Engineer escalates or dismisses the signal and records a reason. On escalation the system drafts a recall-risk brief (issue, evidence, affected model years, estimated vehicles in service, similar past cases) for the manager to review and edit |
| **Alternative flows** | Dismissed signals stay suppressed unless the rate rises again by a set margin |
| **Outcome** | Decision and reason recorded in the audit log; brief available for escalated signals |

### UC-06 Measure detection performance (backtest)

| | |
|---|---|
| **Actor** | Data and platform team |
| **Trigger** | New detector or model version |
| **Main flow** | Replay history month by month using only data available at that time. For each real recall, check whether a matching signal was raised before the recall's report date, and how early. Count signals that never led to a recall |
| **Outcome** | Lead time, recall coverage and alert volume per detector version, so changes are compared on evidence |

## 6. Functional requirements

Priority uses MoSCoW: **M**ust, **S**hould, **C**ould.

| ID | Requirement | Priority | Use case |
|---|---|---|---|
| FR-01 | Load NHTSA complaints, recalls, investigations and service bulletins for Ford, Lincoln and Mercury | M | UC-01 |
| FR-02 | Refresh data daily and record freshness and row counts | S | UC-01 |
| FR-03 | Link each recall to the complaints filed before it on the same model, year and component | M | UC-06 |
| FR-04 | Tag each complaint with a failure mode from a fixed taxonomy, with confidence and model version | M | UC-02 |
| FR-05 | Detect abnormal increases by model, year and failure mode, adjusted for fleet size | M | UC-03 |
| FR-06 | Rank signals using severity (crash, fire, injury, death) and growth | S | UC-03 |
| FR-07 | Show each signal with trend, representative complaints and similar past cases | M | UC-04 |
| FR-08 | Answer questions about a signal with citations to source records | M | UC-04 |
| FR-09 | Escalate or dismiss a signal with a required reason | M | UC-05 |
| FR-10 | Draft a recall-risk brief for escalated signals | S | UC-05 |
| FR-11 | Record every decision and generated brief in an audit log | M | UC-05 |
| FR-12 | Run a historical backtest and report lead time, coverage and alert volume | M | UC-06 |
| FR-13 | Role-based access: viewer, engineer, manager | C | All |

## 7. Non-functional requirements

| Area | Requirement |
|---|---|
| **Explainability** | Every signal and every assistant answer links to the source records behind it |
| **Human control** | No automated external action; escalation requires a named person |
| **Traceability** | Decisions, reasons, model versions and prompts are logged and reproducible |
| **Backtest integrity** | Backtests use only data available at the replayed date (no look-ahead) |
| **Privacy** | Owner names and dealer phone numbers are dropped at ingestion; no attempt to identify complainants |
| **Safety of AI inputs** | Complaint text is treated as data; instructions inside complaints must not change system behaviour |
| **Performance** | Signal list and signal detail load in under 2 seconds; assistant answers in under 15 seconds (targets) |
| **Cost** | LLM tagging cost per 1,000 complaints is tracked and reported |
| **Operations** | Health checks, structured logs, alert on failed ingestion |

## 8. Data sources

All data is public, from NHTSA bulk files at `https://static.nhtsa.gov/odi/ffdd/`, updated daily. Counts are from the 2026-12-09 collection.

| Source | Use | Ford-family volume |
|---|---|---|
| Owner complaints | Main signal | 332,256 complaints, 1995 to Dec 2026 |
| Recalls | Ground truth for backtests; similar-case evidence | 2,012 campaigns |
| Investigations | Ground truth (investigations opened); evidence | 710, of which 191 led to a recall |
| Service bulletins | Evidence of known issues and fixes | 16,274, up to Dec 2024 |

Known gaps: no fleet-size (vehicles in service) data in NHTSA files, so a proxy is needed; service bulletins after 2024 are not yet published in bulk.

## 9. Success metrics

These are targets to test against, not results.

| Metric | Definition | Target |
|---|---|---|
| **Recall coverage** | Share of backtest recalls with a matching signal raised before the recall report date | Beat the statistical baseline; aim for 60% or more |
| **Detection lead time** | Median weeks between first matching signal and recall report date | Report the median; aim for 8 weeks or more |
| **Alert volume** | New signals per month a team would need to review | Low enough for one engineer to review (aim under 20 a month) |
| **Tagging accuracy** | Failure-mode tag agreement with a hand-labelled set | 85% or more |
| **Citation accuracy** | Share of assistant claims supported by the cited records | 95% or more |
| **Investigation time** | Time to assemble evidence for one signal, versus manual search | Measured in a timed walkthrough |

The plain statistical detector (counts without AI tagging) is the baseline. The AI components must show improvement over it on the same backtest.

## 10. Scope

**In scope:** Ford, Lincoln and Mercury vehicles; the four NHTSA sources above; detection, investigation, decision workflow, backtesting; a web dashboard and API.

**Out of scope:** tyres, child seats and equipment recalls; private warranty or telematics data; any automated contact with regulators or owners; other manufacturers (the design should allow adding them later).

## 11. Assumptions and risks

| Risk | Impact | Mitigation |
|---|---|---|
| Complaints are voluntary, so popular models get more | False signals from fleet size alone | Normalise by a fleet-size proxy and compare against each vehicle's own history |
| Recall-to-complaint matching is imperfect | Backtest numbers are noisy | Match on model, year and component with a documented rule; hand-check a sample |
| LLM tagging errors | Wrong failure modes, missed or false signals | Fixed taxonomy, hand-labelled eval set, confidence threshold, version every model |
| Assistant states unsupported claims | Wrong decisions | Answers must cite records; citation checks in evals; refuse when unsupported |
| Instructions hidden in complaint text | Assistant manipulated | Treat complaint text as data; include injection cases in the eval set |
| Look-ahead leakage in backtests | Overstated results | Replay with only data received before each date |
| Some recalls have no complaint signal at all (for example, found in manufacturer testing) | Coverage ceiling below 100% | Report coverage for recalls that had prior complaints separately |

## 12. Milestones

| Milestone | Outcome |
|---|---|
| M1 Data foundation | Clean Ford-family data loaded; daily refresh designed (collection done) |
| M2 Ground truth and baseline | Recall-to-complaint answer key; statistical detector with first backtest numbers |
| M3 AI complaint understanding | Failure-mode taxonomy, tagger with eval set, detector rerun on fine-grained tags |
| M4 Analyst assistant | Search over complaints, recalls and bulletins; cited answers; assistant evals |
| M5 Product and deployment | Dashboard, decision workflow, audit log, briefs, CI, deployment |
| M6 Portfolio | Case study, architecture document, demo video, results in README |

Tasks, owners and status are tracked on the GitHub Project board.

## 13. Glossary

| Term | Meaning |
|---|---|
| **NHTSA** | National Highway Traffic Safety Administration, the US road-safety regulator |
| **Complaint** | A vehicle owner's report of a safety problem filed with NHTSA |
| **Recall (campaign)** | An official notice that a defect must be fixed, identified by a campaign number such as 21V074000 |
| **Investigation** | A defect probe opened by NHTSA, which may lead to a recall |
| **Service bulletin** | A manufacturer's repair instruction to dealers for a known issue |
| **Failure mode** | A specific way a component fails, finer than NHTSA's component label |
| **Signal** | An abnormal rise in complaints for one model, year and failure mode, opened for review |
| **Backtest** | Replaying history to measure whether and how early the system would have flagged real recalls |
| **Lead time** | Weeks between the first signal and the recall report date |
