from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

CLINICALTRIALS_ENDPOINT = "https://clinicaltrials.gov/api/v2/studies"
USER_AGENT = "PastLight-ClinicalTrialsBiotechStarter/1.0 (+https://pastlight.dev/)"
APIFY_ACTOR_URL = "https://apify.com/zhengheee/clinicaltrials-biotech-diff"
PASTLIGHT_URL = "https://pastlight.dev/"

PROJECTED_FIELDS = ",".join(
    [
        "NCTId",
        "BriefTitle",
        "OfficialTitle",
        "OverallStatus",
        "WhyStopped",
        "Phase",
        "StudyType",
        "LeadSponsorName",
        "LeadSponsorClass",
        "CollaboratorName",
        "Condition",
        "InterventionType",
        "InterventionName",
        "EnrollmentCount",
        "EnrollmentType",
        "PrimaryOutcomeMeasure",
        "StartDate",
        "PrimaryCompletionDate",
        "PrimaryCompletionDateType",
        "CompletionDate",
        "LastUpdatePostDate",
        "ResultsFirstPostDate",
        "LocationCountry",
        "HasResults",
    ]
)

VALID_PHASES = {"EARLY_PHASE1", "PHASE1", "PHASE2", "PHASE3", "PHASE4", "NA"}
PHASE_ALIASES = {
    "EARLY1": "EARLY_PHASE1",
    "EARLYPHASE1": "EARLY_PHASE1",
    "1": "PHASE1",
    "P1": "PHASE1",
    "PHASE_1": "PHASE1",
    "2": "PHASE2",
    "P2": "PHASE2",
    "PHASE_2": "PHASE2",
    "3": "PHASE3",
    "P3": "PHASE3",
    "PHASE_3": "PHASE3",
    "4": "PHASE4",
    "P4": "PHASE4",
    "PHASE_4": "PHASE4",
    "N_A": "NA",
    "NOT_APPLICABLE": "NA",
}
VALID_STATUSES = {
    "ACTIVE_NOT_RECRUITING",
    "COMPLETED",
    "ENROLLING_BY_INVITATION",
    "NOT_YET_RECRUITING",
    "RECRUITING",
    "SUSPENDED",
    "TERMINATED",
    "WITHDRAWN",
    "AVAILABLE",
    "NO_LONGER_AVAILABLE",
    "TEMPORARILY_NOT_AVAILABLE",
    "APPROVED_FOR_MARKETING",
    "WITHHELD",
    "UNKNOWN",
}
HALTED_STATUSES = {"TERMINATED", "SUSPENDED", "WITHDRAWN"}


def clean_text(val: object) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", " ", str(val)).strip()


def dedupe_strings(items: object) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    if not isinstance(items, list):
        return out
    for item in items:
        txt = clean_text(item)
        if txt and txt not in seen:
            seen.add(txt)
            out.append(txt)
    return out


def parse_iso_day(date_str: str | None) -> datetime.date | None:
    if not date_str:
        return None
    s = clean_text(date_str)
    full = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if full:
        try:
            return datetime.date(int(full.group(1)), int(full.group(2)), int(full.group(3)))
        except ValueError:
            return None
    ym = re.match(r"^(\d{4})-(\d{2})$", s)
    if ym:
        try:
            return datetime.date(int(ym.group(1)), int(ym.group(2)), 1)
        except ValueError:
            return None
    return None


def compute_days_until(date_str: str | None, today: datetime.date | None = None) -> int | None:
    target = parse_iso_day(date_str)
    if target is None:
        return None
    ref = today if today is not None else datetime.datetime.now(datetime.timezone.utc).date()
    return (target - ref).days


