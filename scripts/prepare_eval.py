#!/usr/bin/env python3
"""
Layer 2 & Layer 3 Evaluation Preparation Helper for skill-eval.

Subcommands:
  init-runs       Create isolated runs/rXX workdirs, clean skill snapshot & eval_manifest.json
  split-triggers  Stratified 60/40 train/test split of a trigger evaluation JSON dataset
  build-triggers  Build shuffled routing prompts with nearest neighbor skills as distractors
  blind-pair      Create path-redacted, randomized A/B blind judging bundles

Zero external dependencies (Python 3.8+ standard library only).
"""

import argparse
import json
import random
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple


SNAPSHOT_IGNORE_PATTERNS = (
    "evals", "tests", "test", "self_eval", "triggers",
    "triggers.json", "test-prompts.json", "trigger-tests.json",
    "*results*.csv", "*report*.md", "eval_manifest.json",
    ".git", "__pycache__", ".venv", "node_modules",
)

TRACE_EXCLUDE_FILES = {
    "transcript.md", "transcript.jsonl", "timing.json", "metrics.json", "grading.json",
}

TEXT_REDACT_EXTS = {
    ".md", ".txt", ".json", ".csv", ".tsv", ".py", ".sh", ".ps1",
    ".yaml", ".yml", ".toml", ".html", ".xml", ".log",
}

TOKEN_RE = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fff]")


def _read_text_safe(path: Path) -> str:
    """Read UTF-8, UTF-8 BOM, or Windows PowerShell UTF-16 BOM text files safely."""
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig", errors="replace")


def _parse_name_desc(skill_md: Path) -> Tuple[str, str]:
    """Extract name and description from a SKILL.md frontmatter."""
    if not skill_md.is_file():
        return "", ""
    lines = _read_text_safe(skill_md).splitlines()
    if not lines or lines[0].strip() != "---":
        return "", ""
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return "", ""

    data: Dict[str, str] = {}
    i = 1
    while i < end_idx:
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or line.startswith((" ", "\t")) or ":" not in line:
            i += 1
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if v in {">", ">-", "|", "|-"}:
            block: List[str] = []
            i += 1
            while i < end_idx and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
                block.append(lines[i].strip())
                i += 1
            joiner = " " if v.startswith(">") else "\n"
            data[k] = joiner.join(b for b in block if b).strip()
            continue
        if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
            v = v[1:-1]
        data[k] = v
        i += 1
    return data.get("name", "").strip(), data.get("description", "").strip()


def _load_prompts(prompts_json: str) -> Dict[str, str]:
    if not prompts_json:
        return {}
    p = Path(prompts_json).resolve()
    if not p.is_file():
        print(f"[WARN] Prompts JSON not found: {p}", file=sys.stderr)
        return {}
    raw = json.loads(_read_text_safe(p))
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items()}
    if isinstance(raw, list):
        out: Dict[str, str] = {}
        for item in raw:
            if isinstance(item, dict) and "id" in item and "prompt" in item:
                out[str(item["id"])] = str(item["prompt"])
        return out
    return {}


