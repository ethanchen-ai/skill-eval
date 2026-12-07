#!/usr/bin/env python3
"""
Layer 2 & Layer 3 Evaluation Preparation Helper for skill-eval.

Subcommands:
  init-runs       Create isolated runs/rXX workdirs, clean skill snapshot & eval_manifest.json
  split-triggers  Stratified 60/40 train/test split of a trigger evaluation JSON dataset
  build-triggers  Build shuffled routing prompts with nearest neighbor skills as distractors

Zero external dependencies (Python 3.8+ standard library only).
"""

import argparse
import json
import math
import random
import re
import shutil
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple


SNAPSHOT_IGNORE_PATTERNS = (
    "evals", "tests", "test", "self_eval", "triggers",
    "triggers.json", "test-prompts.json", "trigger-tests.json",
    "*results*.csv", "*report*.md", "eval_manifest.json",
    ".git", "__pycache__", ".venv", "node_modules",
)

TOKEN_RE = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fff]")
TRIGGER_STOPWORDS: Set[str] = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "don", "dont",
    "for", "from", "has", "have", "if", "in", "into", "is", "it", "its", "may",
    "no", "not", "of", "on", "only", "or", "should", "so", "such", "that", "the",
    "their", "them", "then", "there", "these", "this", "to", "use", "used", "using",
    "was", "we", "were", "what", "when", "where", "which", "who", "why", "will",
    "with", "without", "you", "your",
    "skill", "skills", "agent", "agents", "tool", "tools", "avoid", "also",
}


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
        + f" Every shell command starts in the workspace root; ALWAYS cd into `{work_dir}` first or pass explicit absolute paths inside `{work_dir}` (never write outputs to the parent workspace)."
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

    src_skill = Path(args.skill_dir).resolve() if args.skill_dir else None
    if src_skill is not None and not src_skill.is_dir():
        print(f"[ERROR] Skill directory not found: {src_skill}", file=sys.stderr)
        return 1

    mode = getattr(args, "mode", "full")
    models_raw = args.models if args.models is not None else ("selected" if mode == "quick" else "flash_lite,pro")
    tasks_raw = args.tasks if args.tasks is not None else ("T1" if mode == "quick" else "T1,T2")
    reps = args.reps if args.reps is not None else (1 if mode == "quick" else 3)
    models = [m.strip() for m in models_raw.split(",") if m.strip()]
    tasks = [t.strip() for t in tasks_raw.split(",") if t.strip()]
    conditions = [c.strip() for c in args.conditions.split(",") if c.strip()]
    ignore_patterns = [p.strip() for p in args.ignore.split(",") if p.strip()]
    if not models or not tasks or reps < 1:
        print("[ERROR] At least one model and task are required, and repetitions must be positive.", file=sys.stderr)
        return 1
    if len(set(m.lower() for m in models)) != len(models) or len(set(t.lower() for t in tasks)) != len(tasks):
        print("[ERROR] Duplicate model or task IDs are not allowed.", file=sys.stderr)
        return 1
    if len(conditions) != 2 or {c.lower() for c in conditions} != {"off", "on"}:
        print("[ERROR] Conditions must contain exactly one Off and one On.", file=sys.stderr)
        return 1
    if mode == "quick" and (len(models) != 1 or len(tasks) != 1 or reps != 1):
        print(
            "[ERROR] Quick mode requires exactly 1 model, 1 task, and 1 repetition "
            f"(got models={len(models)}, tasks={len(tasks)}, reps={reps}).",
            file=sys.stderr,
        )
        return 1
    prompts_map = _load_prompts(args.prompts_json)
    if args.prompts_json and not prompts_map:
        print(f"[ERROR] Prompts JSON is missing, invalid, or contains no task prompts: {args.prompts_json}", file=sys.stderr)
        return 1

    runs_dir = out_dir / "runs"
    snap_root = out_dir / "skill_snapshot"
    manifest_path = out_dir / "eval_manifest.json"
    managed = [runs_dir, snap_root, manifest_path]
    sources = [template_dir] + ([src_skill] if src_skill is not None else [])
    for dest in managed:
        for source in sources:
            if dest == source or dest in source.parents or source in dest.parents:
                print(f"[ERROR] Output path overlaps an input path: {dest} <-> {source}", file=sys.stderr)
                return 1
    existing = [p for p in managed if p.exists()]
    if existing and not args.force:
        print(
            "[ERROR] Evaluation outputs already exist. Choose a new --out-dir or pass --force "
            "to replace only runs/, skill_snapshot/, and eval_manifest.json.",
            file=sys.stderr,
        )
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    if runs_dir.exists():
        shutil.rmtree(runs_dir)
    runs_dir.mkdir(parents=True, exist_ok=True)

    snapshot_dir_str = ""
    skill_name = ""
    skill_md_bytes = 0
    skill_md_lines = 0
    if src_skill is None and snap_root.exists():
        shutil.rmtree(snap_root)
    if src_skill is not None:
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

    def _resolve_task_template(task_id: str) -> Tuple[Path, bool]:
        exact = template_dir / task_id
        if exact.is_dir():
            return exact, True
        low = task_id.lower()
        for child in template_dir.iterdir():
            if child.is_dir() and child.name.lower() == low:
                return child, True
        return template_dir, False

    shared_dir = template_dir / "_shared"
    shared_template_tasks: List[str] = []
    entries: List[Dict[str, Any]] = []
    idx = 0
    for model in models:
        for task in tasks:
            task_tpl, is_isolated_tpl = _resolve_task_template(task)
            if not is_isolated_tpl and task not in shared_template_tasks:
                shared_template_tasks.append(task)
            for cond in conditions:
                for rep in range(1, reps + 1):
                    idx += 1
                    rid = f"r{idx:02d}"
                    dest = runs_dir / rid
                    shutil.copytree(
                        task_tpl,
                        dest,
                        ignore=shutil.ignore_patterns(*ignore_patterns) if ignore_patterns else None,
                    )
                    if is_isolated_tpl and shared_dir.is_dir():
                        shutil.copytree(
                            shared_dir,
                            dest,
                            ignore=shutil.ignore_patterns(*ignore_patterns) if ignore_patterns else None,
                            dirs_exist_ok=True,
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
        "eval_mode": mode,
        "template_dir": str(template_dir),
        "runs_dir": str(runs_dir),
        "verifier_cmd": args.verifier_cmd or "",
        "skill_snapshot_dir": snapshot_dir_str,
        "skill_name": skill_name,
        "skill_md_bytes": skill_md_bytes,
        "skill_md_lines": skill_md_lines,
        "runs": entries,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Created {len(entries)} isolated run directories under {runs_dir}")
    if len(tasks) > 1 and len(shared_template_tasks) == len(tasks):
        print(
            "[WARN] All tasks share a single template directory. To prevent cross-task fixture leakage "
            "(e.g., Off runs inspecting another task's pre-stamped fixtures), organize per-task fixtures "
            "under template/<TaskID>/ (plus optional template/_shared/).",
            file=sys.stderr,
        )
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


def _tokenize_terms(text: str) -> List[str]:
    terms: List[str] = []
    for tok in TOKEN_RE.findall(text.lower()):
        if tok in TRIGGER_STOPWORDS:
            continue
        if len(tok) == 1 and "a" <= tok <= "z":
            continue
        terms.append(tok)
    return terms


def _tfidf_cosine_similarities(target_terms: List[str], neighbor_terms_list: List[List[str]]) -> List[float]:
    """Compute TF-IDF cosine similarity between target skill and each candidate neighbor."""
    if not neighbor_terms_list:
        return []
    docs = [target_terms] + neighbor_terms_list
    n_docs = len(docs)
    df: Counter = Counter()
    for doc in docs:
        for term in set(doc):
            df[term] += 1

    idf: Dict[str, float] = {
        term: math.log((n_docs + 1) / (freq + 1)) + 1.0
        for term, freq in df.items()
    }

    def _vec(terms: List[str]) -> Tuple[Dict[str, float], float]:
        tf = Counter(terms)
        weights = {t: cnt * idf[t] for t, cnt in tf.items() if t in idf}
        norm = math.sqrt(sum(w * w for w in weights.values()))
        return weights, norm

    t_vec, t_norm = _vec(target_terms)
    if t_norm == 0.0:
        return [0.0] * len(neighbor_terms_list)

    sims: List[float] = []
    for n_terms in neighbor_terms_list:
        n_vec, n_norm = _vec(n_terms)
        if n_norm == 0.0:
            sims.append(0.0)
            continue
        dot = sum(w * n_vec[t] for t, w in t_vec.items() if t in n_vec)
        sims.append(dot / (t_norm * n_norm))
    return sims


def _discover_skill_dirs(root: Path, max_depth: int = 3) -> List[Path]:
    """Recursively locate skill directories containing SKILL.md up to max_depth."""
    skip_dirs = {"skill_snapshot", "runs", "node_modules", "__pycache__", ".git", ".venv"}
    found: List[Path] = []
    if not root.is_dir():
        return found

    def _walk(cur: Path, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            children = sorted(cur.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return
        for child in children:
            if not child.is_dir():
                continue
            if child.name.startswith(".") or child.name in skip_dirs:
                continue
            if (child / "SKILL.md").is_file():
                found.append(child)
            elif depth < max_depth:
                _walk(child, depth + 1)

    _walk(root, 1)
    return found


def cmd_build_triggers(args: argparse.Namespace) -> int:
    triggers_path = Path(args.triggers).resolve()
    skill_dir = Path(args.skill_dir).resolve()
    out_dir = Path(args.out_dir).resolve()

    raw_roots_arg = (args.neighbors_root or "").strip()
    if raw_roots_arg:
        neighbor_roots = [
            Path(part.strip()).expanduser().resolve()
            for part in raw_roots_arg.split(",")
            if part.strip()
        ]
    else:
        default_candidates = [
            Path.home() / ".gemini" / "config" / "skills",
            Path.home() / ".gemini" / "config" / "plugins",
            Path.home() / ".gemini" / "antigravity" / "builtin" / "skills",
        ]
        neighbor_roots = [p.resolve() for p in default_candidates if p.is_dir()]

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

    target_terms = _tokenize_terms(f"{target_name} {target_desc}")
    if not target_terms:
        target_terms = _tokenize_terms(target_name)

    raw_neighbors: List[Tuple[str, str, List[str]]] = []
    seen_names: Set[str] = {target_name.lower()}
    for root in neighbor_roots:
        for child in _discover_skill_dirs(root, max_depth=3):
            if child.resolve() == skill_dir:
                continue
            n_md = child / "SKILL.md"
            n_name, n_desc = _parse_name_desc(n_md)
            n_name = n_name or child.name
            if n_name.lower() in seen_names:
                continue
            seen_names.add(n_name.lower())
            n_terms = _tokenize_terms(f"{n_name} {n_desc}")
            raw_neighbors.append((n_name, n_desc, n_terms))

    sims = _tfidf_cosine_similarities(target_terms, [item[2] for item in raw_neighbors])
    candidates: List[Tuple[float, Dict[str, Any]]] = [
        (sim, {"name": n_name, "description": n_desc, "similarity": round(sim, 4)})
        for (n_name, n_desc, _), sim in zip(raw_neighbors, sims)
    ]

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
        "similarity_metric": "tfidf_cosine",
        "neighbor_roots_scanned": [str(r) for r in neighbor_roots],
        "selected_neighbors": selected_neighbors,
        "trial_prompt_files": trial_files,
    }
    (out_dir / "trigger_pack.json").write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Built {args.trials} router trial prompt(s) for '{target_name}' with {len(selected_neighbors)} neighbor distractor(s) -> {out_dir}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare isolated eval runs or neighbor-aware trigger packs.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init-runs", help="Create isolated run workdirs and an evaluation manifest")
    p_init.add_argument("--mode", choices=["quick", "full"], default="full", help="Evaluation mode preset (default: full for backward compatibility; use quick for 1 model x 1 task x Off/On x 1 rep)")
    p_init.add_argument("--template", required=True, help="Source fixture template directory")
    p_init.add_argument("--out-dir", required=True, help="Destination eval workspace directory")
    p_init.add_argument("--models", default=None, help="Comma-separated model tiers (default: selected in quick, flash_lite,pro in full)")
    p_init.add_argument("--tasks", default=None, help="Comma-separated task IDs (default: T1 in quick, T1,T2 in full)")
    p_init.add_argument("--conditions", default="Off,On", help="Comma-separated conditions")
    p_init.add_argument("--reps", type=int, default=None, help="Repetitions per cell (default: 1 in quick, 3 in full)")
    p_init.add_argument("--ignore", default="baseline_raw,__pycache__,.git", help="Comma-separated copytree ignore patterns")
    p_init.add_argument("--verifier-cmd", default="", help="Optional verifier command template using {task} (original case), {task_lower}, {work_dir}, and {run_id}")
    p_init.add_argument("--skill-dir", default="", help="Optional target skill dir to snapshot cleanly (strips eval/test files)")
    p_init.add_argument("--prompts-json", default="", help="Optional JSON mapping task IDs to prompts")
    p_init.add_argument("--force", action="store_true", help="Replace existing runs/, skill_snapshot/, and eval_manifest.json in --out-dir")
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
    p_build.add_argument("--neighbors-root", default="", help="Comma-separated roots containing neighbor skills (default: auto-discover user, plugin, and builtin skills)")
    p_build.add_argument("--max-neighbors", type=int, default=10, help="Max nearest neighbor distractors (default: 10)")
    p_build.add_argument("--trials", type=int, default=3, help="Number of shuffled routing trials (default: 3)")
    p_build.add_argument("--out-dir", required=True, help="Output directory for router prompts")
    p_build.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    p_build.set_defaults(func=cmd_build_triggers)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
