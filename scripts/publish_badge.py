"""Zero-dependency Shields.io badge & Worker publisher for ethanchen-ai/skill-eval."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import statistics
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

BADGE_LABEL = "Token Savings"
BADGE_LABEL_COLOR = "0f172a"

BADGE_LOGO_OK = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#38bdf8">'
    '<path d="M13 2L3 14h7l-1 8 10-12h-7l1-8z"/></svg>'
)
BADGE_LOGO_WARN = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#fb923c">'
    '<path d="M12 2L1 21h22L12 2zm1 14h-2v-2h2v2zm0-4h-2V8h2v4z"/></svg>'
)

ALLOWED_STYLES = ("flat", "flat-square", "for-the-badge", "plastic")


def resolve_skill_md(path_str: Union[str, Path]) -> Path:
    """Resolve a SKILL.md path from either a file path or a skill directory."""
    path = Path(path_str).expanduser().resolve()
    if path.is_dir():
        return path / "SKILL.md"
    return path


def compute_file_sha256(path_str: Union[str, Path]) -> str:
    """Compute lowercase SHA-256 hex digest for a file."""
    target = resolve_skill_md(path_str)
    digest = hashlib.sha256()
    with target.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_skill_name(skill_md_path: Optional[Path]) -> str:
    """Read skill name from SKILL.md YAML frontmatter, falling back to directory name."""
    if not skill_md_path or not skill_md_path.is_file():
        return "unnamed-skill"
    text = skill_md_path.read_text(encoding="utf-8", errors="replace")
    fm_match = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.DOTALL)
    if fm_match:
        name_match = re.search(r"^name:\s*['\"]?([^'\"\r\n]+)['\"]?", fm_match.group(1), re.MULTILINE)
        if name_match and name_match.group(1).strip():
            return name_match.group(1).strip()
    parent_name = skill_md_path.parent.name.strip()
    return parent_name or "unnamed-skill"


def format_badge_savings(savings_pct: float) -> str:
    """Format savings percentage consistently for Shields.io messages."""
    if abs(savings_pct) < 0.05:
        return "0.0%"
    if savings_pct > 0:
        return f"-{savings_pct:.1f}%"
    return f"+{abs(savings_pct):.1f}%"


def _read_csv_text(csv_path: Path) -> str:
    raw = csv_path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp950", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def build_eval_payload(
    csv_path: Path,
    repo: str,
    skill_name: str,
    skill_sha256: str = "",
    model_override: str = "",
    tier_filter: str = "",
) -> Dict[str, Any]:
    """Aggregate paired Off vs. On benchmark rows from results.csv into a publishable payload."""
    rows = list(csv.DictReader(io.StringIO(_read_csv_text(csv_path))))
    if not rows:
        raise ValueError(f"CSV has no data rows: {csv_path}")

    tier_target = tier_filter.strip().lower()
    groups: Dict[Tuple[str, str, str], List[Dict[str, str]]] = defaultdict(list)

    for row in rows:
        tier = (row.get("Tier") or row.get("Model") or "default").strip()
        actual_model = (row.get("ActualModel") or "").strip()
        if tier_target and tier.lower() != tier_target and actual_model.lower() != tier_target:
            continue
        task = (row.get("Task") or "").strip()
        cond = (row.get("Condition") or "").strip().capitalize()
        if cond not in ("Off", "On") or not task:
            continue
        groups[(tier, task, cond)].append(row)

    paired_keys = sorted({
        (tier, task)
        for (tier, task, cond) in groups
        if (tier, task, "Off") in groups and (tier, task, "On") in groups
    })
    if not paired_keys:
        raise ValueError("No paired Off/On benchmark cells found in CSV (check --badge-tier or Condition values).")

    distinct_tiers = {t for (t, _) in paired_keys}
    multi_tier = len(distinct_tiers) > 1

    all_off_totals: List[float] = []
    all_on_totals: List[float] = []
    off_passes_total = 0
    off_runs_total = 0
    on_passes_total = 0
    on_runs_total = 0
    passed_tasks = 0
    min_on_k: Optional[int] = None
    model_names: List[str] = []
    details_tasks: List[Dict[str, Any]] = []

    for tier, task in paired_keys:
        off_rows = groups[(tier, task, "Off")]
        on_rows = groups[(tier, task, "On")]

        off_toks = [float(r["TotalUncachedPlusOutput"]) for r in off_rows]
        on_toks = [float(r["TotalUncachedPlusOutput"]) for r in on_rows]
        off_pass = sum(1 for r in off_rows if (r.get("PassFail") or "").strip().lower() == "pass")
        on_pass = sum(1 for r in on_rows if (r.get("PassFail") or "").strip().lower() == "pass")

        all_off_totals.extend(off_toks)
        all_on_totals.extend(on_toks)
        off_passes_total += off_pass
        off_runs_total += len(off_rows)
        on_passes_total += on_pass
        on_runs_total += len(on_rows)

        if on_pass == len(on_rows):
            passed_tasks += 1
        if min_on_k is None or len(on_rows) < min_on_k:
            min_on_k = len(on_rows)

        for r in off_rows + on_rows:
            m = (r.get("ActualModel") or r.get("Tier") or r.get("Model") or "").strip()
            if m and m not in model_names:
                model_names.append(m)

        off_med = int(round(statistics.median(off_toks)))
        on_med = int(round(statistics.median(on_toks)))
        cell_savings = round((off_med - on_med) / off_med * 100.0, 1) if off_med > 0 else 0.0
        task_label = f"{tier}/{task}" if multi_tier else task

        # Keep details_json strictly privacy-safe (no ConvID, local paths, or raw logs)
        details_tasks.append({
            "task": task_label,
            "baseline_tokens": off_med,
            "skill_tokens": on_med,
            "savings_pct": cell_savings,
            "baseline_passed": off_pass == len(off_rows),
            "skill_passed": on_pass == len(on_rows),
            "notes": f"Off {off_pass}/{len(off_rows)} -> On {on_pass}/{len(on_rows)} (median of {len(on_rows)} runs)",
        })

    baseline_tokens = int(round(statistics.median(all_off_totals)))
    skill_tokens = int(round(statistics.median(all_on_totals)))
    savings_pct = (
        round((baseline_tokens - skill_tokens) / baseline_tokens * 100.0, 1)
        if baseline_tokens > 0
        else 0.0
    )
    baseline_pass_rate = round(off_passes_total / off_runs_total, 4) if off_runs_total else 0.0
    skill_pass_rate = round(on_passes_total / on_runs_total, 4) if on_runs_total else 0.0

    model_str = model_override.strip() or ", ".join(sorted(model_names)) or "unknown"
    if len(model_str) > 120:
        model_str = model_str[:117] + "..."

    payload: Dict[str, Any] = {
        "repo": repo.strip(),
        "skill_name": skill_name.strip(),
        "skill_sha256": skill_sha256.strip().lower(),
        "model": model_str,
        "baseline_tokens": baseline_tokens,
        "skill_tokens": skill_tokens,
        "savings_pct": savings_pct,
        "baseline_pass_rate": baseline_pass_rate,
        "skill_pass_rate": skill_pass_rate,
        "passed_tasks": passed_tasks,
        "total_tasks": len(paired_keys),
        "runs_count": max(1, min_on_k or 1),
        "details_json": details_tasks,
    }
    return payload


def build_static_badge_json(payload: Dict[str, Any], style: str = "") -> Dict[str, Any]:
    """Build a styled Shields.io Endpoint JSON object with the Quality Gate applied."""
    savings_pct = float(payload["savings_pct"])
    savings_label = format_badge_savings(savings_pct)
    passed_tasks = int(payload["passed_tasks"])
    total_tasks = int(payload["total_tasks"])
    pass_fraction = f"{passed_tasks}/{total_tasks}"
    is_degraded = float(payload["skill_pass_rate"]) < float(payload["baseline_pass_rate"])

    if is_degraded:
        color = "ea580c"
        message = f"\u26a0 {savings_label} \u00b7 Degraded {pass_fraction}"
        logo_svg = BADGE_LOGO_WARN
    else:
        message = f"{savings_label} \u00b7 Pass {pass_fraction}"
        logo_svg = BADGE_LOGO_OK
        if savings_pct >= 50.0:
            color = "059669"
        elif savings_pct >= 25.0:
            color = "16a34a"
        elif savings_pct > 0.0:
            color = "d97706"
        else:
            color = "dc2626"

    badge: Dict[str, Any] = {
        "schemaVersion": 1,
        "label": BADGE_LABEL,
        "message": message,
        "color": color,
        "labelColor": BADGE_LABEL_COLOR,
        "logoSvg": logo_svg,
        "cacheSeconds": 300,
    }
    clean_style = style.strip().lower()
    if clean_style in ALLOWED_STYLES:
        badge["style"] = clean_style
    return badge


def format_static_badge_markdown(
    repo: str,
    badge_rel_path: str,
    branch: str = "main",
    report_rel_path: str = "",
) -> Tuple[str, str]:
    """Generate Standard (flat) and Hero (for-the-badge) Shields.io Markdown for GitHub Raw JSON."""
    clean_badge = badge_rel_path.lstrip("./\\").replace("\\", "/")
    raw_url = f"https://raw.githubusercontent.com/{repo}/{branch}/{clean_badge}"
    shields_url = f"https://img.shields.io/endpoint?url={urllib.parse.quote(raw_url, safe='')}"
    if report_rel_path:
        clean_report = report_rel_path.lstrip("./\\").replace("\\", "/")
        target_url = f"https://github.com/{repo}/blob/{branch}/{clean_report}"
        return (
            f"[![Token Savings]({shields_url})]({target_url})",
            f"[![Token Savings]({shields_url}&style=for-the-badge)]({target_url})",
        )
    return (
        f"![Token Savings]({shields_url})",
        f"![Token Savings]({shields_url}&style=for-the-badge)",
    )


def publish_eval_report(
    worker_url: str,
    secret: str,
    payload: Dict[str, Any],
    timeout: int = 15,
) -> Dict[str, Any]:
    """POST an immutable evaluation payload to a self-hosted skill-eval-badge Worker."""
    endpoint = f"{worker_url.rstrip('/')}/api/publish"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "skill-eval-publisher/1.0",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Publish failed (HTTP {exc.code}): {err_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Publish network error: {exc.reason}") from exc


def format_publish_output(result: Dict[str, Any]) -> str:
    """Format Worker response URLs and copy-ready README badge Markdown."""
    lines = [
        f"Report ID          : {result.get('report_id', '')}",
        f"Report URL         : {result.get('report_url', '')}",
        f"Badge Endpoint     : {result.get('badge_endpoint_url', '')}",
        f"Latest Badge       : {result.get('latest_badge_endpoint_url', '')}",
        "",
        "README.md Badge Markdown (Standard):",
        str(result.get("markdown", "")),
        "",
        "README.md Badge Markdown (Hero):",
        str(result.get("markdown_hero", "")),
    ]
    return "\n".join(lines)
