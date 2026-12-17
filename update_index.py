from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import time

APIFY_ACTOR_URL = "https://apify.com/zhengheee/clinicaltrials-biotech-diff"
PASTLIGHT_URL = "https://pastlight.dev/"
FETCHER_PATH = pathlib.Path(__file__).resolve().parent / "fetch_trials.py"

PRIORITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}


def escape_cell(value: object, max_len: int = 80) -> str:
    text = str(value or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()
    text = " ".join(text.split())
    if len(text) > max_len:
        return text[: max_len - 1].rstrip() + "…"
    return text or "-"


def fetch_records(days: int, limit: int, retries: int = 3, retry_delay: float = 3.0) -> list[dict]:
    cmd = [
        sys.executable,
        "-B",
        str(FETCHER_PATH),
        "--days",
        str(days),
        "--phase",
        "PHASE2,PHASE3",
        "--only-catalysts",
        "--limit",
        str(limit),
        "--json",
    ]
    last_err = ""
    for attempt in range(retries):
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode == 0 and proc.stdout.strip():
            data = json.loads(proc.stdout)
            records = data if isinstance(data, list) else data.get("records") if isinstance(data, dict) else None
            if isinstance(records, list) and len(records) > 0:
                return [row for row in records if isinstance(row, dict)]
            last_err = "empty studies payload from fetch_trials.py"
        else:
            last_err = (proc.stderr or proc.stdout).strip()[:300]
        if attempt + 1 < retries:
            time.sleep(retry_delay)
    raise RuntimeError(f"failed to fetch ClinicalTrials.gov v2 studies: {last_err}")


def select_top_records(records: list[dict], top_n: int) -> list[dict]:
    deduped: list[dict] = []
    seen: set[str] = set()
    for row in records:
        nct = str(row.get("nct_id") or "").strip()
        if not nct or nct in seen:
            continue
        seen.add(nct)
        deduped.append(row)

    deduped.sort(key=lambda r: str(r.get("nct_id") or ""))
    deduped.sort(key=lambda r: -(r.get("enrollment_count") if isinstance(r.get("enrollment_count"), int) else 0))
    deduped.sort(key=lambda r: str(r.get("last_update_post_date") or ""), reverse=True)
    deduped.sort(key=lambda r: PRIORITY_ORDER.get(str(r.get("signal_priority") or "LOW").upper(), 2))
    return deduped[:top_n]


def render_markdown(records: list[dict]) -> str:
    latest_update = max((str(r.get("last_update_post_date") or "") for r in records), default="n/a")
    high_count = sum(1 for r in records if str(r.get("signal_priority") or "").upper() == "HIGH")
    phase3_count = sum(
        1 for r in records if isinstance(r.get("phases"), list) and "PHASE3" in r["phases"]
    )
    halted_count = sum(
        1 for r in records if str(r.get("overall_status") or "").upper() in {"TERMINATED", "SUSPENDED", "WITHDRAWN"}
    )

    lines = [
        "# Live ClinicalTrials.gov v2 Phase 2/3 Biotech Catalyst Index",
        "",
        "Auto-updated daily snapshot of commercial industry-sponsored **Phase 2 and Phase 3** clinical trial updates, completions, upcoming primary-completion readouts, results postings, and trial halts directly from the official U.S. **ClinicalTrials.gov API v2**.",
        "",
        f"- **Featured Trials:** `{len(records)}` (`HIGH Priority`: `{high_count}`, `Phase 3`: `{phase3_count}`, `Halted`: `{halted_count}`)",
        f"- **Latest ClinicalTrials.gov Post Date:** `{latest_update}`",
        f"- **Hosted Apify Actor (128 MB, Zero Proxy Cost, MCP & n8n Ready):** [apify.com/zhengheee/clinicaltrials-biotech-diff]({APIFY_ACTOR_URL})",
        f"- **Private Custom Biotech + SEC/FDA Catalyst Watchlists ($199/mo):** [pastlight.dev]({PASTLIGHT_URL})",
        "",
        "## Latest 15 Industry Phase 2/3 Biotech Catalysts",
        "",
        "| Priority | Study | Sponsor | Phase / Status | Condition / Signals | Primary Readout | Updated | SHA-256 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]

    for r in records:
        prio = escape_cell(r.get("signal_priority") or "LOW", 10)
        nct = escape_cell(r.get("nct_id") or "-", 16)
        url = str(r.get("study_url") or "").strip()
        study_cell = f"[{nct}]({url})" if url else nct
        sponsor = escape_cell(r.get("lead_sponsor"), 36)
        phases = r.get("phases") if isinstance(r.get("phases"), list) else []
        phase_str = "/".join(str(p).replace("PHASE", "P") for p in phases) or "NA"
        status = escape_cell(r.get("overall_status") or "-", 18)
        phase_status = f"`{phase_str}` / {status}"
        conds = r.get("conditions") if isinstance(r.get("conditions"), list) else []
        sigs = r.get("catalyst_signals") if isinstance(r.get("catalyst_signals"), list) else []
        cond_part = str(conds[0]) if conds else "-"
        sig_part = ", ".join(str(s) for s in sigs[:2])
        why_stopped = str(r.get("why_stopped") or "").strip()
        detail = f"{cond_part} — Stopped: {why_stopped}" if why_stopped else f"{cond_part} ({sig_part})" if sig_part else cond_part
        detail_cell = escape_cell(detail, 64)
        readout = escape_cell(r.get("primary_completion_date") or "-", 14)
        updated = escape_cell(r.get("last_update_post_date") or "-", 14)
        sha = str(r.get("snapshot_sha256") or "")[:12] or "-"
        lines.append(
            f"| **{prio}** | {study_cell} | {sponsor} | {phase_status} | {detail_cell} | `{readout}` | `{updated}` | `{sha}` |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            f"Run automated therapeutic-area, sponsor, drug, and trial-halt diff monitoring via the hosted Apify Actor at [{APIFY_ACTOR_URL}]({APIFY_ACTOR_URL}), or request custom cross-linked biotech + SEC/FDA catalyst briefings at [{PASTLIGHT_URL}]({PASTLIGHT_URL}).",
            "",
        ]
    )
    return "\n".join(lines)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="update_index.py")
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--fetch-limit", type=int, default=30)
    parser.add_argument("--top", type=int, default=15)
    parser.add_argument("--output", default="LIVE-BIOTECH-CATALYSTS.md")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    try:
        records = fetch_records(args.days, args.fetch_limit)
    except (RuntimeError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    selected = select_top_records(records, args.top)
    if not selected:
        print("error: zero biotech catalyst studies selected", file=sys.stderr)
        return 1

    rendered = render_markdown(selected)
    output_path = pathlib.Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    previous = output_path.read_text(encoding="utf-8") if output_path.exists() else ""
    if rendered != previous:
        output_path.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"updated {output_path} ({len(selected)} studies)")
    else:
        print(f"unchanged {output_path} ({len(selected)} studies)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
