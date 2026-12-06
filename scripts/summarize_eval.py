#!/usr/bin/env python3
"""
Layer 2, 3 & 4 Trigger Scorer, Multi-Harness Transcript Collector, Token-ROI Profiler,
Blind Pairwise Tally, 10-Point Evaluator & Ratchet Gate.

Subcommands:
  score-triggers  Compute Precision/Recall/F1 & Neighbor Confusion Matrix
  collect         Parse Antigravity / Claude Code / Codex / Gemini CLI logs -> results.csv
  tally           Unblind 3-judge pairwise votes with Tie-Goes-To-Shorter & fact checks
  report          Compute 0-10 score, Pass-Only Tokens, ETPS, 5h Quota Stretch & Ratchet gate

Zero external dependencies (Python 3.8+ standard library only).
"""

import argparse
import csv
import io
import json
import re
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


DEFAULT_BRAIN_DIR = Path.home() / ".gemini" / "antigravity" / "brain"
CHILD_CONVID_RE = re.compile(r'"conversationId"\s*:\s*"([0-9a-fA-F-]{36})"')
SCRIPT_EXTS = {".py", ".sh", ".ps1", ".js", ".ts"}

LIGHTWEIGHT_TIERS = ("flash_lite", "flash-lite", "flash", "haiku", "mini", "nano", "sonnet")
FRONTIER_TIERS = ("pro", "opus", "carbon", "hydrogen")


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
    trials: List[Dict[str, str]] = raw_preds if isinstance(raw_preds, list) else [raw_preds]
    target = args.skill_name.strip().lower()

    tp = fp = tn = fn = 0
    false_positives: List[str] = []
    false_negatives: List[str] = []
    stolen_positives: Dict[str, int] = defaultdict(int)
    confusion_matrix: Dict[str, Dict[str, int]] = {"should_trigger": defaultdict(int), "should_not_trigger": defaultdict(int)}

    for trial_idx, pred in enumerate(trials, 1):
        for qid, should in truth_map.items():
            chosen = str(pred.get(qid, "none")).strip().lower()
            activated = (chosen == target) or (chosen in {"true", "yes", "1"} and not target)
            truth_bucket = "should_trigger" if should else "should_not_trigger"
            confusion_matrix[truth_bucket][chosen] += 1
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
                stolen_positives[chosen] += 1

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
        "stolen_positives": dict(sorted(stolen_positives.items(), key=lambda kv: -kv[1])),
        "confusion_matrix": {k: dict(v) for k, v in confusion_matrix.items()},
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
        if result["stolen_positives"]:
            collisions = ", ".join(f"{k}({v})" for k, v in result["stolen_positives"].items())
            print(f"Collisions: {collisions}")
    return 0


def _parse_iso_ts(val: str) -> Optional[datetime]:
    if not val:
        return None
    try:
        return datetime.fromisoformat(val.replace("Z", "+00:00"))
    except ValueError:
        return None


def _parse_antigravity_recursive(
    conv_id: str,
    brain_dir: Path,
    visited: Set[str],
    direct_path: Optional[Path] = None,
) -> Dict[str, Any]:
    empty = {
        "models": [],
        "inp": 0,
        "cache": 0,
        "out": 0,
        "ts": [],
        "turns": 0,
        "tools": 0,
        "subagents": 0,
        "ad_hoc_scripts": [],
    }
    if not conv_id or conv_id in visited:
        return empty
    visited.add(conv_id)

    tpath = direct_path if (direct_path and direct_path.is_file()) else (
        brain_dir / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    )
    if not tpath.is_file():
        return empty

    models: List[str] = []
    inp = cache = out = tools = turns = subagents = 0
    ts: List[datetime] = []
    child_ids: List[str] = []
    ad_hoc_scripts: List[str] = []

    for line in _read_text_safe(tpath).splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        dt = _parse_iso_ts(str(obj.get("created_at") or ""))
        if dt:
            ts.append(dt)
        otype = obj.get("type")
        if otype == "PLANNER_RESPONSE":
            turns += 1
            m = str(obj.get("model") or "").strip()
            if m and m not in models:
                models.append(m)
            inp += int(obj.get("input_tokens") or 0)
            cache += int(obj.get("cache_read_tokens") or 0)
            out += int(obj.get("output_tokens") or 0)
            tcalls = obj.get("tool_calls") or []
            tools += len(tcalls)
            for tc in tcalls:
                tname = str(tc.get("name") or "")
                if tname == "write_file":
                    raw_args = str(tc.get("args") or "")
                    for ext in SCRIPT_EXTS:
                        if ext in raw_args.lower():
                            ad_hoc_scripts.append(tname + ":" + ext)
                            break
        elif otype == "GENERIC":
            content = str(obj.get("content") or "")
            if "conversationId" in content and "subagent" in content.lower():
                for cid in CHILD_CONVID_RE.findall(content):
                    if cid not in visited and cid not in child_ids:
                        child_ids.append(cid)

    for cid in child_ids:
        sub = _parse_antigravity_recursive(cid, brain_dir, visited)
        if sub["turns"] > 0 or sub["inp"] > 0:
            subagents += 1 + sub["subagents"]
            inp += sub["inp"]
            cache += sub["cache"]
            out += sub["out"]
            turns += sub["turns"]
            tools += sub["tools"]
            ts.extend(sub["ts"])
            ad_hoc_scripts.extend(sub["ad_hoc_scripts"])
            for m in sub["models"]:
                if m not in models:
                    models.append(m)

    return {
        "models": models,
        "inp": inp,
        "cache": cache,
        "out": out,
        "ts": ts,
        "turns": turns,
        "tools": tools,
        "subagents": subagents,
        "ad_hoc_scripts": ad_hoc_scripts,
    }


