"""Shared CSV provenance and evidence-shape checks for scoring and badge outputs."""

import csv
import io
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple


def _read_csv_rows(csv_path: Path) -> List[Dict[str, str]]:
    raw = csv_path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp950", "latin-1"):
        try:
            decoded = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        decoded = raw.decode("utf-8", errors="replace")
    return list(csv.DictReader(io.StringIO(decoded)))


def read_eval_mode(csv_path: Path) -> str:
    """Return the single recorded mode; empty means a pre-mode legacy CSV."""
    values = [str(row.get("EvalMode", "")).strip().lower() for row in _read_csv_rows(csv_path)]
    modes = set(values)
    if modes - {""} and "" in modes:
        raise ValueError("CSV mixes rows with and without EvalMode metadata.")
    modes.discard("")
    if len(modes) > 1:
        raise ValueError(f"CSV contains mixed evaluation modes: {', '.join(sorted(modes))}")
    mode = next(iter(modes), "")
    if mode and mode not in {"quick", "full"}:
        raise ValueError(f"Unknown evaluation mode in CSV: {mode}")
    return mode


def full_evidence_issue(csv_path: Path) -> str:
    """Require a full evidence matrix, including for legacy CSVs without mode metadata."""
    if read_eval_mode(csv_path) == "quick":
        return ""
    rows = _read_csv_rows(csv_path)

    tiers = {str(row.get("Tier", "")).strip() for row in rows} - {""}
    tasks = {str(row.get("Task", "")).strip() for row in rows} - {""}
    if len(tiers) < 2 or len(tasks) < 2:
        return "Full results require at least 2 model tiers and 2 tasks."

    reps: Dict[Tuple[str, str, str], Set[str]] = defaultdict(set)
    for row in rows:
        tier = str(row.get("Tier", "")).strip()
        task = str(row.get("Task", "")).strip()
        cond = str(row.get("Condition", "")).strip().lower()
        rep = str(row.get("Rep", "")).strip()
        if tier and task and cond in {"off", "on"} and rep:
            reps[(tier, task, cond)].add(rep)

    for tier in sorted(tiers):
        for task in sorted(tasks):
            for cond in ("off", "on"):
                if len(reps[(tier, task, cond)]) < 3:
                    return (
                        "Full results require at least 3 distinct repetitions for every "
                        f"tier/task/condition cell; {tier}/{task}/{cond} has "
                        f"{len(reps[(tier, task, cond)])}."
                    )
    return ""
