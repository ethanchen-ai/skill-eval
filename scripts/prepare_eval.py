#!/usr/bin/env python3
"""
Layer 2 & Layer 3 Evaluation Preparation Helper for skill-eval.

Subcommands:
  init-runs      Create isolated runs/rXX workdirs from a template + eval_manifest.json
  split-triggers Stratified 60/40 train/test split of a trigger evaluation JSON dataset

Zero external dependencies (Python 3.8+ standard library only).
"""

import argparse
import json
import random
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List


def cmd_init_runs(args: argparse.Namespace) -> int:
    template_dir = Path(args.template).resolve()
    out_dir = Path(args.out_dir).resolve()
    if not template_dir.is_dir():
        print(f"[ERROR] Template directory not found: {template_dir}", file=sys.stderr)
        return 1

    runs_dir = out_dir / "runs"
    if runs_dir.exists():
        shutil.rmtree(runs_dir)
    runs_dir.mkdir(parents=True, exist_ok=True)

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    tasks = [t.strip() for t in args.tasks.split(",") if t.strip()]
    conditions = [c.strip() for c in args.conditions.split(",") if c.strip()]
    ignore_patterns = [p.strip() for p in args.ignore.split(",") if p.strip()]

    entries: List[Dict[str, Any]] = []
    idx = 0
    for model in models:
        for task in tasks:
            for cond in conditions:
                for rep in range(1, args.reps + 1):
                    idx += 1
                    rid = f"r{idx:02d}"
                    dest = runs_dir / rid
                    shutil.copytree(
                        template_dir,
                        dest,
                        ignore=shutil.ignore_patterns(*ignore_patterns) if ignore_patterns else None,
                    )
                    entries.append({
                        "RunID": rid,
                        "Tier": model,
                        "Condition": cond,
                        "Task": task,
                        "Rep": rep,
                        "WorkDir": str(dest),
                        "ConvID": "",
                        "PassFail": "",
                        "FailureReason": "",
                    })

    manifest = {
        "template_dir": str(template_dir),
        "runs_dir": str(runs_dir),
        "verifier_cmd": args.verifier_cmd or "",
        "runs": entries,
    }
    manifest_path = out_dir / "eval_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Created {len(entries)} isolated run directories under {runs_dir}")
    print(f"Wrote manifest: {manifest_path}")
    return 0


def cmd_split_triggers(args: argparse.Namespace) -> int:
    src = Path(args.triggers_json).resolve()
    out_dir = Path(args.out_dir).resolve()
    if not src.is_file():
        print(f"[ERROR] Triggers JSON not found: {src}", file=sys.stderr)
        return 1

    items = json.loads(src.read_text(encoding="utf-8-sig"))
    if not isinstance(items, list) or not items:
        print("[ERROR] Triggers JSON must be a non-empty JSON array.", file=sys.stderr)
        return 1

    pos = [x for x in items if x.get("should_trigger") is True]
    neg = [x for x in items if x.get("should_trigger") is False]
    rng = random.Random(args.seed)
    rng.shuffle(pos)
    rng.shuffle(neg)

    def _split(group: List[Dict[str, Any]], ratio: float):
        if len(group) <= 1:
            return group, []
        cut = max(1, min(len(group) - 1, round(len(group) * ratio)))
        return group[:cut], group[cut:]

    pos_tr, pos_te = _split(pos, args.train_ratio)
    neg_tr, neg_te = _split(neg, args.train_ratio)

    train = pos_tr + neg_tr
    test = pos_te + neg_te
    rng.shuffle(train)
    rng.shuffle(test)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "train.json").write_text(json.dumps(train, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "test.json").write_text(json.dumps(test, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"Split {len(items)} trigger queries -> "
        f"train={len(train)} (pos={len(pos_tr)}, neg={len(neg_tr)}), "
        f"test={len(test)} (pos={len(pos_te)}, neg={len(neg_te)})"
    )
    print(f"Output directory: {out_dir}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare isolated eval runs or trigger splits.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init-runs", help="Create isolated run workdirs and eval_manifest.json")
    p_init.add_argument("--template", required=True, help="Source fixture template directory")
    p_init.add_argument("--out-dir", required=True, help="Destination eval workspace directory")
    p_init.add_argument("--models", default="flash_lite,pro", help="Comma-separated model tiers")
    p_init.add_argument("--tasks", default="T1,T2", help="Comma-separated task IDs")
    p_init.add_argument("--conditions", default="Off,On", help="Comma-separated conditions")
    p_init.add_argument("--reps", type=int, default=3, help="Repetitions per cell (default: 3)")
    p_init.add_argument("--ignore", default="baseline_raw,__pycache__,out", help="Comma-separated copytree ignore patterns")
    p_init.add_argument("--verifier-cmd", default="", help="Optional verifier command template using {task} and {work_dir}")
    p_init.set_defaults(func=cmd_init_runs)

    p_trig = sub.add_parser("split-triggers", help="Stratified 60/40 train/test split for trigger evals")
    p_trig.add_argument("triggers_json", help="Input JSON array of {id, prompt, should_trigger}")
    p_trig.add_argument("--out-dir", required=True, help="Output directory for train.json and test.json")
    p_trig.add_argument("--train-ratio", type=float, default=0.6, help="Train split ratio (default: 0.6)")
    p_trig.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    p_trig.set_defaults(func=cmd_split_triggers)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