def _build_executor_prompt(
    cond: str,
    task_id: str,
    task_prompt: str,
    work_dir: str,
    skill_path: str,
    skill_name: str,
) -> str:
    unattended = (
        "No human user is available during this benchmark run. Do not pause for confirmation; "
        "document any necessary safe assumption and complete the task."
    )
    isolation = (
        f"Restrict all reads and writes to `{work_dir}`"
        + (f" and `{skill_path}`." if cond.lower() == "on" and skill_path else ".")
        + " Do NOT list or read parent `runs/` directories, sibling run directories, or verifier scripts."
    )
    body_task = task_prompt or f"<TASK_PROMPT for {task_id}>"
    if cond.lower() == "on":
        s_ref = skill_path or "<TARGET_SKILL_DIR>"
        return (
            f"Before starting, read `{s_ref}/SKILL.md` completely and follow its workflow strictly "
            f"(read its `references/` or run its `scripts/` as instructed).\n"
            f"Task ({task_id}): {body_task}\n"
            f"WorkDir: `{work_dir}`\n"
            f"Rules: {isolation} {unattended}"
        )
    s_label = skill_name or "the target skill"
    return (
        f"Complete this task WITHOUT loading, reading, or invoking `{s_label}` or any external skill directories.\n"
        f"Task ({task_id}): {body_task}\n"
        f"WorkDir: `{work_dir}`\n"
        f"Rules: {isolation} {unattended}"
    )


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

    snapshot_dir_str = ""
    skill_name = ""
    skill_md_bytes = 0
    skill_md_lines = 0
    if args.skill_dir:
        src_skill = Path(args.skill_dir).resolve()
        if not src_skill.is_dir():
            print(f"[ERROR] Skill directory not found: {src_skill}", file=sys.stderr)
            return 1
        snap_root = out_dir / "skill_snapshot"
        if snap_root.exists():
            shutil.rmtree(snap_root)
        snap_dest = snap_root / src_skill.name
        shutil.copytree(
            src_skill,
            snap_dest,
            ignore=shutil.ignore_patterns(*SNAPSHOT_IGNORE_PATTERNS),
        )
        snapshot_dir_str = str(snap_dest)
        s_md = snap_dest / "SKILL.md"
        if s_md.is_file():
            raw_md = _read_text_safe(s_md)
            skill_md_bytes = len(raw_md.encode("utf-8"))
            skill_md_lines = len(raw_md.splitlines())
            parsed_name, _ = _parse_name_desc(s_md)
            skill_name = parsed_name or src_skill.name

    prompts_map = _load_prompts(args.prompts_json)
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
                    exec_prompt = _build_executor_prompt(
                        cond=cond,
                        task_id=task,
                        task_prompt=prompts_map.get(task, ""),
                        work_dir=str(dest),
                        skill_path=snapshot_dir_str,
                        skill_name=skill_name,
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
                        "ExecutorPrompt": exec_prompt,
                    })

    manifest: Dict[str, Any] = {
        "template_dir": str(template_dir),
        "runs_dir": str(runs_dir),
        "verifier_cmd": args.verifier_cmd or "",
        "skill_snapshot_dir": snapshot_dir_str,
        "skill_name": skill_name,
        "skill_md_bytes": skill_md_bytes,
        "skill_md_lines": skill_md_lines,
        "runs": entries,
    }
    manifest_path = out_dir / "eval_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Created {len(entries)} isolated run directories under {runs_dir}")
    if snapshot_dir_str:
        print(f"Created clean skill snapshot: {snapshot_dir_str}")
    print(f"Wrote manifest: {manifest_path}")
    return 0


def cmd_split_triggers(args: argparse.Namespace) -> int:
    src = Path(args.triggers_json).resolve()
    out_dir = Path(args.out_dir).resolve()
    if not src.is_file():
        print(f"[ERROR] Triggers JSON not found: {src}", file=sys.stderr)
        return 1

    items = json.loads(_read_text_safe(src))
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


def _tokenize(text: str) -> Set[str]:
    return set(TOKEN_RE.findall(text.lower()))


def cmd_build_triggers(args: argparse.Namespace) -> int:
    triggers_path = Path(args.triggers).resolve()
    skill_dir = Path(args.skill_dir).resolve()
    neighbors_root = Path(args.neighbors_root).expanduser().resolve()
    out_dir = Path(args.out_dir).resolve()

    if not triggers_path.is_file():
        print(f"[ERROR] Triggers file not found: {triggers_path}", file=sys.stderr)
        return 1
    target_md = skill_dir / "SKILL.md"
    if not target_md.is_file():
        print(f"[ERROR] SKILL.md not found in {skill_dir}", file=sys.stderr)
        return 1

    target_name, target_desc = _parse_name_desc(target_md)
    target_name = target_name or skill_dir.name
    queries = json.loads(_read_text_safe(triggers_path))
    if not isinstance(queries, list) or not queries:
        print("[ERROR] Triggers JSON must be a non-empty JSON array.", file=sys.stderr)
        return 1

    query_corpus = " ".join(str(q.get("prompt", "")) for q in queries)
    target_tokens = _tokenize(f"{target_desc} {query_corpus}")

    candidates: List[Tuple[float, Dict[str, str]]] = []
    if neighbors_root.is_dir():
        for child in sorted(neighbors_root.iterdir(), key=lambda p: p.name.lower()):
            if child.name.startswith(".") or not child.is_dir():
                continue
            if child.resolve() == skill_dir:
                continue
            n_md = child / "SKILL.md"
            if not n_md.is_file():
                continue
            n_name, n_desc = _parse_name_desc(n_md)
            n_name = n_name or child.name
            if n_name == target_name:
                continue
            n_tok = _tokenize(f"{n_name} {n_desc}")
            union = target_tokens | n_tok
            jacc = (len(target_tokens & n_tok) / len(union)) if union else 0.0
            candidates.append((jacc, {"name": n_name, "description": n_desc, "similarity": round(jacc, 4)}))

    candidates.sort(key=lambda item: (-item[0], item[1]["name"].lower()))
    selected_neighbors = [item[1] for item in candidates[: max(0, args.max_neighbors)]]

    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)
    all_skills = [{"name": target_name, "description": target_desc}] + [
        {"name": n["name"], "description": n["description"]} for n in selected_neighbors
    ]

    trial_files: List[str] = []
    queries_block = "\n".join(f"- `{q['id']}`: {q['prompt']}" for q in queries)
    for t_idx in range(1, args.trials + 1):
        shuffled = list(all_skills)
        rng.shuffle(shuffled)
        catalog_lines = "\n".join(f"- **{s['name']}**: {s['description']}" for s in shuffled)
        prompt_text = (
            "# Skill Trigger Routing Evaluation\n\n"
            "You are a skill router. Based ONLY on the `name` and `description` below, "
            "choose which single skill (if any) should be loaded for each user query.\n"
            "Do NOT read any SKILL.md bodies or external files. Return ONLY a valid JSON object "
            "mapping each query ID to the chosen skill name, or `\"none\"` if no skill applies.\n\n"
            "## Available Skills\n\n"
            f"{catalog_lines}\n\n"
            "## Queries\n\n"
            f"{queries_block}\n"
        )
        t_path = out_dir / f"trial_{t_idx}_router_prompt.md"
        t_path.write_text(prompt_text, encoding="utf-8")
        trial_files.append(str(t_path))

    pack = {
        "target_skill": target_name,
        "triggers_file": str(triggers_path),
        "queries_count": len(queries),
        "trials": args.trials,
        "selected_neighbors": selected_neighbors,
        "trial_prompt_files": trial_files,
    }
    (out_dir / "trigger_pack.json").write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Built {args.trials} router trial prompt(s) for '{target_name}' with {len(selected_neighbors)} neighbor distractor(s) -> {out_dir}")
    return 0


