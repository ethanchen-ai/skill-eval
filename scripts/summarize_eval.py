#!/usr/bin/env python3
"""
Layer 2, 3 & 4 Trigger Scorer, Multi-Harness Transcript Collector, Token-ROI Profiler,
10-Point Evaluator & Read-Only Regression Gate.

Subcommands:
  score-triggers  Compute Precision/Recall/F1 & Neighbor Confusion Matrix
  collect         Parse Antigravity / Claude Code / Codex / Gemini CLI logs -> results.csv
  report          Compute 0-10 score, Pass-Only Tokens, ETPS, Quota Stretch & Regression Gate

Zero external dependencies (Python 3.8+ standard library only).
"""

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import statistics
import subprocess
import sys
import shlex
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from eval_contracts import full_evidence_issue, read_eval_mode

DEFAULT_BRAIN_DIR = Path.home() / ".gemini" / "antigravity" / "brain"
CHILD_CONVID_RE = re.compile(r'"conversationId"\s*:\s*"([0-9a-fA-F-]{36})"')
SCRIPT_EXTS = {".py", ".sh", ".ps1", ".js", ".ts"}

TIER_LIGHTWEIGHT_TOKENS = {"lite", "haiku", "mini", "nano", "small", "fast"}
TIER_BALANCED_TOKENS = {"flash", "sonnet", "medium", "balanced", "standard", "default"}
TIER_FRONTIER_TOKENS = {"pro", "opus", "ultra", "max", "o1", "o3", "o4", "frontier", "reasoning", "large"}

EFF_NOISE_DEADZONE = 0.05
EFF_FULL_GAIN = 0.40

# Two-tailed 95% Student-t critical values by degrees of freedom (df = 1..30)
T_CRIT_95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
    6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
    11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
    16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
    26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
}


def _tier_rank(tier: str, custom_order: Optional[Dict[str, int]] = None) -> Optional[int]:
    """Map model tier label to ordinal capability rank (0=Lightweight, 1=Balanced, 2=Frontier)."""
    norm = tier.strip().lower()
    if custom_order and norm in custom_order:
        return custom_order[norm]
    tokens = {t for t in re.split(r"[^a-z0-9]+", norm) if t}
    if not tokens:
        return None
    if tokens & TIER_LIGHTWEIGHT_TOKENS:
        return 0
    if (tokens & TIER_FRONTIER_TOKENS) or ("gpt5" in tokens) or ("gpt" in tokens and "5" in tokens):
        return 2
    if (tokens & TIER_BALANCED_TOKENS) or ("gpt" in tokens and any(t.startswith("4") for t in tokens)):
        return 1
    return None


def _paired_diff_ci(diffs: List[float]) -> Optional[Dict[str, float]]:
    """Compute paired-difference mean and 95% Student-t CI (Miller, 2024)."""
    n = len(diffs)
    if n < 2:
        return None
    mean_v = statistics.mean(diffs)
    sd_v = statistics.stdev(diffs)
    se_v = sd_v / math.sqrt(n)
    t_crit = T_CRIT_95.get(n - 1, 1.960)
    margin = t_crit * se_v
    return {
        "n": float(n),
        "mean": mean_v,
        "sd": sd_v,
        "se": se_v,
        "t_crit": t_crit,
        "ci_low": mean_v - margin,
        "ci_high": mean_v + margin,
    }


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
    tool_inputs: Optional[List[str]] = None,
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
                if tool_inputs is not None and tname != "send_message":
                    tool_inputs.append(f"{tname} {tc.get('args')}")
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
        sub = _parse_antigravity_recursive(cid, brain_dir, visited, tool_inputs=tool_inputs)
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


def _parse_claude_code_jsonl(path: Path, tool_inputs: Optional[List[str]] = None) -> Dict[str, Any]:
    models: List[str] = []
    turns = tools = 0
    no_id_inp = no_id_cache = no_id_out = 0
    msg_usage: Dict[str, Tuple[int, int, int]] = {}
    seen_msg_ids: Set[str] = set()
    seen_tool_ids: Set[str] = set()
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
            msg_id = str(msg.get("id") or "").strip()
            if not msg_id or msg_id not in seen_msg_ids:
                turns += 1
                if msg_id:
                    seen_msg_ids.add(msg_id)
            m = str(msg.get("model") or "").strip()
            if m and m not in models:
                models.append(m)
            usage = msg.get("usage") or {}
            u_inp = int(usage.get("input_tokens") or 0) + int(usage.get("cache_creation_input_tokens") or 0)
            u_cache = int(usage.get("cache_read_input_tokens") or 0)
            u_out = int(usage.get("output_tokens") or 0)
            if msg_id:
                prev_inp, prev_cache, prev_out = msg_usage.get(msg_id, (0, 0, 0))
                msg_usage[msg_id] = (max(prev_inp, u_inp), max(prev_cache, u_cache), max(prev_out, u_out))
            else:
                no_id_inp += u_inp
                no_id_cache += u_cache
                no_id_out += u_out
            content = msg.get("content") or []
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        if tool_inputs is not None:
                            tool_inputs.append(f"{block.get('name')} {block.get('input')}")
                        tool_id = str(block.get("id") or "").strip()
                        if tool_id:
                            if tool_id in seen_tool_ids:
                                continue
                            seen_tool_ids.add(tool_id)
                        tools += 1
                        bname = str(block.get("name") or "").lower()
                        if "write" in bname:
                            binput = str(block.get("input") or "").lower()
                            for ext in SCRIPT_EXTS:
                                if ext in binput:
                                    ad_hoc_scripts.append(bname + ":" + ext)
                                    break

    inp = no_id_inp + sum(v[0] for v in msg_usage.values())
    cache = no_id_cache + sum(v[1] for v in msg_usage.values())
    out = no_id_out + sum(v[2] for v in msg_usage.values())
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


def _parse_codex_jsonl(path: Path, tool_inputs: Optional[List[str]] = None) -> Dict[str, Any]:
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
        elif ptype == "turn.completed":
            usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else obj.get("usage")
            if isinstance(usage, dict):
                raw_in = int(usage.get("input_tokens") or 0)
                c_tok = int(usage.get("cached_input_tokens") or 0)
                inp += max(0, raw_in - c_tok)
                cache += c_tok
                out += int(usage.get("output_tokens") or 0)
        elif ptype == "item.completed":
            item_obj = payload.get("item") if isinstance(payload.get("item"), dict) else {}
            itype = str(item_obj.get("type") or "")
            if itype == "command_execution":
                tools += 1
                if tool_inputs is not None:
                    tool_inputs.append(str(item_obj.get("command") or ""))
            elif itype == "agent_message":
                turns += 1
        elif ptype in {"function_call", "custom_tool_call", "tool_call"}:
            tools += 1
            if tool_inputs is not None:
                tool_inputs.append(str(payload.get("arguments") or payload.get("input") or ""))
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


def _parse_gemini_cli_json(path: Path, tool_inputs: Optional[List[str]] = None) -> Dict[str, Any]:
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
                out += int(tok.get("output") or 0) + int(tok.get("thoughts") or 0)
            calls = msg.get("toolCalls") or []
            tools += len(calls)
            if tool_inputs is not None:
                for call in calls:
                    if isinstance(call, dict):
                        tool_inputs.append(f"{call.get('name')} {call.get('args')}")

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
    for line in _read_text_safe(path).splitlines()[:50]:
        if not line.strip():
            continue
        if '"PLANNER_RESPONSE"' in line:
            return "antigravity"
        if '"cache_read_input_tokens"' in line or '"message"' in line and '"usage"' in line:
            return "claude-code"
        if (
            '"token_count"' in line
            or '"turn_context"' in line
            or '"thread.started"' in line
            or '"turn.completed"' in line
            or '"cached_input_tokens"' in line
        ):
            return "codex"
    return "antigravity"


