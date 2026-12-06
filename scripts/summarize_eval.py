#!/usr/bin/env python3
"""
Layer 2, 3 & 4 Trigger Scorer, Transcript Collector, 10-Point Evaluator & Ratchet Gate.

Subcommands:
  score-triggers  Compute Precision/Recall/F1 from triggers.json and prediction JSON(s)
  collect         Parse Antigravity subagent transcript.jsonl files from eval_manifest.json -> results.csv
  report          Compute 0-10 overall score/grade, Pass Rate, pass@k, pass^k, Medians, and Ratchet gate

Zero external dependencies (Python 3.8+ standard library only).
"""

import argparse
import csv
import io
import json
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_BRAIN_DIR = Path.home() / ".gemini" / "antigravity" / "brain"


def _read_text_safe(path: Path) -> str:
    """Read UTF-8, UTF-8 BOM, or Windows PowerShell UTF-16 BOM text files safely."""
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig", errors="replace")


def _prf(tp: int, fp: int, fn: int) -> Tuple[float, float, float]:
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    return prec, rec, f1


def cmd_score_triggers(args: argparse.Namespace) -> int:
    truth_path = Path(args.truth).resolve()
    pred_path = Path(args.predictions).resolve()
    if not truth_path.is_file() or not pred_path.is_file():
        print("[ERROR] Truth or predictions file not found.", file=sys.stderr)
        return 1

    truth_items = json.loads(_read_text_safe(truth_path))
    truth_map = {str(item["id"]): bool(item["should_trigger"]) for item in truth_items}

    raw_preds = json.loads(_read_text_safe(pred_path))
    # Accept either a single dict {id: skill} or a list of trial dicts [{id: skill}, ...]
    trials: List[Dict[str, str]] = raw_preds if isinstance(raw_preds, list) else [raw_preds]
    target = args.skill_name.strip().lower()

    tp = fp = tn = fn = 0
    false_positives: List[str] = []
    false_negatives: List[str] = []
    for trial_idx, pred in enumerate(trials, 1):
        for qid, should in truth_map.items():
            chosen = str(pred.get(qid, "none")).strip().lower()
            activated = (chosen == target) or (chosen in {"true", "yes", "1"} and not target)
            if should and activated:
                tp += 1
            elif (not should) and activated:
                fp += 1
                false_positives.append(f"t{trial_idx}:{qid}")
            elif (not should) and (not activated):
                tn += 1
            else:
                fn += 1
                false_negatives.append(f"t{trial_idx}:{qid}")

    prec, rec, f1 = _prf(tp, fp, fn)
    result = {
        "skill_name": args.skill_name,
        "split": args.split,
        "queries": len(truth_map),
        "trials": len(trials),
        "total_decisions": tp + fp + tn + fn,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "false_positives": false_positives,
        "false_negatives": false_negatives,
    }

    if args.out:
        out_path = Path(args.out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"=== Trigger Routing Score ({args.skill_name} | {args.split}) ===")
        print(f"Decisions : {result['total_decisions']} ({len(truth_map)} queries x {len(trials)} trials)")
        print(f"TP={tp}, FP={fp}, TN={tn}, FN={fn}")
        print(f"Precision : {prec*100:.1f}%")
        print(f"Recall    : {rec*100:.1f}%")
        print(f"F1        : {f1*100:.1f}%")
        if false_positives:
            print(f"FP list   : {', '.join(false_positives)}")
        if false_negatives:
            print(f"FN list   : {', '.join(false_negatives)}")
    return 0


def parse_transcript(conv_id: str, brain_dir: Path) -> Dict[str, Any]:
    tpath = brain_dir / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    if not conv_id or not tpath.is_file():
        return {
            "ActualModel": "",
            "UncachedInputTokens": 0,
            "CacheReadTokens": 0,
            "OutputTokens": 0,
            "TotalUncachedPlusOutput": 0,
            "WallTimeSec": 0.0,
            "Turns": 0,
            "ToolCalls": 0,
        }

    inp = cache = out = tools = turns = 0
    ts: List[datetime] = []
    actual_model = ""
    for line in tpath.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        if obj.get("created_at"):
            ts.append(datetime.fromisoformat(obj["created_at"].replace("Z", "+00:00")))
        if obj.get("type") == "PLANNER_RESPONSE":
            turns += 1
            actual_model = obj.get("model") or actual_model
            inp += int(obj.get("input_tokens") or 0)
            cache += int(obj.get("cache_read_tokens") or 0)
            out += int(obj.get("output_tokens") or 0)
            tools += len(obj.get("tool_calls") or [])

    dur = round((max(ts) - min(ts)).total_seconds(), 1) if len(ts) >= 2 else 0.0
    return {
        "ActualModel": actual_model,
        "UncachedInputTokens": inp,
        "CacheReadTokens": cache,
        "OutputTokens": out,
        "TotalUncachedPlusOutput": inp + out,
        "WallTimeSec": dur,
        "Turns": turns,
        "ToolCalls": tools,
    }