def _copy_redacted_outputs(src_dir: Path, dest_dir: Path, redact_tokens: List[str]) -> None:
    """Copy run outputs while removing execution traces and redacting revealing paths."""
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    if not src_dir.is_dir():
        return
    for p in src_dir.rglob("*"):
        if not p.is_file():
            continue
        if p.name in TRACE_EXCLUDE_FILES or any(part in {".git", "__pycache__"} for part in p.parts):
            continue
        rel = p.relative_to(src_dir)
        out_p = dest_dir / rel
        out_p.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix.lower() in TEXT_REDACT_EXTS:
            txt = _read_text_safe(p)
            for tok in redact_tokens:
                if tok:
                    txt = txt.replace(tok, "<REDACTED_PATH>")
                    txt = txt.replace(tok.replace("\\", "/"), "<REDACTED_PATH>")
            out_p.write_text(txt, encoding="utf-8")
        else:
            shutil.copy2(p, out_p)


def _collect_bundled_assets(skill_dir: Path) -> List[str]:
    """Collect relative paths of bundled scripts/references without exposing host paths."""
    assets: List[str] = []
    for sub in ("scripts", "references"):
        root = skill_dir / sub
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*")):
            if p.is_file() and not any(part in {".git", "__pycache__"} for part in p.parts):
                assets.append(p.relative_to(skill_dir).as_posix())
    return assets