def parse_transcript(
    conv_id: str,
    brain_dir: Path,
    harness: str = "auto",
    log_path: str = "",
    logs_dir: Optional[Path] = None,
    tool_inputs: Optional[List[str]] = None,
) -> Dict[str, Any]:
    empty = {
        "ActualModel": "",
        "Harness": "",
        "UncachedInputTokens": 0,
        "CacheReadTokens": 0,
        "OutputTokens": 0,
        "TotalUncachedPlusOutput": 0,
        "WallTimeSec": 0.0,
        "Turns": 0,
        "ToolCalls": 0,
        "ConvID": "",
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
    if effective_harness == "claude-code":
        parsed = _parse_claude_code_jsonl(target_file, tool_inputs)
    elif effective_harness == "codex":
        parsed = _parse_codex_jsonl(target_file, tool_inputs)
    elif effective_harness == "gemini-cli":
        parsed = _parse_gemini_cli_json(target_file, tool_inputs)
    else:
        parsed = _parse_antigravity_recursive(
            conv_id or target_file.stem,
            brain_dir,
            set(),
            direct_path=target_file,
            tool_inputs=tool_inputs,
        )

    ts = parsed["ts"]
    dur = round((max(ts) - min(ts)).total_seconds(), 1) if len(ts) >= 2 else 0.0
    return {
        "ActualModel": "+".join(parsed["models"]),
        "Harness": effective_harness,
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


def _audit_off_skill_leak(
    tool_inputs: List[str],
    skill_name: str,
    snapshot_dir: str,
) -> List[str]:
    """Inspect only tool-call arguments in an Off run for accidental reads/invocations of the target skill."""
    sname = skill_name.strip().lower()
    if not sname and not snapshot_dir:
        return []

    path_markers: List[str] = []
    if sname:
        path_markers.extend([
            f"{sname}/skill.md",
            f"skills/{sname}",
            f"skill_snapshot/{sname}",
        ])
    script_names: List[str] = []
    if snapshot_dir:
        sdir = Path(snapshot_dir) / "scripts"
        if sdir.is_dir():
            for child in sorted(sdir.iterdir()):
                if child.is_file() and child.suffix.lower() in {".py", ".sh", ".ps1", ".js", ".ts"}:
                    script_names.append(child.name.lower())

    if not path_markers and not script_names:
        return []

    leaks: List[str] = []
    for raw_text in tool_inputs:
        norm = raw_text.replace("\\\\", "/").replace("\\", "/").lower()
        matched = next((m for m in path_markers if m in norm), "")
        if not matched:
            matched = next((sn for sn in script_names if sn in norm), "")
        if matched and matched not in leaks:
            leaks.append(matched)
    return leaks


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
    eval_mode = str(manifest.get("eval_mode") or "").strip().lower()
    brain_dir = Path(args.brain_dir).resolve() if args.brain_dir else DEFAULT_BRAIN_DIR
    logs_dir = Path(args.logs_dir).resolve() if args.logs_dir else None
    verifier_tpl = args.verifier_cmd or manifest.get("verifier_cmd") or ""

    rows: List[Dict[str, Any]] = []
    ad_hoc_by_task: Dict[str, List[str]] = defaultdict(list)
    semantic_failures: List[Dict[str, str]] = []
    isolation_leaks: List[Dict[str, Any]] = []
    verifier_err_shown = 0

    for item in manifest.get("runs", []):
        passed = item.get("PassFail", "")
        fail_reason = item.get("FailureReason", "")

        if verifier_tpl and (getattr(args, "reverify", False) or not passed):
            work_dir_native = str(item["WorkDir"])
            work_dir_posix = work_dir_native.replace("\\", "/")
            cmd_str = verifier_tpl.format(
                task=item["Task"],
                TASK=item["Task"],
                task_lower=item["Task"].lower(),
                work_dir=work_dir_posix,
                work_dir_native=work_dir_native,
                run_id=item["RunID"],
            )
            try:
                proc = subprocess.run(
                    shlex.split(cmd_str),
                    shell=False,
                    cwd=work_dir_native,
                    capture_output=True,
                    text=True,
                    timeout=args.verifier_timeout,
                )
                returncode = proc.returncode
                stdout, stderr = proc.stdout, proc.stderr
            except subprocess.TimeoutExpired as exc:
                returncode = -1
                stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                stderr = f"Verifier timed out after {args.verifier_timeout}s."
            except (OSError, ValueError) as exc:
                returncode = -1
                stdout, stderr = "", f"Verifier could not start: {exc}"
            passed = "Pass" if returncode == 0 else "Fail"
            if returncode != 0:
                combined = stdout + "\n" + stderr
                fail_lines = [l.strip() for l in combined.splitlines() if "FAIL" in l.upper()]
                if fail_lines:
                    fail_reason = "; ".join(fail_lines[:3])
                else:
                    err_lines = [l.strip() for l in stderr.splitlines() if l.strip()]
                    if not err_lines:
                        err_lines = [l.strip() for l in stdout.splitlines() if l.strip()]
                    err_tail = " | ".join(err_lines[-2:])
                    fail_reason = f"{err_tail} (exit={returncode})" if err_tail else f"exit={returncode}"
                if returncode != 1 and verifier_err_shown < 3:
                    verifier_err_shown += 1
                    print(
                        f"[WARN] Verifier error on {item['RunID']} (exit={returncode}): {fail_reason}",
                        file=sys.stderr,
                    )
            else:
                fail_reason = ""

        tool_inputs = [] if item.get("Condition", "").lower() == "off" else None
        metrics = parse_transcript(
            conv_id=item.get("ConvID", ""),
            brain_dir=brain_dir,
            harness=args.harness,
            log_path=item.get("LogPath", ""),
            logs_dir=logs_dir,
            tool_inputs=tool_inputs,
        )
        if item.get("Condition", "").lower() == "on" and metrics["_ad_hoc_scripts"]:
            ad_hoc_by_task[f"{item['Tier']}/{item['Task']}"].extend(metrics["_ad_hoc_scripts"])
        if tool_inputs:
            leaks = _audit_off_skill_leak(
                tool_inputs,
                str(manifest.get("skill_name") or ""),
                str(manifest.get("skill_snapshot_dir") or ""),
            )
            if leaks:
                print(
                    f"[WARN] Potential Off isolation leak in {item['RunID']}: {', '.join(leaks)}",
                    file=sys.stderr,
                )
                isolation_leaks.append({"run_id": item["RunID"], "matches": leaks})
        if str(passed).strip().lower() == "fail" and fail_reason:
            semantic_failures.append({
                "run_id": item["RunID"],
                "tier": item["Tier"],
                "task": item["Task"],
                "condition": item["Condition"],
                "optimizer_feedback": _semanticize_failure(fail_reason),
            })

        rows.append({
            "EvalMode": eval_mode,
            "RunID": item["RunID"],
            "Tier": item["Tier"],
            "ActualModel": metrics["ActualModel"],
            "Harness": metrics["Harness"],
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
            "isolation_leaks": isolation_leaks,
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
            "dur_max": max(dur) if dur else 0.0,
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
    cap_pass_regression: bool = False,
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
    if cap_pass_regression and g in {"A", "B"}:
        return "C (capped: pass-rate regression)"
    if cap_zero_lift and g in {"A", "B"}:
        return "C (capped: zero/negligible runtime lift)"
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
    avg_ab_ratio = 0.0
    regressed_cells: List[str] = []
    net_pass_deltas: List[float] = []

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
                f"avg Pass={avg_pass*100:.1f}%, avg pass^k (p̂^k)={avg_pow*100:.1f}%",
            ))

        pairs = sorted({(t, tk) for (t, tk, _) in summary})
        ab_ratios: List[float] = []
        for tier, task in pairs:
            off = summary.get((tier, task, "Off"))
            on = summary.get((tier, task, "On"))
            if not (off and on):
                continue
            ab_pairs_evaluated += 1
            net_pass_deltas.append(on["pass_rate"] - off["pass_rate"])
            if on["pass_rate"] < off["pass_rate"]:
                regressed_cells.append(f"{tier}/{task} ({off['pass_rate']*100:.0f}% -> {on['pass_rate']*100:.0f}%)")
                ab_ratios.append(0.0)
                continue
            if on["passes"] == 0:
                # Both 0% pass: faster failure must not earn efficiency lift points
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
            # Continuous mapping with 5% noise deadzone (eliminates 0.0 -> 0.40 cliff at eff_avg = 0+)
            if eff_avg < EFF_NOISE_DEADZONE:
                eff_ratio = 0.0
            elif eff_avg >= EFF_FULL_GAIN:
                eff_ratio = 1.0
            else:
                eff_ratio = (eff_avg - EFF_NOISE_DEADZONE) / (EFF_FULL_GAIN - EFF_NOISE_DEADZONE)

            ab_ratios.append(max(rel_ratio, eff_ratio) if rel_lift > 0 else eff_ratio)

        if ab_ratios:
            avg_ab_ratio = statistics.mean(ab_ratios)
            l3b = avg_ab_ratio * 2.5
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

    net_pass_lift = statistics.mean(net_pass_deltas) if net_pass_deltas else 0.0
    cap_pass_regression = bool(regressed_cells) and (net_pass_lift <= 0.0)
    cap_zero_lift = (ab_pairs_evaluated > 0) and (not any_rel_lift) and (avg_ab_ratio < 0.10)
    score_10 = round((earned / max_pts) * 10.0, 1) if max_pts > 0 else 0.0
    grade = _grade_from_10(
        score_10,
        security_red_flag=security_red_flag,
        evidence_level=evidence_level,
        cap_zero_lift=cap_zero_lift,
        cap_pass_regression=cap_pass_regression,
    )

    if security_red_flag:
        verdict = "Blocked by security finding (hardcoded secret detected); fix immediately before publishing."
    elif evidence_level in {"E0", "E1"}:
        verdict = f"Static/Trigger checks only ({evidence_level}); runtime behavioral lift is not yet verified."
    elif cap_pass_regression:
        verdict = "Pass-rate regression detected with Skill On and no net reliability lift; revise or rollback before use."
    elif cap_zero_lift:
        verdict = "Over-engineered / Context Bloat: negligible runtime gain (<10% A/B impact) and zero reliability lift."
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
        "regressed_cells": regressed_cells,
        "cap_zero_lift": cap_zero_lift,
        "cap_pass_regression": cap_pass_regression,
        "avg_ab_ratio": round(avg_ab_ratio, 4),
    }


def _find_tier_save_pairs(
    summary: Dict[Tuple[str, str, str], Dict[str, Any]],
    tier_order: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Find tasks where a lower-tier model with Skill On matches or beats a higher-tier Off."""
    custom_order = (
        {t.strip().lower(): i for i, t in enumerate(tier_order) if t.strip()}
        if tier_order
        else None
    )
    tasks = sorted({tk for (_, tk, _) in summary})
    results: List[Dict[str, Any]] = []
    for task in tasks:
        off_candidates = [
            (tier, r, s)
            for (tier, tk, cond), s in summary.items()
            if tk == task and cond == "Off"
            for r in [_tier_rank(tier, custom_order)]
            if r is not None
        ]
        on_candidates = [
            (tier, r, s)
            for (tier, tk, cond), s in summary.items()
            if tk == task and cond == "On"
            for r in [_tier_rank(tier, custom_order)]
            if r is not None
        ]
        for h_tier, h_rank, h_s in off_candidates:
            for l_tier, l_rank, l_s in on_candidates:
                if l_rank >= h_rank:
                    continue
                if l_s["pass_rate"] > 0 and l_s["pass_rate"] >= h_s["pass_rate"]:
                    h_etps = h_s["etps"] if h_s["etps"] is not None else h_s["tot_med"]
                    l_etps = l_s["etps"] if l_s["etps"] is not None else l_s["tot_med"]
                    speedup = (h_s["dur_med"] / l_s["dur_med"]) if l_s["dur_med"] > 0 else 0.0
                    stretch = (h_etps / l_etps) if l_etps > 0 else 0.0
                    results.append({
                        "task": task,
                        "frontier_off": h_tier,
                        "light_on": l_tier,
                        "h_rank": h_rank,
                        "l_rank": l_rank,
                        "frontier_pass": h_s["pass_rate"],
                        "light_pass": l_s["pass_rate"],
                        "speedup": speedup,
                        "etps_delta": _pct_delta(l_etps, h_etps),
                        "out_delta": _pct_delta(l_s["out_med"], h_s["out_med"]),
                        "stretch": stretch,
                    })
    results.sort(key=lambda r: (r["task"], -r["h_rank"], r["l_rank"], r["frontier_off"], r["light_on"]))
    return results


def _file_sha256(path_str: str) -> str:
    if not path_str:
        return "-"
    p = Path(path_str)
    if p.is_dir():
        p = p / "SKILL.md"
    if not p.is_file():
        return "-"
    digest = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _extract_csv_provenance(csv_path: Path) -> Dict[str, Any]:
    actual_models: Set[str] = set()
    harnesses: Set[str] = set()
    models_by_cell: Dict[Tuple[str, str, str], Set[str]] = defaultdict(set)
    harnesses_by_cell: Dict[Tuple[str, str, str], Set[str]] = defaultdict(set)
    for row in csv.DictReader(io.StringIO(_read_text_safe(csv_path))):
        tier = (row.get("Tier") or row.get("Model") or "").strip()
        task = (row.get("Task") or "").strip()
        cond = (row.get("Condition") or "").strip()
        model = (row.get("ActualModel") or "").strip()
        harness = (row.get("Harness") or "").strip()
        if model:
            actual_models.add(model)
            models_by_cell[(tier, task, cond)].add(model)
        if harness:
            harnesses.add(harness)
            harnesses_by_cell[(tier, task, cond)].add(harness)
    return {
        "actual_models": sorted(actual_models),
        "harnesses": sorted(harnesses),
        "models_by_cell": models_by_cell,
        "harnesses_by_cell": harnesses_by_cell,
    }


def _append_history_tsv(
    tsv_path: Path,
    score: Dict[str, Any],
    gate_status: str,
    skill_bytes: Optional[int],
    note: str,
    actual_models: str = "-",
    harness: str = "-",
    skill_sha256: str = "-",
) -> None:
    header = [
        "timestamp", "score_10", "grade", "evidence_level", "gate_status",
        "skill_bytes", "actual_models", "harness", "skill_sha256", "note",
    ]
    legacy_header = ["timestamp", "score_10", "grade", "evidence_level", "gate_status", "skill_bytes", "note"]
    exists = tsv_path.is_file() and tsv_path.stat().st_size > 0
    tsv_path.parent.mkdir(parents=True, exist_ok=True)

    if exists:
        raw_text = _read_text_safe(tsv_path)
        existing_rows = list(csv.reader(io.StringIO(raw_text), delimiter="\t"))
        if existing_rows and existing_rows[0] == legacy_header:
            migrated = [header]
            for r in existing_rows[1:]:
                if len(r) == len(legacy_header):
                    migrated.append(r[:6] + ["-", "-", "-"] + [r[6]])
                elif r:
                    migrated.append(r)
            with tsv_path.open("w", newline="", encoding="utf-8") as f:
                csv.writer(f, delimiter="\t").writerows(migrated)

    with tsv_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter="\t")
        if not exists:
            writer.writerow(header)
        writer.writerow([
            datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            f"{score['score_10']:.1f}",
            score["grade"],
            score["evidence_level"],
            gate_status,
            str(skill_bytes) if skill_bytes is not None else "-",
            actual_models or "-",
            harness or "-",
            skill_sha256 or "-",
            note,
        ])


def _handle_badge_outputs(
    args: argparse.Namespace,
    csv_path: Optional[Path],
) -> Optional[int]:
    if not args.badge_json and not args.publish:
        return None
    if not csv_path or not csv_path.is_file():
        print("[ERROR] --csv is required when using --badge-json or --publish.", file=sys.stderr)
        return 1

    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import publish_badge  # type: ignore

    skill_md_arg = (args.skill_md or args.candidate_skill or "").strip()
    skill_md_path: Optional[Path] = None
    skill_sha256 = ""
    if skill_md_arg:
        skill_md_path = publish_badge.resolve_skill_md(skill_md_arg)
        if not skill_md_path.is_file():
            print(f"[ERROR] SKILL.md not found: {skill_md_path}", file=sys.stderr)
            return 1
        skill_sha256 = publish_badge.compute_file_sha256(skill_md_path)
    elif args.publish:
        print("[ERROR] --skill-md (or --candidate-skill) is required for --publish to compute SHA-256.", file=sys.stderr)
        return 1

    repo = (args.repo or "").strip()
    if args.publish and not repo:
        print("[ERROR] --repo (owner/name) is required for --publish.", file=sys.stderr)
        return 1

    skill_name = (args.skill_name or "").strip() or publish_badge.extract_skill_name(skill_md_path)

    try:
        payload = publish_badge.build_eval_payload(
            csv_path=csv_path,
            repo=repo or "local/skill-eval",
            skill_name=skill_name,
            skill_sha256=skill_sha256,
            tier_filter=args.badge_tier,
        )
    except Exception as exc:
        print(f"[ERROR] Failed to build badge payload: {exc}", file=sys.stderr)
        return 1

    if args.badge_json:
        badge_obj = publish_badge.build_static_badge_json(payload, style=args.badge_style)
        badge_path = Path(args.badge_json).resolve()
        badge_path.parent.mkdir(parents=True, exist_ok=True)
        badge_path.write_text(json.dumps(badge_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote badge JSON: {badge_path}")
        if repo:
            git_root = publish_badge._find_git_root(badge_path.parent)
            base_dir = git_root or Path.cwd().resolve()
            try:
                rel_badge = str(badge_path.relative_to(base_dir)).replace("\\", "/")
            except ValueError:
                rel_badge = badge_path.name
            rel_report = ""
            if args.out:
                rpt_path = Path(args.out).resolve()
                try:
                    rel_report = str(rpt_path.relative_to(base_dir)).replace("\\", "/")
                except ValueError:
                    if git_root:
                        print(
                            f"[WARN] Report path ({rpt_path}) is outside git repo ({git_root}); omitting report link from badge Markdown.",
                            file=sys.stderr,
                        )
                    else:
                        rel_report = rpt_path.name
            md_flat, md_hero = publish_badge.format_static_badge_markdown(
                repo=repo,
                badge_rel_path=rel_badge,
                branch=args.badge_branch,
                report_rel_path=rel_report,
            )
            print("\nREADME.md Static Badge Markdown (Standard):")
            print(md_flat)
            print("\nREADME.md Static Badge Markdown (Hero):")
            print(md_hero)

    if args.publish:
        worker_url = (args.publish_url or os.environ.get("SKILL_EVAL_PUBLISH_URL", "")).strip()
        secret = os.environ.get("SKILL_EVAL_PUBLISH_SECRET", "").strip()
        if not worker_url or not secret:
            print(
                "[ERROR] --publish requires SKILL_EVAL_PUBLISH_URL (or --publish-url) and SKILL_EVAL_PUBLISH_SECRET.",
                file=sys.stderr,
            )
            return 1
        try:
            result = publish_badge.publish_eval_report(worker_url, secret, payload)
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 1
        print("\n" + publish_badge.format_publish_output(result))

    return 0


def _load_task_prompts(prompts_json_arg: str, csv_path: Optional[Path]) -> Dict[str, str]:
    """Load task ID -> prompt definitions from --prompts-json or a sibling prompts.json."""
    target: Optional[Path] = Path(prompts_json_arg).resolve() if prompts_json_arg else None
    if target is None and csv_path is not None:
        sibling = csv_path.parent / "prompts.json"
        if sibling.is_file():
            target = sibling
    if target is None or not target.is_file():
        return {}
    try:
        data = json.loads(_read_text_safe(target))
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(k).strip(): str(v).strip()
        for k, v in data.items()
        if str(k).strip() and isinstance(v, str) and v.strip()
    }


def cmd_report(args: argparse.Namespace) -> int:
    csv_path = Path(args.csv).resolve() if args.csv else None
    if csv_path and not csv_path.is_file():
        print(f"[ERROR] CSV not found: {csv_path}", file=sys.stderr)
        return 1
    if csv_path:
        try:
            csv_mode = read_eval_mode(csv_path)
        except (OSError, csv.Error, ValueError) as exc:
            print(f"[ERROR] Invalid results CSV: {exc}", file=sys.stderr)
            return 1
        if csv_mode == "quick":
            print("[ERROR] Full report scoring and badges cannot consume Quick Evaluation results.", file=sys.stderr)
            return 1
        issue = full_evidence_issue(csv_path)
        if issue:
            print(f"[ERROR] {issue}", file=sys.stderr)
            return 1

    lint_data = json.loads(_read_text_safe(Path(args.lint_json))) if args.lint_json else None
    trigger_data = json.loads(_read_text_safe(Path(args.trigger_json))) if args.trigger_json else None
    task_prompts = _load_task_prompts(getattr(args, "prompts_json", ""), csv_path)
    summary = _summarize_csv(csv_path) if csv_path else None
    cur_prov = _extract_csv_provenance(csv_path) if csv_path else {
        "actual_models": [], "harnesses": [], "models_by_cell": {}, "harnesses_by_cell": {}
    }
    candidate_sha = _file_sha256((args.skill_md or args.candidate_skill or "").strip())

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
    prov_parts: List[str] = []
    if cur_prov["actual_models"]:
        prov_parts.append(f"models=`{', '.join(cur_prov['actual_models'])}`")
    if cur_prov["harnesses"]:
        prov_parts.append(f"harness=`{', '.join(cur_prov['harnesses'])}`")
    if candidate_sha != "-":
        prov_parts.append(f"skill_sha256=`{candidate_sha[:12]}...`")
    if prov_parts:
        lines.append(f"- **Provenance**: {' | '.join(prov_parts)}")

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
        ])
        task_ids = sorted({task for (_, task) in tiers_tasks})
        if any(tid in task_prompts for tid in task_ids):
            lines.extend(["", "### Task Definitions", ""])
            for tid in task_ids:
                desc = task_prompts.get(tid, "(definition not provided)")
                lines.append(f"- **{tid}**: {desc}")
        lines.extend([
            "",
            "## 1. Per-Condition Metrics (Median with Min-Max)",
            "",
            "| Tier | Task | Cond | Pass (c/k) | pass@k | pass^k (p̂^k) | Total Tokens (Uncached+Out) | Output Tokens | Wall Time | Tool Calls | ETPS (Tokens/Success) |",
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
        lines.append("")
        lines.append("_Note: `pass^k (p̂^k)` uses the plug-in estimator `(c/k)^k` (e.g., 2/3 -> 30%), unlike τ-bench's combinatorial `C(c,k)/C(n,k)`._")

        lines.extend([
            "",
            "## 2. On vs. Off Token-ROI & Quota Impact",
            "",
            "| Tier | Task | Pass Rate (Off -> On) | Hake Gain (g) | Total Tokens Delta | Pass-Only Tokens Delta | Output Tokens Delta | ETPS Delta | Quota Stretch | Wall Time Delta | Note |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
        ])
        diag_notes: List[str] = []
        pass_diffs: List[float] = []
        tok_diffs: List[float] = []
        dur_diffs: List[float] = []

        for tier, task in tiers_tasks:
            off = summary.get((tier, task, "Off"))
            on = summary.get((tier, task, "On"))
            if not (off and on):
                continue
            pass_diffs.append((on["pass_rate"] - off["pass_rate"]) * 100.0)
            use_pass_only = (off["pass_tot_med"] is not None) and (on["pass_tot_med"] is not None)
            tok_diffs.append((on["pass_tot_med"] - off["pass_tot_med"]) if use_pass_only else (on["tot_med"] - off["tot_med"]))
            dur_diffs.append((on["pass_dur_med"] - off["pass_dur_med"]) if use_pass_only else (on["dur_med"] - off["dur_med"]))

            pass_tok_delta = _pct_delta(on["pass_tot_med"], off["pass_tot_med"])
            if off["etps"] is not None and on["etps"] is not None and on["etps"] > 0:
                stretch_str = f"{off['etps'] / on['etps']:.1f}x"
            elif off["passes"] == 0 and on["passes"] > 0:
                stretch_str = "Unlocked (0->Pass)"
            else:
                stretch_str = "N/A"

            note = ""
            if off["pass_rate"] == 0.0 and on["pass_rate"] == 0.0:
                note = "Task Validity Alert (0% -> 0%)"
                diag_notes.append(
                    f"- [WARN] Task Validity Alert: `{tier}/{task}` has 0% pass in both arms (check task prompt, verifier, or environment)."
                )
            elif on["pass_rate"] < off["pass_rate"]:
                note = "Pass Rate regressed"
                diag_notes.append(
                    f"- [WARN] `{tier}/{task}` Pass Rate regressed with Skill On ({off['pass_rate']*100:.0f}% -> {on['pass_rate']*100:.0f}%)."
                )
            elif off["pass_rate"] == 1.0 and on["pass_rate"] == 1.0:
                note = "Regression-Only Cell (100% -> 100%)"
                t_chg = abs(on["tot_med"] - off["tot_med"]) / off["tot_med"] if off["tot_med"] > 0 else 0.0
                d_chg = abs(on["dur_med"] - off["dur_med"]) / off["dur_med"] if off["dur_med"] > 0 else 0.0
                if t_chg < 0.05 and d_chg < 0.05:
                    diag_notes.append(
                        f"- [INFO] `{tier}/{task}` is a Regression-Only Cell (100% -> 100% with <5% token/time delta; non-discriminating for capability)."
                    )
            elif off["pass_rate"] < 1.0 and on["pass_rate"] == 1.0:
                note = "Reliability lift (Off had retry waste; Pass-Only & ETPS show true quota savings)"
            elif on["pass_rate"] > off["pass_rate"]:
                note = "Partial reliability lift"

            if min(off["k"], on["k"]) < 5 and (0.0 < off["pass_rate"] < 1.0 or 0.0 < on["pass_rate"] < 1.0):
                diag_notes.append(f"- [WARN] `{tier}/{task}` has small sample size (k={min(off['k'], on['k'])}) with partial pass rate; increase to k=5-10 for statistical power.")

            for cond_label, arm in (("Off", off), ("On", on)):
                if arm["k"] >= 3 and arm["dur_med"] > 0 and arm.get("dur_max", 0.0) >= 60.0 and arm["dur_max"] > 3.0 * arm["dur_med"]:
                    diag_notes.append(
                        f"- [WARN] Latency outlier in `{tier}/{task}` ({cond_label}): max={arm['dur_max']:.1f}s vs median={arm['dur_med']:.1f}s (>3x median; check for stalled run/timeout)."
                    )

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

        if len(pass_diffs) >= 2:
            p_ci = _paired_diff_ci(pass_diffs)
            t_ci = _paired_diff_ci(tok_diffs)
            d_ci = _paired_diff_ci(dur_diffs)
            if p_ci and t_ci and d_ci:
                lines.extend([
                    "",
                    f"### Paired Difference Summary (Miller, 2024 — n={int(p_ci['n'])} cells, 95% t-CI)",
                    "",
                    "| Metric (On - Off) | Mean Delta | 95% CI |",
                    "| :--- | :---: | :---: |",
                    f"| Pass Rate (pp) | {p_ci['mean']:+.1f} pp | [{p_ci['ci_low']:+.1f}, {p_ci['ci_high']:+.1f}] pp |",
                    f"| Tokens/Run (Pass-Only fallback Total) | {t_ci['mean']:+,.0f} | [{t_ci['ci_low']:+,.0f}, {t_ci['ci_high']:+,.0f}] |",
                    f"| Wall Time (s) | {d_ci['mean']:+.1f}s | [{d_ci['ci_low']:+.1f}s, {d_ci['ci_high']:+.1f}s] |",
                ])

        tier_order_list = [t.strip() for t in args.tier_order.split(",") if t.strip()] if args.tier_order else None
        tier_save_rows = _find_tier_save_pairs(summary, tier_order=tier_order_list)
        if tier_save_rows:
            lines.extend([
                "",
                "## 2b. Model Downgrade Savings (Higher-Tier Off -> Lower-Tier On)",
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
            base_prov = _extract_csv_provenance(base_path)
            lines.extend(["", f"## 3. Ratchet Regression Gate vs `{base_path.name}`", ""])
            gate_msgs: List[str] = []
            baseline_pass_improved = False
            baseline_tok_improved = False

            if base_prov["harnesses"] and cur_prov["harnesses"] and base_prov["harnesses"] != cur_prov["harnesses"]:
                gate_msgs.append(
                    f"- [WARN] Provenance Drift (Harness): baseline={','.join(base_prov['harnesses'])} "
                    f"vs current={','.join(cur_prov['harnesses'])} (harness changed; results may not be strictly comparable)."
                )

            for (tier, task, cond), cur in sorted(summary.items()):
                if cond != "On":
                    continue
                prev = base.get((tier, task, cond))
                if not prev:
                    continue

                b_models = sorted(base_prov["models_by_cell"].get((tier, task, cond), set()))
                c_models = sorted(cur_prov["models_by_cell"].get((tier, task, cond), set()))
                if b_models and c_models and b_models != c_models:
                    gate_msgs.append(
                        f"- [WARN] Provenance Drift (ActualModel): `{tier}/{task}` baseline={','.join(b_models)} "
                        f"vs current={','.join(c_models)} (base model changed; comparison may reflect model drift)."
                    )

                prev_etps = prev["etps"]
                cur_etps = cur["etps"]
                if cur["pass_rate"] > prev["pass_rate"]:
                    baseline_pass_improved = True
                if prev_etps is None and cur_etps is not None:
                    baseline_tok_improved = True
                elif prev_etps is not None and cur_etps is not None and prev_etps > 0:
                    if (prev_etps - cur_etps) / prev_etps >= 0.05:
                        baseline_tok_improved = True
                elif prev_etps is None and cur_etps is None and prev["tot_med"] > 0:
                    if (prev["tot_med"] - cur["tot_med"]) / prev["tot_med"] >= 0.05:
                        baseline_tok_improved = True

                if cur["pass_rate"] < prev["pass_rate"]:
                    gate_failed = True
                    gate_msgs.append(
                        f"- [FAIL] `{tier}/{task}` Pass Rate regressed: {prev['pass_rate']*100:.0f}% -> {cur['pass_rate']*100:.0f}%"
                    )
                elif prev_etps is None and cur_etps is not None:
                    gate_msgs.append(
                        f"- [PASS] `{tier}/{task}` Pass Rate {prev['pass_rate']*100:.0f}% -> {cur['pass_rate']*100:.0f}%, "
                        f"ETPS Unlocked (Inf -> {cur_etps:,.0f})"
                    )
                elif prev_etps is not None and cur_etps is not None and prev_etps > 0:
                    etps_delta = _pct_delta(cur_etps, prev_etps)
                    if (cur_etps - prev_etps) / prev_etps > args.max_token_regression:
                        gate_failed = True
                        gate_msgs.append(
                            f"- [FAIL] `{tier}/{task}` ETPS regressed beyond {args.max_token_regression*100:.0f}%: "
                            f"{prev_etps:,.0f} -> {cur_etps:,.0f} ({etps_delta})"
                        )
                    else:
                        gate_msgs.append(
                            f"- [PASS] `{tier}/{task}` Pass Rate {cur['pass_rate']*100:.0f}%, ETPS {etps_delta}"
                        )
                else:
                    tok_delta = _pct_delta(cur["tot_med"], prev["tot_med"])
                    if prev["tot_med"] > 0 and (cur["tot_med"] - prev["tot_med"]) / prev["tot_med"] > args.max_token_regression:
                        gate_failed = True
                        gate_msgs.append(
                            f"- [FAIL] `{tier}/{task}` Total Tokens (0 pass) regressed beyond {args.max_token_regression*100:.0f}%: "
                            f"{prev['tot_med']:.0f} -> {cur['tot_med']:.0f} ({tok_delta})"
                        )
                    else:
                        gate_msgs.append(
                            f"- [PASS] `{tier}/{task}` Pass Rate {cur['pass_rate']*100:.0f}%, Total Tokens {tok_delta}"
                        )

            if old_bytes is not None and new_bytes is not None and old_bytes > 0:
                growth = (new_bytes - old_bytes) / old_bytes
                if (not baseline_pass_improved) and (not baseline_tok_improved) and new_bytes > old_bytes:
                    gate_failed = True
                    gate_msgs.append(
                        f"- [FAIL] Size Ratchet (Tie-Goes-To-Shorter): SKILL.md grew {old_bytes} -> {new_bytes} bytes (+{growth*100:.1f}%) with no pass-rate or >=5% ETPS win."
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
            actual_models=",".join(cur_prov["actual_models"]) or "-",
            harness=",".join(cur_prov["harnesses"]) or "-",
            skill_sha256=candidate_sha,
        )

    md = "\n".join(lines) + "\n"
    if args.out:
        out_path = Path(args.out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
        print(f"Wrote report: {out_path}")
    else:
        print(md)

    badge_rc = _handle_badge_outputs(args, csv_path)
    if badge_rc is not None and badge_rc != 0:
        return badge_rc

    return 1 if gate_failed else 0


def _parse_quick_row(row: Dict[str, str]) -> Dict[str, Any]:
    """Normalize a single CSV row for Quick Evaluation."""
    pf_raw = str(row.get("PassFail", "")).strip().lower()
    if pf_raw == "pass":
        pf: Optional[bool] = True
    elif pf_raw == "fail":
        pf = False
    else:
        pf = None

    def _int_val(key: str) -> int:
        try:
            return int(float(row.get(key) or 0))
        except (ValueError, TypeError):
            return 0

    def _float_val(key: str) -> float:
        try:
            return float(row.get(key) or 0.0)
        except (ValueError, TypeError):
            return 0.0

    uncached = _int_val("UncachedInputTokens")
    output = _int_val("OutputTokens")
    cache_read = _int_val("CacheReadTokens")
    tot = _int_val("TotalUncachedPlusOutput")
    if tot <= 0 and (uncached > 0 or output > 0):
        tot = uncached + output

    return {
        "run_id": row.get("RunID", ""),
        "tier": row.get("Tier", ""),
        "actual_model": row.get("ActualModel", "") or row.get("Tier", "") or "selected model",
        "task": row.get("Task", "") or "T1",
        "condition": row.get("Condition", ""),
        "passed": pf,
        "uncached_input": uncached,
        "output": output,
        "cache_read": cache_read,
        "total_uncached_plus_output": tot,
        "wall_time_sec": _float_val("WallTimeSec"),
    }


def compute_quick_score(
    off: Optional[Dict[str, Any]],
    on: Optional[Dict[str, Any]],
    noise_threshold: float = 5.0,
    quality_verdict: str = "equivalent",
    invalid_comparison: str = "",
) -> Dict[str, Any]:
    """Compute Quick Evaluation 0-2 score (or Inconclusive) from 1 Off and 1 On run."""
    reasons: List[str] = []
    if invalid_comparison:
        reasons.append(f"Valid Off/On comparison could not be performed: {invalid_comparison}")
    if off is None or on is None:
        reasons.append("Both Skill Off and Skill On runs are required for a Quick Evaluation.")
    if off is not None and off["passed"] is None:
        reasons.append("Skill Off task outcome could not be verified (PassFail is Unknown/unverified).")
    if on is not None and on["passed"] is None:
        reasons.append("Skill On task outcome could not be verified (PassFail is Unknown/unverified).")
    if quality_verdict == "unverified":
        reasons.append("Task quality could not be independently verified.")
    if off is not None and on is not None:
        if off["passed"] is False and on["passed"] is False:
            reasons.append("Both Skill Off and Skill On failed the task.")
        if off["total_uncached_plus_output"] <= 0 or on["total_uncached_plus_output"] <= 0:
            reasons.append("Token accounting is incomplete (Uncached Input + Output is missing or zero).")

    token_change_pct: Optional[float] = None
    if off and on and off["total_uncached_plus_output"] > 0 and on["total_uncached_plus_output"] > 0:
        token_change_pct = (
            (on["total_uncached_plus_output"] - off["total_uncached_plus_output"])
            / float(off["total_uncached_plus_output"])
            * 100.0
        )

    if reasons:
        return {
            "overall": "INCONCLUSIVE",
            "score": None,
            "score_label": "Inconclusive",
            "token_change_pct": token_change_pct,
            "assessment": " ".join(reasons),
            "observations": [
                "No numerical score was assigned because the comparison is inconclusive.",
            ],
        }

    assert off is not None and on is not None and token_change_pct is not None
    off_pass = bool(off["passed"])
    on_pass = bool(on["passed"])
    observations: List[str] = []

    if off_pass and not on_pass:
        score = 0
        overall = "REGRESSION"
        assessment = "Skill On failed the task while Skill Off succeeded."
        observations.append("The Skill did not improve task success and introduced a failure.")
    elif quality_verdict == "regressed":
        score = 0
        overall = "REGRESSION"
        assessment = "Skill On produced a verified quality regression compared to Skill Off."
        observations.append("Verified output quality regressed under Skill On.")
    elif not off_pass and on_pass:
        score = 2
        overall = "IMPROVED"
        if token_change_pct > noise_threshold:
            assessment = (
                f"Skill On succeeded where Skill Off failed, though it used {token_change_pct:+.1f}% "
                "more uncached input and output tokens."
            )
            observations.append("The Skill improved task completion but required additional tokens.")
        else:
            assessment = "Skill On succeeded where Skill Off failed."
            observations.append("The Skill enabled task completion on this task.")
    elif off_pass and on_pass and quality_verdict == "improved":
        score = 2
        overall = "IMPROVED"
        if token_change_pct > noise_threshold:
            assessment = (
                f"Skill On delivered a verified quality improvement, trading off {token_change_pct:+.1f}% "
                "more uncached input and output tokens."
            )
            observations.append("The Skill improved task quality but required additional tokens.")
        else:
            assessment = "Skill On delivered a verified quality improvement without increasing token cost."
            observations.append("Verified output quality improved under Skill On.")
    elif off_pass and on_pass and token_change_pct <= -noise_threshold:
        score = 2
        overall = "IMPROVED"
        assessment = (
            "The Skill completed the same task successfully while reducing "
            "uncached input and output tokens."
        )
        observations.append(
            f"Uncached input + output tokens decreased by {-token_change_pct:.1f}% "
            f"(exceeding the {noise_threshold:.1f}% noise threshold)."
        )
    elif off_pass and on_pass and token_change_pct >= noise_threshold:
        score = 0
        overall = "REGRESSION"
        assessment = (
            f"Both conditions succeeded, but Skill On consumed {token_change_pct:+.1f}% more "
            "uncached input and output tokens without a verified quality improvement."
        )
        observations.append(f"The Skill increased token consumption by {token_change_pct:.1f}%.")
    else:
        score = 1
        overall = "NO CLEAR IMPROVEMENT"
        assessment = (
            f"Both conditions succeeded and token usage differed by {token_change_pct:+.1f}%, "
            f"within the ±{noise_threshold:.1f}% noise threshold."
        )
        observations.append("The Off and On results are equivalent in this test.")

    return {
        "overall": overall,
        "score": score,
        "score_label": f"{score}/2",
        "token_change_pct": token_change_pct,
        "assessment": assessment,
        "observations": observations[:2],
    }


def cmd_quick_report(args: argparse.Namespace) -> int:
    csv_path = Path(args.csv).resolve()
    if not csv_path.is_file():
        print(f"[ERROR] CSV not found: {csv_path}", file=sys.stderr)
        return 1

    with csv_path.open("r", encoding="utf-8", newline="") as f:
        raw_rows = list(csv.DictReader(f))

    try:
        csv_mode = read_eval_mode(csv_path)
    except (OSError, csv.Error, ValueError) as exc:
        print(f"[ERROR] Invalid results CSV: {exc}", file=sys.stderr)
        return 1
    if csv_mode and csv_mode != "quick":
        print(f"[ERROR] quick-report requires a Quick Evaluation CSV (found mode '{csv_mode}').", file=sys.stderr)
        return 1
    if len(raw_rows) != 2:
        print(f"[ERROR] quick-report requires exactly 2 rows (one Off and one On); found {len(raw_rows)}.", file=sys.stderr)
        return 1
    conditions = [str(row.get("Condition", "")).strip().lower() for row in raw_rows]
    if sorted(conditions) != ["off", "on"]:
        print("[ERROR] quick-report requires exactly one Off row and one On row.", file=sys.stderr)
        return 1
    off_identity = next(row for row in raw_rows if str(row.get("Condition", "")).strip().lower() == "off")
    on_identity = next(row for row in raw_rows if str(row.get("Condition", "")).strip().lower() == "on")
    missing_model = [row for row in raw_rows if not (row.get("ActualModel") or "").strip()]
    if missing_model:
        message = "[ERROR] ActualModel is missing. The Off/On model match cannot be verified."
        if any(row.get("Harness") == "codex" for row in missing_model):
            message += " Set each affected run's LogPath to its native Codex rollout JSONL and rerun collect."
        print(message, file=sys.stderr)
        return 1
    for key in ("Tier", "ActualModel", "Task", "Rep"):
        off_value = str(off_identity.get(key, "")).strip().lower()
        on_value = str(on_identity.get(key, "")).strip().lower()
        if off_value != on_value:
            print(f"[ERROR] Off and On rows do not match on {key}: '{off_value}' vs '{on_value}'.", file=sys.stderr)
            return 1

    off_row: Optional[Dict[str, Any]] = None
    on_row: Optional[Dict[str, Any]] = None
    for r in raw_rows:
        cond = str(r.get("Condition", "")).strip().lower()
        if cond == "off" and off_row is None:
            off_row = _parse_quick_row(r)
        elif cond == "on" and on_row is None:
            on_row = _parse_quick_row(r)

    lint_data = json.loads(_read_text_safe(Path(args.lint_json))) if args.lint_json else None
    task_prompts = _load_task_prompts(getattr(args, "prompts_json", ""), csv_path)
    task_id = str(off_identity.get("Task", "")).strip()
    quick = compute_quick_score(
        off=off_row,
        on=on_row,
        noise_threshold=args.noise_threshold,
        quality_verdict=args.quality_verdict,
        invalid_comparison=args.invalid_comparison,
    )

    def _pf_str(r: Optional[Dict[str, Any]]) -> str:
        if r is None or r["passed"] is None:
            return "UNVERIFIED"
        return "PASS" if r["passed"] else "FAIL"

    def _int_str(r: Optional[Dict[str, Any]], key: str) -> str:
        if r is None:
            return "-"
        return f"{r[key]:,}"

    def _time_str(r: Optional[Dict[str, Any]]) -> str:
        if r is None:
            return "-"
        return f"{r['wall_time_sec']:.0f}s"

    model_label = (on_row or off_row or {}).get("actual_model") or "selected model"
    token_change_str = (
        f"{quick['token_change_pct']:+.1f}%" if quick["token_change_pct"] is not None else "N/A"
    )

    lines: List[str] = [
        "# skill-eval Quick Result",
        "",
        f"**Overall: {quick['overall']}**",
        "",
    ]

    if lint_data is not None:
        lint_status = lint_data.get("status", "UNKNOWN")
        lint_fails = len(lint_data.get("fails") or [])
        lint_warns = len(lint_data.get("warns") or [])
        lines.extend([
            f"**Static Audit:** {lint_status} (fails: {lint_fails}, warns: {lint_warns})",
            "",
        ])

    lines.extend([
        "| Metric | Skill Off | Skill On |",
        "| :--- | :---: | :---: |",
        f"| Task Success | {_pf_str(off_row)} | {_pf_str(on_row)} |",
        f"| Uncached Input | {_int_str(off_row, 'uncached_input')} | {_int_str(on_row, 'uncached_input')} |",
        f"| Output | {_int_str(off_row, 'output')} | {_int_str(on_row, 'output')} |",
        f"| Cache Read (excluded) | {_int_str(off_row, 'cache_read')} | {_int_str(on_row, 'cache_read')} |",
        f"| Uncached + Output | {_int_str(off_row, 'total_uncached_plus_output')} | {_int_str(on_row, 'total_uncached_plus_output')} |",
        f"| Execution Time | {_time_str(off_row)} | {_time_str(on_row)} |",
        "",
        f"**Quick Score: {quick['score_label']}**",
        "",
        f"**Token Change: {token_change_str}**",
        "",
        "**Assessment:**",
        "",
        quick["assessment"],
    ])

    if quick["observations"]:
        lines.extend(["", "**Observations:**", ""])
        for obs in quick["observations"]:
            lines.append(f"- {obs}")

    scope_lines = [
        "",
        "**Evaluation Scope:**",
        "",
        "- Mode: Quick",
        f"- Model: {model_label}",
    ]
    if task_id in task_prompts:
        scope_lines.append(f"- Task ({task_id}): {task_prompts[task_id]}")
    scope_lines.extend([
        "- Tasks: 1",
        f"- Runs: {len(raw_rows)}",
        "- Repetitions: 1",
        "- Evidence: Single-task A/B comparison",
        "",
        "**Limitation:**",
        "",
        "This result demonstrates performance on the tested task only. It does not establish cross-task reliability, trigger-routing accuracy, or cross-model generalizability, and token changes do not directly represent equivalent financial savings.",
    ])
    lines.extend(scope_lines)

    md = "\n".join(lines) + "\n"
    if args.out:
        out_path = Path(args.out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
        print(f"Wrote quick report: {out_path}")
    else:
        print(md)

    if args.out_json or args.json:
        payload = {
            "mode": "quick",
            "overall": quick["overall"],
            "quick_score": quick["score"],
            "score_label": quick["score_label"],
            "token_change_pct": quick["token_change_pct"],
            "noise_threshold_pct": args.noise_threshold,
            "off": off_row,
            "on": on_row,
            "assessment": quick["assessment"],
            "observations": quick["observations"],
        }
        if args.out_json:
            jpath = Path(args.out_json).resolve()
            jpath.parent.mkdir(parents=True, exist_ok=True)
            jpath.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Score triggers, collect multi-harness logs, and generate Token-ROI reports.")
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
    p_col.add_argument("--verifier-cmd", default="", help="Verifier command template using {task} (original case), {task_lower}, {work_dir} (POSIX slashes), {work_dir_native}, and {run_id}")
    p_col.add_argument("--reverify", action="store_true", help="Re-run verifier even when PassFail is already set in manifest")
    p_col.add_argument("--verifier-timeout", type=float, default=120.0, help="Maximum seconds per verifier command (default: 120)")
    p_col.add_argument("--out-diagnostics", default="", help="Optional path to write semantic optimizer_feedback.json")
    p_col.set_defaults(func=cmd_collect)

    p_qrep = sub.add_parser("quick-report", help="Generate concise 0-2 Quick Evaluation report from 1 Off + 1 On run")
    p_qrep.add_argument("--csv", required=True, help="Path to results.csv (1 Off + 1 On run)")
    p_qrep.add_argument("--lint-json", default="", help="Optional Layer 1 validate_skill.py --json output")
    p_qrep.add_argument("--prompts-json", default="", help="Optional prompts.json defining task IDs (auto-loads sibling prompts.json if present)")
    p_qrep.add_argument("--out", default="", help="Optional output Markdown report path (e.g. quick_report.md)")
    p_qrep.add_argument("--out-json", default="", help="Optional output JSON summary path")
    p_qrep.add_argument("--json", action="store_true", help="Print JSON summary to stdout")
    p_qrep.add_argument("--noise-threshold", type=float, default=5.0, help="Noise threshold percentage for token change (default: 5.0)")
    p_qrep.add_argument("--quality-verdict", default="equivalent", choices=["equivalent", "improved", "regressed", "unverified"], help="Verified task quality comparison beyond Pass/Fail (default: equivalent)")
    p_qrep.add_argument("--invalid-comparison", default="", help="Reason if a valid Off/On comparison could not be performed (forces Inconclusive)")
    p_qrep.set_defaults(func=cmd_quick_report)

    p_rep = sub.add_parser("report", help="Generate 10-point scored Token-ROI report and optional Read-Only Regression Gate")
    p_rep.add_argument("--csv", default="", help="Path to results.csv (Layer 3)")
    p_rep.add_argument("--lint-json", default="", help="Optional Layer 1 validate_skill.py --json output")
    p_rep.add_argument("--trigger-json", default="", help="Optional Layer 2 score-triggers --out JSON")
    p_rep.add_argument("--prompts-json", default="", help="Optional prompts.json defining task IDs (auto-loads sibling prompts.json if present)")
    p_rep.add_argument("--out", default="", help="Optional output Markdown report path")
    p_rep.add_argument("--baseline", default="", help="Optional baseline results.csv for Ratchet gate")
    p_rep.add_argument("--max-token-regression", type=float, default=0.20, help="Max allowed token increase ratio (default: 0.20)")
    p_rep.add_argument("--baseline-skill", default="", help="Optional baseline SKILL.md or dir for Size Ratchet")
    p_rep.add_argument("--candidate-skill", default="", help="Optional candidate SKILL.md or dir for Size Ratchet")
    p_rep.add_argument("--max-skill-growth", type=float, default=0.10, help="Max SKILL.md byte growth without Pass Rate lift (default: 0.10)")
    p_rep.add_argument("--history-tsv", default="", help="Optional history.tsv path to append run record")
    p_rep.add_argument("--tier-order", default="", help="Optional comma-separated tier order from lowest to highest capability (e.g. haiku,sonnet,opus)")
    p_rep.add_argument("--badge-json", default="", help="Optional output path for zero-backend static Shields.io Endpoint JSON")
    p_rep.add_argument("--publish", action="store_true", help="Publish immutable report to a self-hosted Worker (SKILL_EVAL_PUBLISH_URL + SKILL_EVAL_PUBLISH_SECRET)")
    p_rep.add_argument("--publish-url", default="", help="Optional Worker base URL override (defaults to SKILL_EVAL_PUBLISH_URL)")
    p_rep.add_argument("--repo", default="", help="GitHub owner/repo slug (required for --publish; optional for --badge-json Markdown)")
    p_rep.add_argument("--skill-name", default="", help="Optional skill name override for badge/report metadata")
    p_rep.add_argument("--skill-md", default="", help="Path to SKILL.md or skill directory (falls back to --candidate-skill)")
    p_rep.add_argument("--badge-tier", default="", help="Optional Tier filter (e.g. flash_lite, pro) for badge metrics")
    p_rep.add_argument("--badge-style", default="", choices=["", "flat", "flat-square", "for-the-badge", "plastic"], help="Optional Shields.io style")
    p_rep.add_argument("--badge-branch", default="main", help="Git branch for static GitHub Raw badge URL hint (default: main)")
    p_rep.set_defaults(func=cmd_report)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