def parse_phase_list(raw: str) -> list[str]:
    if not raw.strip():
        return ["PHASE2", "PHASE3"]
    if raw.strip().lower() == "all":
        return []
    out: list[str] = []
    seen: set[str] = set()
    for part in raw.split(","):
        key = re.sub(r"[\s-]+", "_", clean_text(part).upper())
        mapped = key if key in VALID_PHASES else PHASE_ALIASES.get(key) or PHASE_ALIASES.get(key.replace("_", ""))
        if mapped and mapped in VALID_PHASES and mapped not in seen:
            seen.add(mapped)
            out.append(mapped)
    return out


def parse_status_list(raw: str) -> list[str]:
    if not raw.strip():
        return []
    out: list[str] = []
    seen: set[str] = set()
    for part in raw.split(","):
        key = re.sub(r"[\s-]+", "_", clean_text(part).upper())
        if key in VALID_STATUSES and key not in seen:
            seen.add(key)
            out.append(key)
    return out


def compute_snapshot_sha256(record: dict[str, object]) -> str:
    canonical = {
        "nct_id": record["nct_id"],
        "brief_title": record["brief_title"],
        "official_title": record["official_title"],
        "overall_status": record["overall_status"],
        "why_stopped": record["why_stopped"],
        "phases": record["phases"],
        "study_type": record["study_type"],
        "lead_sponsor": record["lead_sponsor"],
        "sponsor_class": record["sponsor_class"],
        "collaborators": record["collaborators"],
        "conditions": record["conditions"],
        "interventions": record["interventions"],
        "enrollment_count": record["enrollment_count"],
        "enrollment_type": record["enrollment_type"],
        "primary_outcome_measures": record["primary_outcome_measures"],
        "start_date": record["start_date"],
        "primary_completion_date": record["primary_completion_date"],
        "primary_completion_type": record["primary_completion_type"],
        "completion_date": record["completion_date"],
        "last_update_post_date": record["last_update_post_date"],
        "results_first_post_date": record["results_first_post_date"],
        "has_results": record["has_results"],
        "locations_countries": record["locations_countries"],
        "location_count": record["location_count"],
    }
    payload = json.dumps(canonical, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def classify_catalysts(
    record: dict[str, object],
    days: int,
    today: datetime.date,
) -> tuple[list[str], str, bool]:
    signals: list[str] = []
    status = str(record["overall_status"])
    phases = record["phases"] if isinstance(record["phases"], list) else []
    is_halted = status in HALTED_STATUSES
    is_industry = record["sponsor_class"] == "INDUSTRY"
    is_phase3 = "PHASE3" in phases
    is_phase2 = "PHASE2" in phases
    is_late_or_mid = is_phase2 or is_phase3
    is_completed = status == "COMPLETED"
    has_results = bool(record["has_results"])

    if is_halted:
        signals.append("TRIAL_HALTED")
    if is_phase3:
        signals.append("PHASE3_LATE_STAGE")
    elif is_phase2:
        signals.append("PHASE2_MID_STAGE")
    if is_industry:
        signals.append("INDUSTRY_SPONSORED")
    if is_completed:
        signals.append("TRIAL_COMPLETED")

    results_recently_posted = False
    if has_results:
        signals.append("RESULTS_POSTED")
        res_day = parse_iso_day(str(record["results_first_post_date"] or ""))
        if res_day is not None and (today - res_day).days <= days + 1:
            results_recently_posted = True
            signals.append("RESULTS_RECENTLY_POSTED")

    is_active = status in {"RECRUITING", "ACTIVE_NOT_RECRUITING", "ENROLLING_BY_INVITATION"}
    days_to_readout = record["days_to_primary_completion"]
    upcoming90 = is_active and isinstance(days_to_readout, int) and 0 <= days_to_readout <= 90
    upcoming180 = is_active and isinstance(days_to_readout, int) and 90 < days_to_readout <= 180
    if upcoming90:
        signals.append("UPCOMING_READOUT_90D")
    elif upcoming180:
        signals.append("UPCOMING_READOUT_180D")

    enrollment = record["enrollment_count"]
    if isinstance(enrollment, int) and enrollment >= 200:
        signals.append("LARGE_ENROLLMENT")

    priority = "LOW"
    if (
        (is_halted and (is_industry or is_late_or_mid))
        or (results_recently_posted and (is_industry or is_late_or_mid))
        or (is_phase3 and is_industry and (upcoming90 or is_completed))
    ):
        priority = "HIGH"
    elif (
        is_halted
        or has_results
        or (is_industry and is_late_or_mid)
        or upcoming90
        or upcoming180
    ):
        priority = "MEDIUM"

    is_catalyst = (
        priority == "HIGH"
        or is_halted
        or results_recently_posted
        or (is_late_or_mid and (upcoming90 or upcoming180 or is_completed or has_results))
    )
    return signals, priority, is_catalyst


def normalize_study(
    study: dict[str, object],
    days: int = 14,
    today: datetime.date | None = None,
) -> tuple[dict[str, object], bool] | None:
    proto = study.get("protocolSection")
    if not isinstance(proto, dict):
        return None
    ident = proto.get("identificationModule") if isinstance(proto.get("identificationModule"), dict) else {}
    nct_id = clean_text(ident.get("nctId"))
    if not nct_id:
        return None

    ref_today = today if today is not None else datetime.datetime.now(datetime.timezone.utc).date()
    status_mod = proto.get("statusModule") if isinstance(proto.get("statusModule"), dict) else {}
    sponsor_mod = proto.get("sponsorCollaboratorsModule") if isinstance(proto.get("sponsorCollaboratorsModule"), dict) else {}
    design_mod = proto.get("designModule") if isinstance(proto.get("designModule"), dict) else {}
    cond_mod = proto.get("conditionsModule") if isinstance(proto.get("conditionsModule"), dict) else {}
    arms_mod = proto.get("armsInterventionsModule") if isinstance(proto.get("armsInterventionsModule"), dict) else {}
    out_mod = proto.get("outcomesModule") if isinstance(proto.get("outcomesModule"), dict) else {}
    loc_mod = proto.get("contactsLocationsModule") if isinstance(proto.get("contactsLocationsModule"), dict) else {}

    brief_title = clean_text(ident.get("briefTitle"))
    official_title = clean_text(ident.get("officialTitle")) or brief_title
    overall_status = clean_text(status_mod.get("overallStatus")).upper() or "UNKNOWN"
    why_stopped = clean_text(status_mod.get("whyStopped")) or None
    phases = dedupe_strings(design_mod.get("phases"))
    study_type = clean_text(design_mod.get("studyType")).upper() or "UNKNOWN"

    lead_obj = sponsor_mod.get("leadSponsor") if isinstance(sponsor_mod.get("leadSponsor"), dict) else {}
    lead_sponsor = clean_text(lead_obj.get("name"))
    sponsor_class = clean_text(lead_obj.get("class")).upper() or "UNKNOWN"
    raw_collabs = sponsor_mod.get("collaborators") if isinstance(sponsor_mod.get("collaborators"), list) else []
    collaborators = dedupe_strings([c.get("name") for c in raw_collabs if isinstance(c, dict)])
    conditions = dedupe_strings(cond_mod.get("conditions"))

    raw_intrs = arms_mod.get("interventions") if isinstance(arms_mod.get("interventions"), list) else []
    intr_list: list[str] = []
    for it in raw_intrs:
        if not isinstance(it, dict):
            continue
        name = clean_text(it.get("name"))
        itype = clean_text(it.get("type")).upper()
        if name:
            intr_list.append(f"{itype}: {name}" if itype else name)
    interventions = dedupe_strings(intr_list)

    enroll_obj = design_mod.get("enrollmentInfo") if isinstance(design_mod.get("enrollmentInfo"), dict) else {}
    raw_count = enroll_obj.get("count")
    enrollment_count = int(raw_count) if isinstance(raw_count, (int, float)) and not isinstance(raw_count, bool) else None
    enrollment_type = clean_text(enroll_obj.get("type")).upper() or None

    raw_outcomes = out_mod.get("primaryOutcomes") if isinstance(out_mod.get("primaryOutcomes"), list) else []
    primary_outcomes = dedupe_strings([o.get("measure") for o in raw_outcomes if isinstance(o, dict)])[:10]

    def get_date(key: str) -> str | None:
        obj = status_mod.get(key)
        if isinstance(obj, dict):
            return clean_text(obj.get("date")) or None
        return None

    def get_type(key: str) -> str | None:
        obj = status_mod.get(key)
        if isinstance(obj, dict):
            return clean_text(obj.get("type")).upper() or None
        return None

    start_date = get_date("startDateStruct")
    primary_completion_date = get_date("primaryCompletionDateStruct")
    primary_completion_type = get_type("primaryCompletionDateStruct")
    days_to_readout = compute_days_until(primary_completion_date, ref_today)
    completion_date = get_date("completionDateStruct")
    last_update_post_date = get_date("lastUpdatePostDateStruct") or ref_today.isoformat()
    results_first_post_date = get_date("resultsFirstPostDateStruct")
    has_results = bool(study.get("hasResults"))

    raw_locs = loc_mod.get("locations") if isinstance(loc_mod.get("locations"), list) else []
    locations_countries = dedupe_strings([loc.get("country") for loc in raw_locs if isinstance(loc, dict)])
    location_count = len(raw_locs)

    record: dict[str, object] = {
        "nct_id": nct_id,
        "brief_title": brief_title,
        "official_title": official_title,
        "overall_status": overall_status,
        "why_stopped": why_stopped,
        "phases": phases,
        "study_type": study_type,
        "lead_sponsor": lead_sponsor,
        "sponsor_class": sponsor_class,
        "collaborators": collaborators,
        "conditions": conditions,
        "interventions": interventions,
        "enrollment_count": enrollment_count,
        "enrollment_type": enrollment_type,
        "primary_outcome_measures": primary_outcomes,
        "start_date": start_date,
        "primary_completion_date": primary_completion_date,
        "primary_completion_type": primary_completion_type,
        "days_to_primary_completion": days_to_readout,
        "completion_date": completion_date,
        "last_update_post_date": last_update_post_date,
        "results_first_post_date": results_first_post_date,
        "has_results": has_results,
        "locations_countries": locations_countries,
        "location_count": location_count,
    }

    signals, priority, is_catalyst = classify_catalysts(record, days, ref_today)
    record["catalyst_signals"] = signals
    record["signal_priority"] = priority
    record["study_url"] = f"https://clinicaltrials.gov/study/{urllib.parse.quote(nct_id, safe='')}"
    record["snapshot_sha256"] = compute_snapshot_sha256(record)
    return record, is_catalyst


def fetch_json_with_retry(url: str, timeout: float = 25.0, max_attempts: int = 3) -> dict[str, object]:
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    last_err: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:300]
            if exc.code not in {429, 500, 502, 503, 504} or attempt == max_attempts:
                raise RuntimeError(f"ClinicalTrials.gov HTTP {exc.code}: {body}") from None
            time.sleep(0.7 * attempt)
        except (urllib.error.URLError, TimeoutError) as exc:
            last_err = exc
            if attempt < max_attempts:
                time.sleep(0.7 * attempt)
                continue
            raise RuntimeError(f"ClinicalTrials.gov network error: {exc}") from None
    raise RuntimeError(f"ClinicalTrials.gov request failed: {last_err}")