def _parse_claude_code_jsonl(path: Path) -> Dict[str, Any]:
    models: List[str] = []
    inp = cache = out = tools = turns = 0
    ts: List[datetime] = []
    ad_hoc_scripts: List[str] = []

    for line in _read_text_safe(path).splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        dt = _parse_iso_ts(str(obj.get("timestamp") or obj.get("created_at") or ""))
        if dt:
            ts.append(dt)
        msg = obj.get("message")
        if isinstance(msg, dict) and (msg.get("usage") or msg.get("role") == "assistant"):
            turns += 1
            m = str(msg.get("model") or "").strip()
            if m and m not in models:
                models.append(m)
            usage = msg.get("usage") or {}
            inp += int(usage.get("input_tokens") or 0) + int(usage.get("cache_creation_input_tokens") or 0)
            cache += int(usage.get("cache_read_input_tokens") or 0)
            out += int(usage.get("output_tokens") or 0)
            content = msg.get("content") or []
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        tools += 1
                        bname = str(block.get("name") or "").lower()
                        if "write" in bname:
                            binput = str(block.get("input") or "").lower()
                            for ext in SCRIPT_EXTS:
                                if ext in binput:
                                    ad_hoc_scripts.append(bname + ":" + ext)
                                    break
    return {
        "models": models,
        "inp": inp,
        "cache": cache,
        "out": out,
        "ts": ts,
        "turns": turns,
        "tools": tools,
        "subagents": 0,
        "ad_hoc_scripts": ad_hoc_scripts,
    }


def _parse_codex_jsonl(path: Path) -> Dict[str, Any]:
    models: List[str] = []
    inp = cache = out = tools = turns = 0
    cum_inp = cum_cache = cum_out = 0
    saw_total = False
    ts: List[datetime] = []

    for line in _read_text_safe(path).splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        dt = _parse_iso_ts(str(obj.get("timestamp") or obj.get("created_at") or ""))
        if dt:
            ts.append(dt)
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else obj
        ptype = str(payload.get("type") or obj.get("type") or "")

        if ptype == "turn_context" and payload.get("model"):
            m = str(payload["model"]).strip()
            if m and m not in models:
                models.append(m)
        elif ptype == "token_count":
            info = payload.get("info") if isinstance(payload.get("info"), dict) else payload
            tot_u = info.get("total_token_usage")
            last_u = info.get("last_token_usage")
            if isinstance(tot_u, dict):
                saw_total = True
                raw_in = int(tot_u.get("input_tokens") or 0)
                c_tok = int(tot_u.get("cached_input_tokens") or 0)
                cum_inp = max(cum_inp, max(0, raw_in - c_tok))
                cum_cache = max(cum_cache, c_tok)
                cum_out = max(cum_out, int(tot_u.get("output_tokens") or 0))
            elif isinstance(last_u, dict):
                raw_in = int(last_u.get("input_tokens") or 0)
                c_tok = int(last_u.get("cached_input_tokens") or 0)
                inp += max(0, raw_in - c_tok)
                cache += c_tok
                out += int(last_u.get("output_tokens") or 0)
        elif ptype in {"function_call", "custom_tool_call", "tool_call"}:
            tools += 1
        elif ptype == "agent_message" or (obj.get("type") == "response_item" and payload.get("role") == "assistant"):
            turns += 1

    if saw_total:
        inp, cache, out = cum_inp, cum_cache, cum_out
    return {
        "models": models,
        "inp": inp,
        "cache": cache,
        "out": out,
        "ts": ts,
        "turns": turns,
        "tools": tools,
        "subagents": 0,
        "ad_hoc_scripts": [],
    }


def _parse_gemini_cli_json(path: Path) -> Dict[str, Any]:
    models: List[str] = []
    inp = cache = out = tools = turns = 0
    ts: List[datetime] = []
    try:
        data = json.loads(_read_text_safe(path))
    except json.JSONDecodeError:
        return {"models": [], "inp": 0, "cache": 0, "out": 0, "ts": [], "turns": 0, "tools": 0, "subagents": 0, "ad_hoc_scripts": []}

    for msg in data.get("messages", []):
        if not isinstance(msg, dict):
            continue
        dt = _parse_iso_ts(str(msg.get("timestamp") or ""))
        if dt:
            ts.append(dt)
        mtype = str(msg.get("type") or msg.get("role") or "").lower()
        if mtype in {"gemini", "model", "assistant"}:
            turns += 1
            m = str(msg.get("model") or "").strip()
            if m and m not in models:
                models.append(m)
            tok = msg.get("tokens") or {}
            if isinstance(tok, dict):
                raw_in = int(tok.get("input") or 0)
                c_tok = int(tok.get("cached") or 0)
                inp += max(0, raw_in - c_tok)
                cache += c_tok
                out += int(tok.get("output") or 0)
            tools += len(msg.get("toolCalls") or [])

    return {
        "models": models,
        "inp": inp,
        "cache": cache,
        "out": out,
        "ts": ts,
        "turns": turns,
        "tools": tools,
        "subagents": 0,
        "ad_hoc_scripts": [],
    }