def cmd_collect(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest).resolve()
    if not manifest_path.is_file():
        print(f"[ERROR] Manifest not found: {manifest_path}", file=sys.stderr)
        return 1

    manifest = json.loads(_read_text_safe(manifest_path))
    brain_dir = Path(args.brain_dir).resolve() if args.brain_dir else DEFAULT_BRAIN_DIR
    verifier_tpl = args.verifier_cmd or manifest.get("verifier_cmd") or ""

    rows: List[Dict[str, Any]] = []
    for item in manifest.get("runs", []):
        passed = item.get("PassFail", "")
        fail_reason = item.get("FailureReason", "")

        if verifier_tpl and not passed:
            cmd_str = verifier_tpl.format(
                task=item["Task"].lower(),
                TASK=item["Task"],
                work_dir=item["WorkDir"],
                run_id=item["RunID"],
            )
            proc = subprocess.run(cmd_str, shell=True, capture_output=True, text=True)
            passed = "Pass" if proc.returncode == 0 else "Fail"
            if proc.returncode != 0:
                fail_lines = [l.strip() for l in (proc.stdout + "\n" + proc.stderr).splitlines() if "FAIL" in l.upper()]
                fail_reason = "; ".join(fail_lines[:3]) or f"exit={proc.returncode}"

        metrics = parse_transcript(item.get("ConvID", ""), brain_dir)
        rows.append({
            "RunID": item["RunID"],
            "Tier": item["Tier"],
            "ActualModel": metrics["ActualModel"],
            "Condition": item["Condition"],
            "Task": item["Task"],
            "Rep": item["Rep"],
            "PassFail": passed or "Unknown",
            "FailureReason": fail_reason,
            "UncachedInputTokens": metrics["UncachedInputTokens"],
            "CacheReadTokens": metrics["CacheReadTokens"],
            "OutputTokens": metrics["OutputTokens"],
            "TotalUncachedPlusOutput": metrics["TotalUncachedPlusOutput"],
            "WallTimeSec": metrics["WallTimeSec"],
            "Turns": metrics["Turns"],
            "ToolCalls": metrics["ToolCalls"],
            "ConvID": item.get("ConvID", ""),
        })

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        with out_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    print(f"Collected {len(rows)} runs -> {out_path}")
    return 0


def _med_range(vals: List[float], fmt: str = "{:.0f}") -> str:
    if not vals:
        return "-"
    med = statistics.median(vals)
    return f"{fmt.format(med)} ({fmt.format(min(vals))}-{fmt.format(max(vals))})"


def _summarize_csv(csv_path: Path) -> Dict[Tuple[str, str, str], Dict[str, Any]]:
    groups: Dict[Tuple[str, str, str], List[Dict[str, str]]] = defaultdict(list)
    for row in csv.DictReader(io.StringIO(_read_text_safe(csv_path))):
        key = (row.get("Tier") or row.get("Model", ""), row["Task"], row["Condition"])
        groups[key].append(row)

    summary: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for key, sub in groups.items():
        k = len(sub)
        passes = sum(1 for r in sub if r["PassFail"].strip().lower() == "pass")
        p_hat = passes / k if k else 0.0
        tot = [float(r["TotalUncachedPlusOutput"]) for r in sub]
        out = [float(r["OutputTokens"]) for r in sub]
        dur = [float(r["WallTimeSec"]) for r in sub]
        tools = [float(r["ToolCalls"]) for r in sub]

        summary[key] = {
            "k": k,
            "passes": passes,
            "pass_rate": p_hat,
            "pass_at_k": 1.0 if passes >= 1 else 0.0,
            "pass_pow_k": round(p_hat ** k, 3),
            "tot_med": statistics.median(tot),
            "tot_str": _med_range(tot, "{:,.0f}"),
            "out_med": statistics.median(out),
            "out_str": _med_range(out, "{:,.0f}"),
            "dur_med": statistics.median(dur),
            "dur_str": _med_range(dur, "{:.1f}s"),
            "tools_med": statistics.median(tools),
            "tools_str": _med_range(tools, "{:.0f}"),
        }
    return summary