def fetch_trials(
    days: int = 14,
    condition: str = "",
    intervention: str = "",
    sponsor: str = "",
    query: str = "",
    phases: list[str] | None = None,
    statuses: list[str] | None = None,
    industry_only: bool = True,
    only_catalysts: bool = False,
    limit: int = 20,
) -> tuple[list[dict[str, object]], int]:
    days_clamped = max(1, min(365, int(days)))
    limit_clamped = max(1, min(200, int(limit)))
    today = datetime.datetime.now(datetime.timezone.utc).date()
    since_str = (today - datetime.timedelta(days=days_clamped)).isoformat()

    adv_clauses = [f"AREA[LastUpdatePostDate]RANGE[{since_str},MAX]"]
    if industry_only:
        adv_clauses.append("AREA[LeadSponsorClass]INDUSTRY")
    phase_list = phases if phases is not None else ["PHASE2", "PHASE3"]
    if len(phase_list) == 1:
        adv_clauses.append(f"AREA[Phase]{phase_list[0]}")
    elif len(phase_list) > 1:
        adv_clauses.append("(" + " OR ".join(f"AREA[Phase]{p}" for p in phase_list) + ")")

    page_size = 100 if only_catalysts else min(100, max(20, limit_clamped))
    max_pages = 5 if only_catalysts else max(1, (limit_clamped + page_size - 1) // page_size)

    records: list[dict[str, object]] = []
    seen: set[str] = set()
    page_token = ""
    total_matching = 0

    for page in range(max_pages):
        if len(records) >= limit_clamped:
            break
        params: dict[str, str] = {
            "filter.advanced": " AND ".join(adv_clauses),
            "fields": PROJECTED_FIELDS,
            "sort": "LastUpdatePostDate:desc",
            "pageSize": str(page_size),
            "countTotal": "true",
        }
        if statuses:
            params["filter.overallStatus"] = ",".join(statuses)
        if clean_text(query):
            params["query.term"] = clean_text(query)
        if clean_text(condition):
            params["query.cond"] = clean_text(condition)
        if clean_text(intervention):
            params["query.intr"] = clean_text(intervention)
        if clean_text(sponsor):
            params["query.spons"] = clean_text(sponsor)
        if page_token:
            params["pageToken"] = page_token

        url = f"{CLINICALTRIALS_ENDPOINT}?{urllib.parse.urlencode(params)}"
        data = fetch_json_with_retry(url)
        if page == 0 and isinstance(data.get("totalCount"), int):
            total_matching = int(data["totalCount"])

        studies = data.get("studies")
        if not isinstance(studies, list) or not studies:
            break

        for study in studies:
            if not isinstance(study, dict):
                continue
            parsed = normalize_study(study, days=days_clamped, today=today)
            if parsed is None:
                continue
            rec, is_cat = parsed
            nct_id = str(rec["nct_id"])
            if nct_id in seen:
                continue
            seen.add(nct_id)
            if only_catalysts and not is_cat:
                continue
            records.append(rec)
            if len(records) >= limit_clamped:
                break

        next_token = data.get("nextPageToken")
        page_token = str(next_token) if isinstance(next_token, str) and next_token else ""
        if not page_token:
            break

    return records, total_matching


def render_markdown(records: list[dict[str, object]], total_matching: int, days: int) -> str:
    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    high_count = sum(1 for r in records if r.get("signal_priority") == "HIGH")
    halted_count = sum(1 for r in records if r.get("overall_status") in HALTED_STATUSES)
    lines = [
        "# US ClinicalTrials.gov v2 Biotech Catalyst Brief",
        "",
        f"- Generated: `{now_utc}`",
        f"- Lookback Window: Last `{days}` days (`LastUpdatePostDate`)",
        f"- Returned Trials: `{len(records)}` (Matching Upstream: `{total_matching}` | High Priority: `{high_count}` | Halted: `{halted_count}`)",
        "",
    ]

    if not records:
        lines.append("_No clinical trials matched the specified filter criteria._")
        lines.append("")
    else:
        lines.append("| Priority | NCT ID | Phase | Status | Lead Sponsor | Readout Date | Signals |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for rec in records:
            phases = ", ".join(rec["phases"]) if isinstance(rec["phases"], list) and rec["phases"] else "NA"
            signals = ", ".join(rec["catalyst_signals"]) if isinstance(rec["catalyst_signals"], list) else ""
            readout = str(rec["primary_completion_date"] or "n/a")
            days_left = rec["days_to_primary_completion"]
            if isinstance(days_left, int) and days_left >= 0:
                readout = f"{readout} ({days_left}d)"
            sponsor = clean_text(rec["lead_sponsor"]).replace("|", "/")
            lines.append(
                f"| **{rec['signal_priority']}** | [{rec['nct_id']}]({rec['study_url']}) | {phases} | {rec['overall_status']} | {sponsor} | {readout} | `{signals}` |"
            )
        lines.append("")
        lines.append("## Highlighted Trial Details")
        lines.append("")
        for rec in records[:10]:
            conds = ", ".join(rec["conditions"][:3]) if isinstance(rec["conditions"], list) else ""
            intrs = ", ".join(rec["interventions"][:3]) if isinstance(rec["interventions"], list) else ""
            lines.append(f"### [{rec['nct_id']}]({rec['study_url']}) — {rec['brief_title']}")
            lines.append(
                f"- **Sponsor**: {rec['lead_sponsor']} (`{rec['sponsor_class']}`) | **Status**: `{rec['overall_status']}` | **Enrollment**: `{rec['enrollment_count']}` across `{rec['location_count']}` sites"
            )
            if conds:
                lines.append(f"- **Conditions**: {conds}")
            if intrs:
                lines.append(f"- **Interventions**: {intrs}")
            if rec.get("why_stopped"):
                lines.append(f"- **Why Stopped**: {rec['why_stopped']}")
            lines.append(f"- **Snapshot SHA-256**: `{rec['snapshot_sha256']}`")
            lines.append("")

    lines.extend(
        [
            "---",
            f"- **Hosted Cloud Actor (128 MB, zero proxy, n8n/MCP ready)**: [apify.com/zhengheee/clinicaltrials-biotech-diff]({APIFY_ACTOR_URL})",
            f"- **Custom Private Biotech Catalyst Briefings & Watchlists**: [pastlight.dev]({PASTLIGHT_URL})",
        ]
    )
    return "\n".join(lines) + "\n"


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fetch_trials.py",
        description="Zero-dependency ClinicalTrials.gov v2 Phase 2/3 biotech catalyst CLI.",
    )
    parser.add_argument("--days", type=int, default=14, help="Lookback window in days (1-365).")
    parser.add_argument("--condition", default="", help="Medical condition or disease filter.")
    parser.add_argument("--intervention", default="", help="Drug or therapy intervention filter.")
    parser.add_argument("--sponsor", default="", help="Lead sponsor or collaborator filter.")
    parser.add_argument("--query", default="", help="Free-text keyword query.")
    parser.add_argument("--phase", default="PHASE2,PHASE3", help="Comma-separated phases or 'all'.")
    parser.add_argument("--status", default="", help="Comma-separated trial statuses.")
    parser.add_argument("--include-academic", action="store_true", help="Include non-industry sponsors.")
    parser.add_argument("--only-catalysts", action="store_true", help="Keep only catalyst-flagged trials.")
    parser.add_argument("--limit", type=int, default=20, help="Maximum records to return (1-200).")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Output structured JSON.")
    parser.add_argument("--out", default="", help="Write output to file instead of stdout.")
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_arg_parser().parse_args(argv if argv is not None else sys.argv[1:])
    phases = parse_phase_list(args.phase)
    statuses = parse_status_list(args.status)

    try:
        records, total_matching = fetch_trials(
            days=args.days,
            condition=args.condition,
            intervention=args.intervention,
            sponsor=args.sponsor,
            query=args.query,
            phases=phases,
            statuses=statuses,
            industry_only=not args.include_academic,
            only_catalysts=args.only_catalysts,
            limit=args.limit,
        )
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    output = (
        json.dumps(records, indent=2, ensure_ascii=False) + "\n"
        if args.as_json
        else render_markdown(records, total_matching, args.days)
    )

    if args.out:
        pathlib.Path(args.out).write_text(output, encoding="utf-8")
    else:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