def _detect_harness(path: Path) -> str:
    if path.suffix.lower() == ".json":
        head = _read_text_safe(path)[:2000]
        if '"messages"' in head:
            return "gemini-cli"
    for line in _read_text_safe(path).splitlines()[:25]:
        if not line.strip():
            continue
        if '"PLANNER_RESPONSE"' in line:
            return "antigravity"
        if '"cache_read_input_tokens"' in line or '"message"' in line and '"usage"' in line:
            return "claude-code"
        if '"token_count"' in line or '"turn_context"' in line:
            return "codex"
    return "antigravity"


def parse_transcript(
    conv_id: str,
    brain_dir: Path,
    harness: str = "auto",
    log_path: str = "",
    logs_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    empty = {
        "ActualModel": "",
        "UncachedInputTokens": 0,
        "CacheReadTokens": 0,
        "OutputTokens": 0,
        "TotalUncachedPlusOutput": 0,
        "WallTimeSec": 0.0,
        "Turns": 0,
        "ToolCalls": 0,
        "SubagentCount": 0,
        "_ad_hoc_scripts": [],
    }

    target_file: Optional[Path] = Path(log_path).resolve() if log_path else None
    if target_file and not target_file.is_file():
        target_file = None

    if not target_file and conv_id:
        ag_path = brain_dir / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
        if ag_path.is_file():
            target_file = ag_path
        elif logs_dir and logs_dir.is_dir():
            for ext in (".jsonl", ".json"):
                cand = logs_dir / f"{conv_id}{ext}"
                if cand.is_file():
                    target_file = cand
                    break
                matches = list(logs_dir.rglob(f"*{conv_id}*{ext}"))
                if matches:
                    target_file = matches[0]
                    break

    if not target_file or not target_file.is_file():
        return empty

    effective_harness = _detect_harness(target_file) if harness == "auto" else harness
    if effective_harness == "antigravity":
        parsed = _parse_antigravity_recursive(
            conv_id or target_file.stem,
            brain_dir,
            set(),
            direct_path=target_file,
        )
    elif effective_harness == "claude-code":
        parsed = _parse_claude_code_jsonl(target_file)
    elif effective_harness == "codex":
        parsed = _parse_codex_jsonl(target_file)
    elif effective_harness == "gemini-cli":
        parsed = _parse_gemini_cli_json(target_file)
    else:
        parsed = _parse_antigravity_recursive(conv_id or target_file.stem, brain_dir, set(), direct_path=target_file)

    ts = parsed["ts"]
    dur = round((max(ts) - min(ts)).total_seconds(), 1) if len(ts) >= 2 else 0.0
    return {
        "ActualModel": "+".join(parsed["models"]),
        "UncachedInputTokens": parsed["inp"],
        "CacheReadTokens": parsed["cache"],
        "OutputTokens": parsed["out"],
        "TotalUncachedPlusOutput": parsed["inp"] + parsed["out"],
        "WallTimeSec": dur,
        "Turns": parsed["turns"],
        "ToolCalls": parsed["tools"],
        "SubagentCount": parsed["subagents"],
        "_ad_hoc_scripts": parsed["ad_hoc_scripts"],
    }


def _semanticize_failure(raw_reason: str) -> str:
    """Project raw verifier/regex strings into semantic behavior hints (Optimizer Feedback Boundary)."""
    if not raw_reason:
        return ""
    cleaned = re.sub(r"regex\s*=\s*\S+", "expected output format", raw_reason, flags=re.I)
    cleaned = re.sub(r"exit=\d+", "deterministic verifier failed", cleaned)
    return cleaned.strip()


def cmd_collect(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest).resolve()
    if not manifest_path.is_file():
        print(f"[ERROR] Manifest not found: {manifest_path}", file=sys.stderr)
        return 1

    manifest = json.loads(_read_text_safe(manifest_path))
    brain_dir = Path(args.brain_dir).resolve() if args.brain_dir else DEFAULT_BRAIN_DIR
    logs_dir = Path(args.logs_dir).resolve() if args.logs_dir else None
    verifier_tpl = args.verifier_cmd or manifest.get("verifier_cmd") or ""

    rows: List[Dict[str, Any]] = []
    ad_hoc_by_task: Dict[str, List[str]] = defaultdict(list)
    semantic_failures: List[Dict[str, str]] = []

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

        metrics = parse_transcript(
            conv_id=item.get("ConvID", ""),
            brain_dir=brain_dir,
            harness=args.harness,
            log_path=item.get("LogPath", ""),
            logs_dir=logs_dir,
        )
        if item.get("Condition", "").lower() == "on" and metrics["_ad_hoc_scripts"]:
            ad_hoc_by_task[f"{item['Tier']}/{item['Task']}"].extend(metrics["_ad_hoc_scripts"])
        if str(passed).strip().lower() == "fail" and fail_reason:
            semantic_failures.append({
                "run_id": item["RunID"],
                "tier": item["Tier"],
                "task": item["Task"],
                "condition": item["Condition"],
                "optimizer_feedback": _semanticize_failure(fail_reason),
            })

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
            "SubagentCount": metrics["SubagentCount"],
        })

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        with out_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    print(f"Collected {len(rows)} runs -> {out_path}")

    if args.out_diagnostics:
        bundling_hints = [
            f"{cell}: subagents wrote ad-hoc scripts {len(scripts)} time(s); bundle reusable script under scripts/."
            for cell, scripts in sorted(ad_hoc_by_task.items())
            if len(scripts) >= 2
        ]
        diag = {
            "runs_collected": len(rows),
            "script_bundling_hints": bundling_hints,
            "semantic_failures": semantic_failures,
        }
        dpath = Path(args.out_diagnostics).resolve()
        dpath.parent.mkdir(parents=True, exist_ok=True)
        dpath.write_text(json.dumps(diag, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Wrote optimizer diagnostics -> {dpath}")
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
        pass_rows = [r for r in sub if r["PassFail"].strip().lower() == "pass"]
        passes = len(pass_rows)
        p_hat = passes / k if k else 0.0

        tot = [float(r["TotalUncachedPlusOutput"]) for r in sub]
        out = [float(r["OutputTokens"]) for r in sub]
        dur = [float(r["WallTimeSec"]) for r in sub]
        tools = [float(r["ToolCalls"]) for r in sub]

        pass_tot = [float(r["TotalUncachedPlusOutput"]) for r in pass_rows]
        pass_out = [float(r["OutputTokens"]) for r in pass_rows]
        pass_dur = [float(r["WallTimeSec"]) for r in pass_rows]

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
            "pass_tot_med": statistics.median(pass_tot) if pass_tot else None,
            "pass_out_med": statistics.median(pass_out) if pass_out else None,
            "pass_dur_med": statistics.median(pass_dur) if pass_dur else None,
            "etps": round(sum(tot) / passes) if passes > 0 else None,
            "eops": round(sum(out) / passes) if passes > 0 else None,
        }
    return summary


def _pct_delta(new_val: Optional[float], old_val: Optional[float]) -> str:
    if new_val is None or old_val is None or old_val == 0:
        return "N/A"
    pct = (new_val - old_val) / old_val * 100.0
    sign = "+" if pct > 0 else ""
    return f"{sign}{pct:.1f}%"


def _hake_gain(off_pass: float, on_pass: float) -> str:
    if off_pass >= 1.0:
        return "N/A" if on_pass >= 1.0 else f"{(on_pass - off_pass)*100:.0f}%"
    g = (on_pass - off_pass) / (1.0 - off_pass)
    return f"{g*100:+.1f}%"


def _grade_from_10(
    score: float,
    security_red_flag: bool = False,
    evidence_level: str = "E2",
    cap_zero_lift: bool = False,
) -> str:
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
    if evidence_level in {"E0", "E1"}:
        return f"{g} ({evidence_level} Only: runtime unverified)"
    if cap_zero_lift and g in {"A", "B"}:
        return "C (capped: zero/negative runtime lift)"
    return g


def compute_overall_score(
    summary: Optional[Dict[Tuple[str, str, str], Dict[str, Any]]],
    lint_data: Optional[Dict[str, Any]],
    trigger_data: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute deterministic 0.0-10.0 score with E0-E2 evidence gating and anti-bloat penalties."""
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
    ab_pairs_evaluated = 0
    any_rel_lift = False
    l3b = 0.0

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
            ab_pairs_evaluated += 1
            if on["pass_rate"] < off["pass_rate"]:
                ab_ratios.append(0.0)
                continue
            rel_lift = max(0.0, on["pass_rate"] - off["pass_rate"])
            if rel_lift > 0:
                any_rel_lift = True
            rel_ratio = min(1.0, 0.5 + rel_lift) if rel_lift > 0 else 0.0

            def _gain(old_v: Optional[float], new_v: Optional[float]) -> float:
                if old_v is None or new_v is None or old_v <= 0:
                    return 0.0
                return max(-0.5, min(1.0, (old_v - new_v) / old_v))

            # Use pass-conditioned medians when both sides have passing trials
            if off["pass_tot_med"] is not None and on["pass_tot_med"] is not None:
                d_old, d_new = off["pass_dur_med"], on["pass_dur_med"]
                t_old, t_new = off["pass_tot_med"], on["pass_tot_med"]
                o_old, o_new = off["pass_out_med"], on["pass_out_med"]
            else:
                d_old, d_new = off["dur_med"], on["dur_med"]
                t_old, t_new = off["tot_med"], on["tot_med"]
                o_old, o_new = off["out_med"], on["out_med"]

            eff_avg = statistics.mean([
                _gain(d_old, d_new),
                _gain(t_old, t_new),
                _gain(o_old, o_new),
            ])
            if rel_lift <= 0 and eff_avg <= 0:
                eff_ratio = 0.0
            elif eff_avg <= 0:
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

    if ab_pairs_evaluated > 0:
        evidence_level = "E2"
    elif summary:
        evidence_level = "E2-OnOnly"
    elif trigger_data is not None:
        evidence_level = "E1"
    else:
        evidence_level = "E0"

    cap_zero_lift = (ab_pairs_evaluated > 0) and (not any_rel_lift) and (l3b == 0.0)
    score_10 = round((earned / max_pts) * 10.0, 1) if max_pts > 0 else 0.0
    grade = _grade_from_10(
        score_10,
        security_red_flag=security_red_flag,
        evidence_level=evidence_level,
        cap_zero_lift=cap_zero_lift,
    )

    if security_red_flag:
        verdict = "Blocked by security finding (hardcoded secret detected); fix immediately before publishing."
    elif evidence_level in {"E0", "E1"}:
        verdict = f"Static/Trigger checks only ({evidence_level}); runtime behavioral lift is not yet verified."
    elif cap_zero_lift:
        verdict = "Over-engineered / Context Bloat: zero reliability gain and net cost/latency regression vs. baseline."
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
        "evidence_level": evidence_level,
        "earned": round(earned, 2),
        "max_pts": round(max_pts, 2),
        "normalized": max_pts < 10.0 and max_pts > 0,
        "verdict": verdict,
        "breakdown": breakdown,
    }


def _find_tier_save_pairs(summary: Dict[Tuple[str, str, str], Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Find tasks where a lightweight/mid tier with Skill On matches or beats Frontier Off."""
    tasks = sorted({tk for (_, tk, _) in summary})
    results: List[Dict[str, Any]] = []
    for task in tasks:
        frontiers = [
            (tier, s) for (tier, tk, cond), s in summary.items()
            if tk == task and cond == "Off" and any(k in tier.lower() for k in FRONTIER_TIERS)
        ]
        lights = [
            (tier, s) for (tier, tk, cond), s in summary.items()
            if tk == task and cond == "On" and any(k in tier.lower() for k in LIGHTWEIGHT_TIERS)
        ]
        for f_tier, f_s in frontiers:
            for l_tier, l_s in lights:
                if l_s["pass_rate"] > 0 and l_s["pass_rate"] >= f_s["pass_rate"]:
                    f_etps = f_s["etps"] if f_s["etps"] is not None else f_s["tot_med"]
                    l_etps = l_s["etps"] if l_s["etps"] is not None else l_s["tot_med"]
                    speedup = (f_s["dur_med"] / l_s["dur_med"]) if l_s["dur_med"] > 0 else 0.0
                    stretch = (f_etps / l_etps) if l_etps > 0 else 0.0
                    results.append({
                        "task": task,
                        "frontier_off": f_tier,
                        "light_on": l_tier,
                        "frontier_pass": f_s["pass_rate"],
                        "light_pass": l_s["pass_rate"],
                        "speedup": speedup,
                        "etps_delta": _pct_delta(l_etps, f_etps),
                        "out_delta": _pct_delta(l_s["out_med"], f_s["out_med"]),
                        "stretch": stretch,
                    })
    return results


def _append_history_tsv(
    tsv_path: Path,
    score: Dict[str, Any],
    gate_status: str,
    skill_bytes: Optional[int],
    note: str,
) -> None:
    header = ["timestamp", "score_10", "grade", "evidence_level", "gate_status", "skill_bytes", "note"]
    exists = tsv_path.is_file()
    tsv_path.parent.mkdir(parents=True, exist_ok=True)
    with tsv_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter="\t")
        if not exists or tsv_path.stat().st_size == 0:
            writer.writerow(header)
        writer.writerow([
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            f"{score['score_10']:.1f}",
            score["grade"],
            score["evidence_level"],
            gate_status,
            str(skill_bytes) if skill_bytes is not None else "-",
            note,
        ])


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
        f"- **Evidence Level**: `{score['evidence_level']}`",
        f"- **Summary**: {score['verdict']}",
    ]

    if lint_data and summary:
        est_ctx = (lint_data.get("info") or {}).get("est_tokens")
        if est_ctx:
            savings_list: List[float] = []
            for tier, task in sorted({(k[0], k[1]) for k in summary}):
                off = summary.get((tier, task, "Off"))
                on = summary.get((tier, task, "On"))
                if not (off and on):
                    continue
                if off["pass_tot_med"] is not None and on["pass_tot_med"] is not None:
                    savings_list.append(off["pass_tot_med"] - on["pass_tot_med"])
                else:
                    savings_list.append(off["tot_med"] - on["tot_med"])
            if savings_list:
                med_save = statistics.median(savings_list)
                if med_save > 0:
                    payback = med_save / float(est_ctx)
                    lines.append(
                        f"- **Skill Context Payback**: ~{est_ctx:,} tokens (`SKILL.md`) -> Median net savings **{med_save:,.0f} tokens/run** (**{payback:.1f}x payback**)"
                    )
                else:
                    lines.append(
                        f"- **Skill Context Payback**: ~{est_ctx:,} tokens (`SKILL.md`) -> Median net delta **{-med_save:+,.0f} tokens/run** (no token payback)"
                    )

    lines.extend([
        "",
        "| Dimension | Score | Evidence |",
        "| :--- | :---: | :--- |",
    ])
    for dim, pts, ev in score["breakdown"]:
        lines.append(f"| {dim} | {pts} | {ev} |")

    gate_failed = False
    gate_status = "NO_GATE"
    old_bytes: Optional[int] = None
    new_bytes: Optional[int] = None

    if summary and csv_path:
        tiers_tasks = sorted({(k[0], k[1]) for k in summary})
        lines.extend([
            "",
            f"Source: `{csv_path.name}`",
            "",
            "## 1. Per-Condition Metrics (Median with Min-Max)",
            "",
            "| Tier | Task | Cond | Pass (c/k) | pass@k | pass^k | Total Tokens (Uncached+Out) | Output Tokens | Wall Time | Tool Calls | ETPS (Tokens/Success) |",
            "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ])
        for tier, task in tiers_tasks:
            for cond in ("Off", "On"):
                s = summary.get((tier, task, cond))
                if not s:
                    continue
                etps_str = f"{s['etps']:,.0f}" if s["etps"] is not None else "Inf (0 pass)"
                lines.append(
                    f"| {tier} | {task} | {cond} | {s['passes']}/{s['k']} ({s['pass_rate']*100:.0f}%) "
                    f"| {s['pass_at_k']*100:.0f}% | {s['pass_pow_k']*100:.0f}% "
                    f"| {s['tot_str']} | {s['out_str']} | {s['dur_str']} | {s['tools_str']} | {etps_str} |"
                )

        lines.extend([
            "",
            "## 2. On vs. Off Token-ROI & 5h Quota Impact",
            "",
            "| Tier | Task | Pass Rate (Off -> On) | Hake Gain (g) | Total Tokens Delta | Pass-Only Tokens Delta | Output Tokens Delta | ETPS Delta | 5h Quota Stretch | Wall Time Delta | Note |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
        ])
        diag_notes: List[str] = []

        for tier, task in tiers_tasks:
            off = summary.get((tier, task, "Off"))
            on = summary.get((tier, task, "On"))
            if not (off and on):
                continue
            pass_tok_delta = _pct_delta(on["pass_tot_med"], off["pass_tot_med"])
            if off["etps"] is not None and on["etps"] is not None and on["etps"] > 0:
                stretch_str = f"{off['etps'] / on['etps']:.1f}x"
            elif off["passes"] == 0 and on["passes"] > 0:
                stretch_str = "Unlocked (0->Pass)"
            else:
                stretch_str = "N/A"

            note = ""
            if off["pass_rate"] < 1.0 and on["pass_rate"] == 1.0:
                note = "Reliability lift (Off had retry waste; Pass-Only & ETPS show true 5h quota savings)"
            if off["pass_rate"] == 1.0 and on["pass_rate"] == 1.0:
                t_chg = abs(on["tot_med"] - off["tot_med"]) / off["tot_med"] if off["tot_med"] > 0 else 0.0
                d_chg = abs(on["dur_med"] - off["dur_med"]) / off["dur_med"] if off["dur_med"] > 0 else 0.0
                if t_chg < 0.05 and d_chg < 0.05:
                    diag_notes.append(f"- [INFO] `{tier}/{task}` appears non-discriminating (100% -> 100% with <5% token/time delta).")
            if min(off["k"], on["k"]) < 5 and (0.0 < off["pass_rate"] < 1.0 or 0.0 < on["pass_rate"] < 1.0):
                diag_notes.append(f"- [WARN] `{tier}/{task}` has small sample size (k={min(off['k'], on['k'])}) with partial pass rate; increase to k=5-10 for statistical power.")

            lines.append(
                f"| {tier} | {task} | {off['pass_rate']*100:.0f}% -> {on['pass_rate']*100:.0f}% "
                f"| {_hake_gain(off['pass_rate'], on['pass_rate'])} "
                f"| {_pct_delta(on['tot_med'], off['tot_med'])} "
                f"| {pass_tok_delta} "
                f"| {_pct_delta(on['out_med'], off['out_med'])} "
                f"| {_pct_delta(on['etps'], off['etps'])} "
                f"| {stretch_str} "
                f"| {_pct_delta(on['dur_med'], off['dur_med'])} | {note} |"
            )

        tier_save_rows = _find_tier_save_pairs(summary)
        if tier_save_rows:
            lines.extend([
                "",
                "## 2b. Model Downgrade Savings (Frontier Off -> Lightweight On)",
                "",
                "| Task | Model Shift (Off -> On) | Pass Rate Parity | Speedup | ETPS Token Delta | Output Token Savings | Token Stretch |",
                "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
            ])
            for a in tier_save_rows:
                lines.append(
                    f"| {a['task']} | `{a['frontier_off']}` Off -> `{a['light_on']}` On "
                    f"| {a['frontier_pass']*100:.0f}% -> {a['light_pass']*100:.0f}% "
                    f"| {a['speedup']:.1f}x | {a['etps_delta']} | {a['out_delta']} | {a['stretch']:.1f}x |"
                )

        if diag_notes:
            lines.extend(["", "### Diagnostic Notes", ""] + diag_notes)

        if args.baseline_skill and args.candidate_skill:
            op = Path(args.baseline_skill)
            np = Path(args.candidate_skill)
            if op.is_dir():
                op = op / "SKILL.md"
            if np.is_dir():
                np = np / "SKILL.md"
            if op.is_file() and np.is_file():
                old_bytes = op.stat().st_size
                new_bytes = np.stat().st_size

        if args.baseline:
            base_path = Path(args.baseline).resolve()
            base = _summarize_csv(base_path)
            lines.extend(["", f"## 3. Ratchet Regression Gate vs `{base_path.name}`", ""])
            gate_msgs: List[str] = []
            baseline_pass_improved = False
            baseline_tok_improved = False

            for (tier, task, cond), cur in sorted(summary.items()):
                if cond != "On":
                    continue
                prev = base.get((tier, task, cond))
                if not prev:
                    continue
                tok_delta = _pct_delta(cur["tot_med"], prev["tot_med"])
                if cur["pass_rate"] > prev["pass_rate"]:
                    baseline_pass_improved = True
                if prev["tot_med"] > 0 and (prev["tot_med"] - cur["tot_med"]) / prev["tot_med"] >= 0.05:
                    baseline_tok_improved = True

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

            if old_bytes is not None and new_bytes is not None and old_bytes > 0:
                growth = (new_bytes - old_bytes) / old_bytes
                if (not baseline_pass_improved) and (not baseline_tok_improved) and new_bytes > old_bytes:
                    gate_failed = True
                    gate_msgs.append(
                        f"- [FAIL] Size Ratchet (Tie-Goes-To-Shorter): SKILL.md grew {old_bytes} -> {new_bytes} bytes (+{growth*100:.1f}%) with no pass-rate or >=5% token win."
                    )
                elif (not baseline_pass_improved) and growth > args.max_skill_growth:
                    gate_failed = True
                    gate_msgs.append(
                        f"- [FAIL] Size Ratchet: SKILL.md grew +{growth*100:.1f}% (> {args.max_skill_growth*100:.0f}% cap) without Pass Rate lift."
                    )
                else:
                    gate_msgs.append(
                        f"- [PASS] Size Ratchet: SKILL.md {old_bytes} -> {new_bytes} bytes ({growth*100:+.1f}%)."
                    )

            lines.extend(gate_msgs or ["- No overlapping `On` cells found in baseline."])
            gate_status = "FAIL" if gate_failed else "PASS"
            lines.append(f"\n**RATCHET GATE: {gate_status}**")

    if args.history_tsv:
        _append_history_tsv(
            Path(args.history_tsv).resolve(),
            score,
            gate_status,
            new_bytes,
            csv_path.name if csv_path else "static-only",
        )

    md = "\n".join(lines) + "\n"
    if args.out:
        out_path = Path(args.out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
        print(f"Wrote report: {out_path}")
    else:
        print(md)

    return 1 if gate_failed else 0


def _skill_md_bytes(skill_arg: str) -> Optional[int]:
    if not skill_arg:
        return None
    p = Path(skill_arg)
    if p.is_dir():
        p = p / "SKILL.md"
    return p.stat().st_size if p.is_file() else None


def cmd_tally(args: argparse.Namespace) -> int:
    key_path = Path(args.key).resolve()
    votes_dir = Path(args.votes_dir).resolve()
    if not key_path.is_file() or not votes_dir.is_dir():
        print("[ERROR] Key file or votes directory not found.", file=sys.stderr)
        return 1

    key_data = json.loads(_read_text_safe(key_path))
    cases_map: Dict[str, Dict[str, Dict[str, str]]] = key_data.get("cases", {})

    votes_by_judge: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for vf in sorted(votes_dir.glob("j*.json")):
        j_name = vf.stem
        items = json.loads(_read_text_safe(vf))
        if isinstance(items, list):
            votes_by_judge[j_name] = {str(it["case_id"]): it for it in items if "case_id" in it}

    case_results: List[Dict[str, Any]] = []
    wins = losses = ties = 0
    cand_checks_total = base_checks_total = 0
    disputed_claims: List[Dict[str, str]] = []
    rerun_cases: List[str] = []

    for cid, j_mapping in sorted(cases_map.items()):
        c_votes = b_votes = t_votes = 0
        c_chk = b_chk = 0
        for j_name, ab_map in sorted(j_mapping.items()):
            v = votes_by_judge.get(j_name, {}).get(cid)
            if not v:
                continue
            pref = str(v.get("winner", "tie")).strip().upper()
            if pref in {"A", "B"}:
                role = ab_map.get(pref, "")
                if role == "candidate":
                    c_votes += 1
                elif role == "baseline":
                    b_votes += 1
            else:
                t_votes += 1

            chk_obj = v.get("checks_score") if isinstance(v.get("checks_score"), dict) else {}
            a_chk = int(chk_obj.get("A") or 0)
            b_chk_val = int(chk_obj.get("B") or 0)
            if ab_map.get("A") == "candidate":
                c_chk += a_chk
                b_chk += b_chk_val
            else:
                b_chk += a_chk
                c_chk += b_chk_val

            raw_claims = v.get("disputed_claims") or []
            if isinstance(raw_claims, str):
                raw_claims = [raw_claims] if raw_claims.strip() else []
            for claim in raw_claims:
                c_txt = str(claim or "").strip()
                if c_txt:
                    disputed_claims.append({"case_id": cid, "judge": j_name, "claim": c_txt})

        if c_votes > b_votes:
            outcome = "candidate_win"
            wins += 1
        elif b_votes > c_votes:
            outcome = "baseline_win"
            losses += 1
        else:
            outcome = "tie"
            ties += 1

        if c_votes > 0 and b_votes > 0 and abs(c_votes - b_votes) == 1:
            rerun_cases.append(cid)

        cand_checks_total += c_chk
        base_checks_total += b_chk
        case_results.append({
            "case_id": cid,
            "outcome": outcome,
            "candidate_votes": c_votes,
            "baseline_votes": b_votes,
            "ties": t_votes,
            "candidate_checks_sum": c_chk,
            "baseline_checks_sum": b_chk,
        })

    base_bytes = _skill_md_bytes(args.baseline_skill)
    cand_bytes = _skill_md_bytes(args.candidate_skill)
    checks_regressed = cand_checks_total < base_checks_total

    if args.hold_on_dispute and disputed_claims:
        decision = "HOLD_FOR_VERIFICATION"
    elif checks_regressed:
        decision = "REVERT"
    elif wins > losses:
        decision = "KEEP"
    elif wins == losses and base_bytes is not None and cand_bytes is not None and cand_bytes < base_bytes:
        decision = "KEEP (tie-breaker: shorter SKILL.md)"
    else:
        decision = "REVERT"

    summary = {
        "decision": decision,
        "wins": wins,
        "losses": losses,
        "ties": ties,
        "candidate_checks_sum": cand_checks_total,
        "baseline_checks_sum": base_checks_total,
        "baseline_skill_bytes": base_bytes,
        "candidate_skill_bytes": cand_bytes,
        "rerun_recommended": rerun_cases if abs(wins - losses) == 1 else [],
        "disputed_claims": disputed_claims,
        "cases": case_results,
    }

    if args.out:
        out_p = Path(args.out).resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    md_lines = [
        "# Blind Pairwise Tally",
        "",
        f"- **Decision**: **{decision}** ({wins}W / {ties}T / {losses}L)",
        f"- **Checks Sum**: Candidate `{cand_checks_total}` vs Baseline `{base_checks_total}`",
    ]
    if base_bytes is not None and cand_bytes is not None:
        md_lines.append(f"- **SKILL.md Size**: {base_bytes} -> {cand_bytes} bytes")
    if disputed_claims:
        md_lines.append(f"- **Disputed Claims ({len(disputed_claims)})**: verify before finalizing!")
    if args.out_md:
        mp = Path(args.out_md).resolve()
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print("\n".join(md_lines))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Score triggers, collect multi-harness logs, tally blind votes, and generate Token-ROI reports.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_trig = sub.add_parser("score-triggers", help="Compute Precision/Recall/F1 and confusion matrix")
    p_trig.add_argument("--truth", required=True, help="Ground-truth JSON array of {id, prompt, should_trigger}")
    p_trig.add_argument("--predictions", required=True, help="JSON dict {id: chosen_skill} or list of trial dicts")
    p_trig.add_argument("--skill-name", required=True, help="Target skill name expected for positive queries")
    p_trig.add_argument("--split", default="test", help="Label for this split (default: test)")
    p_trig.add_argument("--out", default="", help="Optional path to save JSON score summary")
    p_trig.add_argument("--json", action="store_true", help="Print JSON output to stdout")
    p_trig.set_defaults(func=cmd_score_triggers)

    p_col = sub.add_parser("collect", help="Collect metrics from eval_manifest.json and agent transcripts")
    p_col.add_argument("--manifest", required=True, help="Path to eval_manifest.json")
    p_col.add_argument("--out", required=True, help="Output results.csv path")
    p_col.add_argument("--brain-dir", default="", help="Override Antigravity brain directory")
    p_col.add_argument("--harness", default="auto", choices=["auto", "antigravity", "claude-code", "codex", "gemini-cli"], help="Transcript log format (default: auto)")
    p_col.add_argument("--logs-dir", default="", help="Optional root directory containing CLI session logs")
    p_col.add_argument("--verifier-cmd", default="", help="Verifier command template using {task} and {work_dir}")
    p_col.add_argument("--out-diagnostics", default="", help="Optional path to write semantic optimizer_feedback.json")
    p_col.set_defaults(func=cmd_collect)

    p_tal = sub.add_parser("tally", help="Unblind and tally judge votes with Tie-Goes-To-Shorter")
    p_tal.add_argument("--key", required=True, help="Path to blind_key.json from prepare_eval.py blind-pair")
    p_tal.add_argument("--votes-dir", required=True, help="Directory containing j1.json, j2.json, ...")
    p_tal.add_argument("--baseline-skill", default="", help="Optional baseline SKILL.md or directory for size tie-breaker")
    p_tal.add_argument("--candidate-skill", default="", help="Optional candidate SKILL.md or directory for size tie-breaker")
    p_tal.add_argument("--hold-on-dispute", action="store_true", help="Hold decision if any disputed_claims are reported")
    p_tal.add_argument("--out", default="", help="Optional JSON output path")
    p_tal.add_argument("--out-md", default="", help="Optional Markdown summary output path")
    p_tal.add_argument("--json", action="store_true", help="Print JSON output to stdout")
    p_tal.set_defaults(func=cmd_tally)

    p_rep = sub.add_parser("report", help="Generate 10-point scored Token-ROI report and optional Ratchet gate")
    p_rep.add_argument("--csv", default="", help="Path to results.csv (Layer 3)")
    p_rep.add_argument("--lint-json", default="", help="Optional Layer 1 validate_skill.py --json output")
    p_rep.add_argument("--trigger-json", default="", help="Optional Layer 2 score-triggers --out JSON")
    p_rep.add_argument("--out", default="", help="Optional output Markdown report path")
    p_rep.add_argument("--baseline", default="", help="Optional baseline results.csv for Ratchet gate")
    p_rep.add_argument("--max-token-regression", type=float, default=0.20, help="Max allowed token increase ratio (default: 0.20)")
    p_rep.add_argument("--baseline-skill", default="", help="Optional baseline SKILL.md or dir for Size Ratchet")
    p_rep.add_argument("--candidate-skill", default="", help="Optional candidate SKILL.md or dir for Size Ratchet")
    p_rep.add_argument("--max-skill-growth", type=float, default=0.10, help="Max SKILL.md byte growth without Pass Rate lift (default: 0.10)")
    p_rep.add_argument("--history-tsv", default="", help="Optional history.tsv path to append run record")
    p_rep.set_defaults(func=cmd_report)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
