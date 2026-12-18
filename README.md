# ClinicalTrials.gov Biotech & Pharma Catalyst Starter (CLI + n8n)

[![CI](https://github.com/PastLiiight/clinicaltrials-biotech-n8n-starter/actions/workflows/ci.yml/badge.svg)](https://github.com/PastLiiight/clinicaltrials-biotech-n8n-starter/actions/workflows/ci.yml)
[![Daily Biotech Catalyst Snapshot](https://github.com/PastLiiight/clinicaltrials-biotech-n8n-starter/actions/workflows/daily-snapshot.yml/badge.svg)](https://github.com/PastLiiight/clinicaltrials-biotech-n8n-starter/actions/workflows/daily-snapshot.yml)

Zero-dependency Python 3 CLI and ready-to-import 15-node production n8n workflow template (with 4 color-coded Sticky Notes) for monitoring U.S. **ClinicalTrials.gov v2** Phase 2/3 commercial pharma and biotech catalysts, trial completions, upcoming primary-completion readouts, clinical results postings, and trial terminations (`why_stopped`).

- **Browse today's live 15-study Phase 2/3 biotech catalyst table:** [LIVE-BIOTECH-CATALYSTS.md](./LIVE-BIOTECH-CATALYSTS.md) *(auto-refreshed daily via GitHub Actions)*
- **Run hosted on Apify Store:** [ClinicalTrials.gov Biotech & Pharma Trial Diff Monitor](https://apify.com/zhengheee/clinicaltrials-biotech-diff)
- **Need custom biotech + SEC/FDA catalyst briefings ($199/mo)?** [Request a watchlist at pastlight.dev](https://pastlight.dev/)

## What Is Included
- **`fetch_trials.py`**: Pure Python 3 standard-library CLI (zero `pip install` needed) querying the official `https://clinicaltrials.gov/api/v2/studies` API with `INDUSTRY` Phase 2/3 defaults, catalyst signal tagging (`TRIAL_HALTED`, `PHASE3_LATE_STAGE`, `UPCOMING_READOUT_90D`, `RESULTS_RECENTLY_POSTED`, `LARGE_ENROLLMENT`), `HIGH` / `MEDIUM` / `LOW` priority scoring, and day-stable `snapshot_sha256` fingerprints.
- **`n8n-biotech-catalyst-alert.json`**: 15-node production n8n workflow (+ 4 color-coded Sticky Notes) with weekday UTC + manual dual triggers, centralized `Workflow Config`, `nct_id + status + snapshot_sha256` deduplication, 3-tier Switch routing (`CRITICAL` Phase 3 halts/completions/endpoint changes, `NOTABLE` Phase 1/2 progress, `NO_CHANGE` quiet archive), parallel Slack Block Kit + Discord (`<=2000` char) alerts, Google Sheets research ledger, and dedicated Error Trigger alerts.
- **Hosted Cloud Actor**: Run zero-maintenance daily biotech catalyst schedules, MCP AI agent lookups, or n8n pipelines on Apify (`128 MB` RAM, zero proxy cost) at [apify.com/zhengheee/clinicaltrials-biotech-diff](https://apify.com/zhengheee/clinicaltrials-biotech-diff).

## Quickstart (CLI)

Requires Python 3.10+ with no third-party dependencies:

```bash
python fetch_trials.py --days 14 --limit 20
```

Filter commercial Phase 2/3 oncology or diabetes trials and output structured JSON:

```bash
python fetch_trials.py --days 14 --condition "Type 2 Diabetes" --limit 25 --json
```

Track recently halted (`TERMINATED`, `SUSPENDED`, `WITHDRAWN`) biotech trials with extracted `why_stopped` reasons and write a Markdown catalyst brief:

```bash
python fetch_trials.py --days 30 --status TERMINATED,SUSPENDED,WITHDRAWN --only-catalysts --out BIOTECH_CATALYST_BRIEF.md
```

### CLI Options
| Flag | Default | Description |
| --- | --- | --- |
| `--days` | `14` | Lookback window in calendar days (`1` to `365`) on `LastUpdatePostDate`. |
| `--condition` | `""` | Optional disease or medical condition filter (e.g. `Non-Small Cell Lung Cancer`, `Obesity`). |
| `--intervention` | `""` | Optional drug, biologic, or therapy filter (e.g. `semaglutide`, `pembrolizumab`). |
| `--sponsor` | `""` | Optional pharma/biotech sponsor or collaborator filter (e.g. `Novo Nordisk`, `Daiichi Sankyo`). |
| `--query` | `""` | Optional free-text search term across study metadata (e.g. `GLP-1`, `ADC`, `CRISPR`). |
| `--phase` | `PHASE2,PHASE3` | Comma-separated phases (`EARLY_PHASE1`, `PHASE1`, `PHASE2`, `PHASE3`, `PHASE4`, `NA`) or `all`. |
| `--status` | `""` | Comma-separated statuses (`RECRUITING`, `COMPLETED`, `TERMINATED`, `SUSPENDED`, `WITHDRAWN`, etc.). |
| `--include-academic` | `false` | Include academic, hospital, and NIH sponsors alongside commercial `INDUSTRY` sponsors. |
| `--only-catalysts` | `false` | Return only trials flagged as biotech catalysts (halts, new results, Phase 2/3 readouts or completions). |
| `--limit` | `20` | Maximum total deduplicated trials to return (`1` to `200`). |
| `--json` | `false` | Output structured JSON instead of a Markdown brief. |
| `--out` | `""` | Write output to a file path instead of stdout. |

## Sample JSON Output (Live ClinicalTrials.gov v2 Record)

```json
{
  "nct_id": "NCT06534411",
  "brief_title": "A Research Study to See How Much CagriSema Lowers Blood Sugar and Body Weight Compared to Tirzepatide in People With Type 2 Diabetes Treated With Metformin, SGLT2 Inhibitor or Both",
  "overall_status": "COMPLETED",
  "why_stopped": null,
  "phases": ["PHASE3"],
  "study_type": "INTERVENTIONAL",
  "lead_sponsor": "Novo Nordisk A/S",
  "sponsor_class": "INDUSTRY",
  "conditions": ["Diabetes Mellitus, Type 2"],
  "interventions": ["DRUG: Cagrilintide", "DRUG: Semaglutide", "DRUG: Tirzepatide"],
  "enrollment_count": 1023,
  "enrollment_type": "ACTUAL",
  "primary_outcome_measures": [
    "Change in Glycated Haemoglobin (HbA1c)",
    "Relative Change in Body Weight"
  ],
  "start_date": "2024-11-05",
  "primary_completion_date": "2026-06-02",
  "primary_completion_type": "ACTUAL",
  "days_to_primary_completion": -198,
  "completion_date": "2026-07-09",
  "last_update_post_date": "2026-12-17",
  "results_first_post_date": null,
  "has_results": false,
  "location_count": 164,
  "catalyst_signals": [
    "PHASE3_LATE_STAGE",
    "INDUSTRY_SPONSORED",
    "TRIAL_COMPLETED",
    "LARGE_ENROLLMENT"
  ],
  "signal_priority": "HIGH",
  "study_url": "https://clinicaltrials.gov/study/NCT06534411",
  "snapshot_sha256": "0bb5c7b5772bd257f8d46991266888ee163791a7f8d0524893ef1ed063f52092"
}
```

## n8n Workflow Import Guide (15 Functional Nodes + 4 Sticky Notes)

1. Open your n8n workspace and click **Workflows -> Import from File**, then select `n8n-biotech-catalyst-alert.json`.
2. Attach an **HTTP Header Auth** credential (`Authorization: Bearer <APIFY_API_TOKEN>`) in **Fetch Apify Clinical Trials** to call the hosted [ClinicalTrials.gov Biotech & Pharma Trial Diff Monitor](https://apify.com/zhengheee/clinicaltrials-biotech-diff).
3. Connect your **Slack** and **Google Sheets** credentials and set env vars `DISCORD_WEBHOOK_URL`, `ERROR_WEBHOOK_URL`, `SLACK_CHANNEL_ID`, and `BIOTECH_LEDGER_SHEET_ID`.
4. Optional: customize `query` (`GLP-1 OR ADC OR bispecific OR CRISPR`), `condition`, `intervention`, `sponsor`, and `readout_critical_days` (default `90`) in the centralized **Workflow Config** node.
5. Click **Manual Test Run** to verify `CRITICAL` Phase 3 alerts and Google Sheets research ledger rows, then toggle **Active** for weekday `11:00 UTC` automation.

## Data Sources & Compliance
- Queries exclusively the public U.S. National Library of Medicine ClinicalTrials.gov v2 REST API (`https://clinicaltrials.gov/api/v2/studies`) with no login wall or API key required.
- Not affiliated with or endorsed by the NIH or NLM. Provided for biotech research, competitive intelligence, and workflow automation; verify original ClinicalTrials.gov records before making clinical or investment decisions.

## Hosted Cloud Feed & Custom Biotech Watchlists
- **Hosted Apify Actor (`128 MB`, zero proxy cost, MCP-ready)**: [apify.com/zhengheee/clinicaltrials-biotech-diff](https://apify.com/zhengheee/clinicaltrials-biotech-diff)
- **Custom Private Biotech Catalyst Briefings & Cross-Linked SEC/FDA Watchlists**: [pastlight.dev](https://pastlight.dev/)