def _pct_delta(new_val: float, old_val: float) -> str:
    if old_val == 0:
        return "N/A"
    pct = (new_val - old_val) / old_val * 100.0
    sign = "+" if pct > 0 else ""
    return f"{sign}{pct:.1f}%"


def _grade_from_10(score: float, security_red_flag: bool = False) -> str:
    if score >= 9.0:
        g = "A"
    elif score >= 8.0:
        g = "B"
    elif score >= 7.0:
        g = "C"
    elif score >= 6.0:
        g = "D"
    else:
        g = "F"
    if security_red_flag and g in {"A", "B", "C"}:
        return "D (capped: security finding)"
    return g


def compute_overall_score(
    summary: Optional[Dict[Tuple[str, str, str], Dict[str, Any]]],
    lint_data: Optional[Dict[str, Any]],
    trigger_data: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute deterministic 0.0-10.0 score from L1 (2.0), L2 (2.0), L3a (3.5), L3b (2.5)."""
    earned = 0.0
    max_pts = 0.0
    breakdown: List[Tuple[str, str, str]] = []
    security_red_flag = False

    # Layer 1: Static & Security (2.0 pts)
    if lint_data is not None:
        fails = lint_data.get("fails", [])
        warns = lint_data.get("warns", [])
        if any("secret" in str(f).lower() for f in fails):
            security_red_flag = True
        l1 = max(0.0, 2.0 - 0.7 * len(fails) - 0.2 * len(warns))
        earned += l1
        max_pts += 2.0
        breakdown.append(("Layer 1: Static & Security", f"{l1:.2f} / 2.00", f"{len(fails)} fails, {len(warns)} warns"))
    else:
        breakdown.append(("Layer 1: Static & Security", "N/A", "not provided"))

    # Layer 2: Trigger Routing (2.0 pts)
    if trigger_data is not None:
        f1 = float(trigger_data.get("f1", 0.0))
        l2 = max(0.0, min(2.0, f1 * 2.0))
        earned += l2
        max_pts += 2.0
        breakdown.append((
            "Layer 2: Trigger Routing",
            f"{l2:.2f} / 2.00",
            f"F1={f1*100:.1f}% (P={trigger_data.get('precision', 0)*100:.1f}%, R={trigger_data.get('recall', 0)*100:.1f}%)",
        ))
    else:
        breakdown.append(("Layer 2: Trigger Routing", "N/A", "not provided"))

    # Layer 3a & 3b: Behavioral Reliability (3.5) + A/B Impact (2.5)
    if summary:
        on_cells = [v for (_, _, cond), v in summary.items() if cond == "On"]
        if on_cells:
            avg_pass = statistics.mean(c["pass_rate"] for c in on_cells)
            avg_pow = statistics.mean(c["pass_pow_k"] for c in on_cells)
            l3a = avg_pass * 2.0 + avg_pow * 1.5
            earned += l3a
            max_pts += 3.5
            breakdown.append((
                "Layer 3a: Cross-Model Reliability (On)",
                f"{l3a:.2f} / 3.50",
                f"avg Pass={avg_pass*100:.1f}%, avg pass^k={avg_pow*100:.1f}%",
            ))

        pairs = sorted({(t, tk) for (t, tk, _) in summary})
        ab_ratios: List[float] = []
        for tier, task in pairs:
            off = summary.get((tier, task, "Off"))
            on = summary.get((tier, task, "On"))
            if not (off and on):
                continue
            if on["pass_rate"] < off["pass_rate"]:
                ab_ratios.append(0.0)
                continue
            rel_lift = max(0.0, on["pass_rate"] - off["pass_rate"])
            rel_ratio = min(1.0, 0.5 + rel_lift) if rel_lift > 0 else 0.0

            def _gain(old_v: float, new_v: float) -> float:
                if old_v <= 0:
                    return 0.0
                return max(-0.5, min(1.0, (old_v - new_v) / old_v))

            eff_avg = statistics.mean([
                _gain(off["dur_med"], on["dur_med"]),
                _gain(off["tot_med"], on["tot_med"]),
                _gain(off["out_med"], on["out_med"]),
            ])
            if eff_avg <= 0:
                eff_ratio = max(0.0, 0.4 + eff_avg)
            elif eff_avg >= 0.40:
                eff_ratio = 1.0
            else:
                eff_ratio = 0.4 + (eff_avg / 0.40) * 0.6

            ab_ratios.append(max(rel_ratio, eff_ratio) if rel_lift > 0 else eff_ratio)

        if ab_ratios:
            l3b = statistics.mean(ab_ratios) * 2.5
            earned += l3b
            max_pts += 2.5
            breakdown.append((
                "Layer 3b: On-vs-Off Impact Gain",
                f"{l3b:.2f} / 2.50",
                f"{len(ab_ratios)} A/B cell(s) evaluated",
            ))

    score_10 = round((earned / max_pts) * 10.0, 1) if max_pts > 0 else 0.0
    grade = _grade_from_10(score_10, security_red_flag=security_red_flag)

    if security_red_flag:
        verdict = "Blocked by security finding (hardcoded secret detected); fix immediately before publishing."
    elif score_10 >= 9.0:
        verdict = "Production-ready: high reliability and clear measurable gain over baseline."
    elif score_10 >= 8.0:
        verdict = "Solid skill with minor polish opportunities; review warnings or lower-gain cells."
    elif score_10 >= 7.0:
        verdict = "Usable but inconsistent; tighten scripts, guardrails, or description triggers."
    else:
        verdict = "Needs major revision before use; check failing trials, spec errors, or negative A/B impact."

    return {
        "score_10": score_10,
        "grade": grade,
        "earned": round(earned, 2),
        "max_pts": round(max_pts, 2),
        "normalized": max_pts < 10.0 and max_pts > 0,
        "verdict": verdict,
        "breakdown": breakdown,
    }


def cmd_report(args: argparse.Namespace) -> int:
    csv_path = Path(args.csv).resolve() if args.csv else None
    if csv_path and not csv_path.is_file():
        print(f"[ERROR] CSV not found: {csv_path}", file=sys.stderr)
        return 1

    lint_data = json.loads(_read_text_safe(Path(args.lint_json))) if args.lint_json else None
    trigger_data = json.loads(_read_text_safe(Path(args.trigger_json))) if args.trigger_json else None
    summary = _summarize_csv(csv_path) if csv_path else None

    score = compute_overall_score(summary, lint_data, trigger_data)
    norm_note = f" (normalized from {score['earned']:.2f}/{score['max_pts']:.2f} tested pts)" if score["normalized"] else ""

    lines: List[str] = [
        "# Skill Evaluation Summary Report",
        "",
        "## 0. Overall Skill Score",
        "",
        f"- **Score**: **{score['score_10']:.1f} / 10.0** (Grade: **{score['grade']}**){norm_note}",
        f"- **Summary**: {score['verdict']}",
        "",
        "| Dimension | Score | Evidence |",
        "| :--- | :---: | :--- |",
    ]
    for dim, pts, ev in score["breakdown"]:
        lines.append(f"| {dim} | {pts} | {ev} |")

    gate_failed = False
    if summary and csv_path:
        tiers_tasks = sorted({(k[0], k[1]) for k in summary})
        lines.extend([
            "",
            f"Source: `{csv_path.name}`",
            "",
            "## 1. Per-Condition Metrics (Median with Min-Max)",
            "",
            "| Tier | Task | Cond | Pass (c/k) | pass@k | pass^k | Total Tokens (Uncached+Out) | Output Tokens | Wall Time | Tool Calls |",
            "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ])
        for tier, task in tiers_tasks:
            for cond in ("Off", "On"):
                s = summary.get((tier, task, cond))
                if not s:
                    continue
                lines.append(
                    f"| {tier} | {task} | {cond} | {s['passes']}/{s['k']} ({s['pass_rate']*100:.0f}%) "
                    f"| {s['pass_at_k']*100:.0f}% | {s['pass_pow_k']*100:.0f}% "
                    f"| {s['tot_str']} | {s['out_str']} | {s['dur_str']} | {s['tools_str']} |"
                )

        lines.extend([
            "",
            "## 2. On vs. Off Impact Delta",
            "",
            "| Tier | Task | Pass Rate (Off -> On) | Total Tokens Delta | Output Tokens Delta | Wall Time Delta | Note |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
        ])
        for tier, task in tiers_tasks:
            off = summary.get((tier, task, "Off"))
            on = summary.get((tier, task, "On"))
            if not (off and on):
                continue
            note = ""
            if off["pass_rate"] < 1.0 and on["pass_rate"] == 1.0:
                note = "Reliability lift (Off had failures; compare pass-only cost)"
            lines.append(
                f"| {tier} | {task} | {off['pass_rate']*100:.0f}% -> {on['pass_rate']*100:.0f}% "
                f"| {_pct_delta(on['tot_med'], off['tot_med'])} "
                f"| {_pct_delta(on['out_med'], off['out_med'])} "
                f"| {_pct_delta(on['dur_med'], off['dur_med'])} | {note} |"
            )

        if args.baseline:
            base_path = Path(args.baseline).resolve()
            base = _summarize_csv(base_path)
            lines.extend(["", f"## 3. Ratchet Regression Gate vs `{base_path.name}`", ""])
            gate_msgs: List[str] = []
            for (tier, task, cond), cur in sorted(summary.items()):
                if cond != "On":
                    continue
                prev = base.get((tier, task, cond))
                if not prev:
                    continue
                tok_delta = _pct_delta(cur["tot_med"], prev["tot_med"])
                if cur["pass_rate"] < prev["pass_rate"]:
                    gate_failed = True
                    gate_msgs.append(
                        f"- [FAIL] `{tier}/{task}` Pass Rate regressed: {prev['pass_rate']*100:.0f}% -> {cur['pass_rate']*100:.0f}%"
                    )
                elif prev["tot_med"] > 0 and (cur["tot_med"] - prev["tot_med"]) / prev["tot_med"] > args.max_token_regression:
                    gate_failed = True
                    gate_msgs.append(
                        f"- [FAIL] `{tier}/{task}` Total Tokens regressed beyond {args.max_token_regression*100:.0f}%: "
                        f"{prev['tot_med']:.0f} -> {cur['tot_med']:.0f} ({tok_delta})"
                    )
                else:
                    gate_msgs.append(
                        f"- [PASS] `{tier}/{task}` Pass Rate {cur['pass_rate']*100:.0f}%, Tokens {tok_delta}"
                    )
            lines.extend(gate_msgs or ["- No overlapping `On` cells found in baseline."])
            lines.append(f"\n**RATCHET GATE: {'FAIL' if gate_failed else 'PASS'}**")

    md = "\n".join(lines) + "\n"
    if args.out:
        out_path = Path(args.out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
        print(f"Wrote report: {out_path}")
    else:
        print(md)

    return 1 if gate_failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Score triggers, collect transcripts, and generate 10-point skill eval reports.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_trig = sub.add_parser("score-triggers", help="Compute Precision/Recall/F1 from trigger routing predictions")
    p_trig.add_argument("--truth", required=True, help="Ground-truth JSON array of {id, prompt, should_trigger}")
    p_trig.add_argument("--predictions", required=True, help="JSON dict {id: chosen_skill} or list of trial dicts")
    p_trig.add_argument("--skill-name", required=True, help="Target skill name expected for positive queries")
    p_trig.add_argument("--split", default="test", help="Label for this split (default: test)")
    p_trig.add_argument("--out", default="", help="Optional path to save JSON score summary")
    p_trig.add_argument("--json", action="store_true", help="Print JSON output to stdout")
    p_trig.set_defaults(func=cmd_score_triggers)

    p_col = sub.add_parser("collect", help="Collect metrics from eval_manifest.json and Antigravity transcripts")
    p_col.add_argument("--manifest", required=True, help="Path to eval_manifest.json")
    p_col.add_argument("--out", required=True, help="Output results.csv path")
    p_col.add_argument("--brain-dir", default="", help="Override Antigravity brain directory")
    p_col.add_argument("--verifier-cmd", default="", help="Verifier command template using {task} and {work_dir}")
    p_col.set_defaults(func=cmd_collect)

    p_rep = sub.add_parser("report", help="Generate 10-point scored Markdown report and optional Ratchet gate")
    p_rep.add_argument("--csv", default="", help="Path to results.csv (Layer 3)")
    p_rep.add_argument("--lint-json", default="", help="Optional Layer 1 validate_skill.py --json output")
    p_rep.add_argument("--trigger-json", default="", help="Optional Layer 2 score-triggers --out JSON")
    p_rep.add_argument("--out", default="", help="Optional output Markdown report path")
    p_rep.add_argument("--baseline", default="", help="Optional baseline results.csv for Ratchet gate")
    p_rep.add_argument("--max-token-regression", type=float, default=0.20, help="Max allowed token increase ratio (default: 0.20)")
    p_rep.set_defaults(func=cmd_report)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