def cmd_blind_pair(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    checks_map: Dict[str, List[str]] = {}
    if args.checks_json:
        cp = Path(args.checks_json).resolve()
        if cp.is_file():
            raw_c = json.loads(_read_text_safe(cp))
            if isinstance(raw_c, dict):
                checks_map = {str(k): [str(x) for x in v] for k, v in raw_c.items() if isinstance(v, list)}

    cases: List[Dict[str, Any]] = []
    redact_tokens: List[str] = []
    bundled_assets: List[str] = []
    if args.skill_dir:
        s_dir = Path(args.skill_dir).resolve()
        redact_tokens.append(str(s_dir))
        if s_dir.is_dir():
            bundled_assets = _collect_bundled_assets(s_dir)

    if args.manifest:
        mpath = Path(args.manifest).resolve()
        if not mpath.is_file():
            print(f"[ERROR] Manifest not found: {mpath}", file=sys.stderr)
            return 1
        manifest = json.loads(_read_text_safe(mpath))
        redact_tokens.extend([
            str(manifest.get("runs_dir", "")),
            str(manifest.get("skill_snapshot_dir", "")),
            str(mpath.parent),
        ])
        grouped: Dict[Tuple[str, str, int], Dict[str, Dict[str, Any]]] = {}
        for row in manifest.get("runs", []):
            key = (str(row.get("Tier", "")), str(row.get("Task", "")), int(row.get("Rep", 1)))
            grouped.setdefault(key, {})[str(row.get("Condition", ""))] = row
        for (tier, task, rep), conds in sorted(grouped.items()):
            off_row = conds.get("Off") or conds.get("Old")
            on_row = conds.get("On") or conds.get("New")
            if not (off_row and on_row):
                continue
            cases.append({
                "case_id": f"{tier}__{task}__rep{rep}",
                "task": task,
                "a_label": "baseline",
                "b_label": "candidate",
                "a_dir": Path(off_row["WorkDir"]),
                "b_dir": Path(on_row["WorkDir"]),
                "prompt": on_row.get("ExecutorPrompt") or f"Task {task}",
                "checks": checks_map.get(task, []),
            })
    elif args.dir_a and args.dir_b:
        da = Path(args.dir_a).resolve()
        db = Path(args.dir_b).resolve()
        redact_tokens.extend([str(da), str(db)])
        sub_a = {p.name: p for p in da.iterdir() if p.is_dir()} if da.is_dir() else {}
        sub_b = {p.name: p for p in db.iterdir() if p.is_dir()} if db.is_dir() else {}
        common = sorted(set(sub_a) & set(sub_b))
        if common:
            for name in common:
                cases.append({
                    "case_id": name,
                    "task": name,
                    "a_label": "baseline",
                    "b_label": "candidate",
                    "a_dir": sub_a[name],
                    "b_dir": sub_b[name],
                    "prompt": f"Task {name}",
                    "checks": checks_map.get(name, []),
                })
        else:
            cases.append({
                "case_id": "case_1",
                "task": "case_1",
                "a_label": "baseline",
                "b_label": "candidate",
                "a_dir": da,
                "b_dir": db,
                "prompt": "Evaluate candidate vs baseline outputs",
                "checks": checks_map.get("case_1", []),
            })
    else:
        print("[ERROR] Provide either --manifest or both --dir-a and --dir-b.", file=sys.stderr)
        return 1

    if not cases:
        print("[ERROR] No matching baseline/candidate pairs found.", file=sys.stderr)
        return 1

    # Sort longest tokens first so subpath redactions don't leave fragments
    redact_tokens = sorted({t for t in redact_tokens if t}, key=len, reverse=True)
    rng = random.Random(args.seed)
    judges_dir = out_dir / "judges"
    votes_dir = out_dir / "votes"
    if judges_dir.exists():
        shutil.rmtree(judges_dir)
    judges_dir.mkdir(parents=True, exist_ok=True)
    votes_dir.mkdir(parents=True, exist_ok=True)

    blind_key: Dict[str, Any] = {"judges": args.judges, "cases": {}}
    for j_idx in range(1, args.judges + 1):
        j_name = f"j{j_idx}"
        j_dir = judges_dir / j_name
        j_dir.mkdir(parents=True, exist_ok=True)
        case_sections: List[str] = []

        for c in cases:
            cid = c["case_id"]
            swap = rng.choice([True, False])
            a_role, b_role = ("candidate", "baseline") if swap else ("baseline", "candidate")
            a_src, b_src = (c["b_dir"], c["a_dir"]) if swap else (c["a_dir"], c["b_dir"])

            blind_key["cases"].setdefault(cid, {})[j_name] = {"A": a_role, "B": b_role}
            c_dir = j_dir / cid
            _copy_redacted_outputs(a_src, c_dir / "A", redact_tokens)
            _copy_redacted_outputs(b_src, c_dir / "B", redact_tokens)

            checks_txt = "\n".join(f"  - {chk}" for chk in c["checks"]) if c["checks"] else "  - None"
            case_sections.append(
                f"### Case `{cid}`\n"
                f"- Outputs: `{c_dir / 'A'}` vs `{c_dir / 'B'}`\n"
                f"- Checks:\n{checks_txt}"
            )

        asset_clause = ""
        if bundled_assets:
            asset_list = ", ".join(f"`{a}`" for a in bundled_assets)
            asset_clause = (
                f"\n- **Bundled Skill Assets (Read-Only Inventory)**: This skill ships the following relative files: {asset_list}. "
                "Do not flag references to these bundled files as fabricated tools.\n"
            )

        vote_out = votes_dir / f"{j_name}.json"
        j_prompt = (
            f"# Blind Pairwise Evaluation ({j_name})\n\n"
            "Evaluate anonymized outputs `A` and `B` for each case strictly on task correctness and completeness. "
            "Do NOT infer which side used a skill, and do NOT inspect any directory outside your assigned judge folder.\n"
            "Select `tie` when both outputs are materially equivalent.\n"
            f"{asset_clause}\n"
            "## Cases\n\n"
            + "\n\n".join(case_sections)
            + f"\n\n## Output Format\nWrite a JSON array to `{vote_out}`:\n"
            "```json\n"
            "[\n"
            '  {"case_id": "<case_id>", "winner": "A|B|tie", "confidence": "high|low", '
            '"checks_score": {"A": 0, "B": 0}, "disputed_claims": [], "rationale": "1-sentence evidence"}\n'
            "]\n"
            "```\n"
        )
        (judges_dir / f"{j_name}_prompt.md").write_text(j_prompt, encoding="utf-8")

    key_path = out_dir / "blind_key.json"
    key_path.write_text(json.dumps(blind_key, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Prepared {len(cases)} blind pair(s) x {args.judges} judge(s) under {judges_dir}")
    print(f"Wrote secret mapping key: {key_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare isolated eval runs, trigger packs, or blind pairs.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init-runs", help="Create isolated run workdirs, clean skill snapshot & eval_manifest.json")
    p_init.add_argument("--template", required=True, help="Source fixture template directory")
    p_init.add_argument("--out-dir", required=True, help="Destination eval workspace directory")
    p_init.add_argument("--models", default="flash_lite,pro", help="Comma-separated model tiers")
    p_init.add_argument("--tasks", default="T1,T2", help="Comma-separated task IDs")
    p_init.add_argument("--conditions", default="Off,On", help="Comma-separated conditions")
    p_init.add_argument("--reps", type=int, default=3, help="Repetitions per cell (default: 3)")
    p_init.add_argument("--ignore", default="baseline_raw,__pycache__,out", help="Comma-separated copytree ignore patterns")
    p_init.add_argument("--verifier-cmd", default="", help="Optional verifier command template using {task} and {work_dir}")
    p_init.add_argument("--skill-dir", default="", help="Optional target skill dir to snapshot cleanly (strips eval/test files)")
    p_init.add_argument("--prompts-json", default="", help="Optional JSON mapping task IDs to prompts")
    p_init.set_defaults(func=cmd_init_runs)

    p_trig = sub.add_parser("split-triggers", help="Stratified 60/40 train/test split for trigger evals")
    p_trig.add_argument("triggers_json", help="Input JSON array of {id, prompt, should_trigger}")
    p_trig.add_argument("--out-dir", required=True, help="Output directory for train.json and test.json")
    p_trig.add_argument("--train-ratio", type=float, default=0.6, help="Train split ratio (default: 0.6)")
    p_trig.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    p_trig.set_defaults(func=cmd_split_triggers)

    p_build = sub.add_parser("build-triggers", help="Build shuffled routing prompts with neighbor skill distractors")
    p_build.add_argument("--triggers", required=True, help="Path to triggers JSON (e.g. test.json)")
    p_build.add_argument("--skill-dir", required=True, help="Target skill directory")
    p_build.add_argument("--neighbors-root", default=str(Path.home() / ".gemini" / "config" / "skills"), help="Root containing installed neighbor skills")
    p_build.add_argument("--max-neighbors", type=int, default=10, help="Max nearest neighbor distractors (default: 10)")
    p_build.add_argument("--trials", type=int, default=3, help="Number of shuffled routing trials (default: 3)")
    p_build.add_argument("--out-dir", required=True, help="Output directory for router prompts")
    p_build.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    p_build.set_defaults(func=cmd_build_triggers)

    p_pair = sub.add_parser("blind-pair", help="Prepare randomized, path-redacted A/B blind judging bundles")
    p_pair.add_argument("--out-dir", required=True, help="Output directory for judges/, votes/, and blind_key.json")
    p_pair.add_argument("--manifest", default="", help="Optional eval_manifest.json to pair Off vs On runs")
    p_pair.add_argument("--dir-a", default="", help="Baseline output directory (when not using --manifest)")
    p_pair.add_argument("--dir-b", default="", help="Candidate output directory (when not using --manifest)")
    p_pair.add_argument("--judges", type=int, default=3, help="Number of blind judges (default: 3)")
    p_pair.add_argument("--checks-json", default="", help="Optional JSON mapping task IDs to check lists")
    p_pair.add_argument("--skill-dir", default="", help="Optional skill dir to generate a symmetric path-free inventory of bundled scripts/references")
    p_pair.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    p_pair.set_defaults(func=cmd_blind_pair)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
