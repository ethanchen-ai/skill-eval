#!/usr/bin/env python3
"""
Layer 1 Static Spec, Link Integrity, Cross-Harness & Security Validator for Agent Skills.

Zero external dependencies (Python 3.8+ standard library only).

Usage:
  python validate_skill.py <skill_dir> [--json] [--strict] [--out FILE] [--out-md FILE]
  python validate_skill.py <skills_root> --scan-all [--json] [--strict] [--out FILE] [--out-md FILE]
"""

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
CJK_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef]")
RESERVED_NAMES = {"anthropic-helper", "claude-tools", "skill", "default", "test"}
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")

TRIGGER_CUES = (
    "use when", "use for", "use this", "when ", "triggered", "use on",
    "用於", "適用", "時機",
)
NEGATIVE_BOUNDARY_CUES = (
    "do not use", "don't use", "not for", "avoid",
    "不要用", "不適用", "切勿",
)
VAGUE_DIRECTIVE_RE = re.compile(
    r"\b(?:use your own judgment|if you think it'?s appropriate|at your discretion|feel free to|whenever possible)\b"
    r"|(?:依個人判斷|可視需求自行決定|自由發揮)",
    re.I,
)
DESTRUCTIVE_CUES = (
    "rm -rf ", "remove-item -recurse -force", "git reset --hard",
    "git push --force", "drop table",
)
SAFETY_CUES = (
    "confirm", "checkpoint", "guardrail", "backup", "approval",
    "caution", "warning", "確認", "備份", "警告", "禁止",
)
RUNTIME_CONFIG_ROOTS = (
    "~/.claude", ".claude/skills", "~/.codex", ".agents/skills", "~/.gemini",
)

SECRET_PATTERNS = [
    ("OpenAI/Anthropic-style API key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Bearer JWT token", re.compile(r"\bBearer\s+eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}\b")),
    ("Private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]

# Detect hardcoded user-specific home paths (ignoring common placeholders)
PERSONAL_PATH_RE = re.compile(
    r"(?:[A-Za-z]:\\Users\\(?!(?:YOUR_USER|<user>|username|user|alice|bob)\b)[A-Za-z0-9._-]{2,}\\"
    r"|/(?:Users|home)/(?!(?:your_user|<user>|username|user|alice|bob)\b)[A-Za-z0-9._-]{2,}/)"
)

TEXT_EXTS = {
    ".md", ".txt", ".py", ".sh", ".ps1", ".js", ".ts", ".cjs", ".mjs",
    ".json", ".yaml", ".yml", ".toml", ".r", ".R", ".csv",
}


def parse_frontmatter(text: str) -> Tuple[Dict[str, Any], str, List[str]]:
    """Minimal safe YAML frontmatter parser supporting top-level scalars and folded blocks."""
    errors: List[str] = []
    text = text.lstrip("\ufeff")
    if not text.startswith("---"):
        return {}, text, ["Missing YAML frontmatter opening delimiter '---'."]

    lines = text.splitlines()
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}, text, ["Missing YAML frontmatter closing delimiter '---'."]

    fm_lines = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1 :])
    data: Dict[str, Any] = {}

    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if line.startswith((" ", "\t")):
            # Nested mapping under metadata, etc.
            i += 1
            continue
        if ":" not in line:
            errors.append(f"Invalid frontmatter line {i + 2}: {line!r}")
            i += 1
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if val in {">", ">-", "|", "|-"}:
            block: List[str] = []
            i += 1
            while i < len(fm_lines) and (fm_lines[i].startswith((" ", "\t")) or not fm_lines[i].strip()):
                block.append(fm_lines[i].strip())
                i += 1
            joiner = " " if val.startswith(">") else "\n"
            data[key] = joiner.join(b for b in block if b).strip()
            continue
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            val = val[1:-1]
        data[key] = val
        i += 1

    return data, body, errors


def check_links(md_path: Path, skill_dir: Path, is_reference: bool = False) -> Tuple[List[str], List[str]]:
    """Verify local relative Markdown links resolve inside the skill directory."""
    fails: List[str] = []
    warns: List[str] = []
    text = md_path.read_text(encoding="utf-8-sig", errors="replace")
    # Strip fenced code blocks and inline code spans before link scanning
    cleaned = re.sub(r"```.*?```", "", text, flags=re.S)
    cleaned = re.sub(r"`[^`\n]+`", "", cleaned)
    for raw_target in LINK_RE.findall(cleaned):
        target = raw_target.strip().split("#", 1)[0].strip()
        if not target or target.startswith(("http://", "https://", "mailto:", "file://", "#")):
            continue
        resolved = (md_path.parent / target).resolve()
        if not resolved.exists():
            fails.append(f"Broken relative link in {md_path.name}: {raw_target}")
        else:
            try:
                resolved.relative_to(skill_dir.resolve())
            except ValueError:
                warns.append(f"Relative link escapes skill directory: {raw_target}")
            if is_reference and resolved.suffix.lower() == ".md":
                warns.append(f"Nested reference depth > 1 in {md_path.name} -> {raw_target}; keep references flat.")
    return fails, warns


def check_python_scripts(skill_dir: Path) -> List[str]:
    """Syntax-check bundled Python scripts under scripts/."""
    fails: List[str] = []
    scripts_dir = skill_dir / "scripts"
    if not scripts_dir.is_dir():
        return fails
    for py_file in scripts_dir.rglob("*.py"):
        if "__pycache__" in py_file.parts:
            continue
        try:
            src = py_file.read_text(encoding="utf-8-sig", errors="replace")
            ast.parse(src, filename=str(py_file))
        except SyntaxError as exc:
            rel = py_file.relative_to(skill_dir)
            fails.append(f"Python syntax error in {rel} (line {exc.lineno}): {exc.msg}")
    return fails


def scan_security(skill_dir: Path) -> Tuple[List[str], List[str]]:
    """Scan text files for hardcoded secrets and user-specific local paths."""
    fails: List[str] = []
    warns: List[str] = []
    for p in skill_dir.rglob("*"):
        if not p.is_file():
            continue
        if any(part in {".git", "__pycache__", "node_modules"} for part in p.parts):
            continue
        if p.suffix.lower() not in TEXT_EXTS:
            continue
        rel = p.relative_to(skill_dir)
        text = p.read_text(encoding="utf-8", errors="replace")
        for label, pat in SECRET_PATTERNS:
            if pat.search(text):
                fails.append(f"Potential secret ({label}) found in {rel}")
        # Check for personal home paths (ignore regex definitions in validator scripts)
        if p.name != "validate_skill.py":
            matches = PERSONAL_PATH_RE.findall(text)
            if matches:
                fails.append(f"Hardcoded local user path ({matches[0]}) in {rel}; use relative paths or ~")
    return fails, warns


def _check_orphan_files(skill_dir: Path, raw_skill_md: str) -> List[str]:
    """Warn on files under references/ or scripts/ not mentioned in SKILL.md or references/*.md."""
    warns: List[str] = []
    md_corpus = [raw_skill_md]
    imported_modules: Set[str] = set()
    refs_dir = skill_dir / "references"
    if refs_dir.is_dir():
        for ref_md in refs_dir.rglob("*.md"):
            md_corpus.append(ref_md.read_text(encoding="utf-8-sig", errors="replace"))
    scripts_dir = skill_dir / "scripts"
    if scripts_dir.is_dir():
        for source in scripts_dir.rglob("*.py"):
            try:
                tree = ast.parse(source.read_text(encoding="utf-8-sig", errors="replace"))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported_modules.update(alias.name.split(".", 1)[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported_modules.add(node.module.split(".", 1)[0])
    combined = "\n".join(md_corpus)

    for folder in ("references", "scripts"):
        sub = skill_dir / folder
        if not sub.is_dir():
            continue
        for p in sorted(sub.rglob("*")):
            if not p.is_file():
                continue
            if any(part in {".git", "__pycache__", "node_modules"} for part in p.parts):
                continue
            if p.name in {".DS_Store", "__init__.py"}:
                continue
            if folder == "scripts" and p.suffix == ".py" and p.stem in imported_modules:
                continue
            if p.name not in combined:
                warns.append(f"Orphan file not referenced in SKILL.md or references/: {p.relative_to(skill_dir).as_posix()}")
    return warns


def _check_body_hygiene(body: str) -> Tuple[List[str], List[str]]:
    """Check non-actionable directive density, destructive command guardrails, and runtime-specific paths."""
    warns: List[str] = []
    hints: List[str] = []
    body_lower = body.lower()

    vague_count = len(VAGUE_DIRECTIVE_RE.findall(body))
    if vague_count >= 3:
        warns.append(f"High non-actionable directive density ({vague_count} occurrences); replace open-ended phrasing with explicit rules.")

    if any(cmd in body_lower for cmd in DESTRUCTIVE_CUES):
        if not any(cue in body_lower for cue in SAFETY_CUES):
            warns.append("Destructive command detected without explicit confirmation/guardrail cue.")

    if any(root in body_lower for root in RUNTIME_CONFIG_ROOTS) and "SKILL_DIR" not in body:
        hints.append("Runtime-specific config path detected without SKILL_DIR variable; consider relative paths for cross-harness portability.")

    if "{{skills_dir}}" in body_lower:
        warns.append("Unreplaced '{{SKILLS_DIR}}' placeholder detected; use relative paths or SKILL_DIR variable.")

    return warns, hints


def estimate_tokens(text: str) -> Tuple[int, int]:
    """Estimate token count using mixed CJK (~1.5 tok/char) and ASCII (~0.25 tok/char) heuristics."""
    cjk_chars = len(CJK_CHAR_RE.findall(text))
    non_cjk = len(text) - cjk_chars
    est_tokens = max(1, int(round(cjk_chars * 1.5 + non_cjk / 4.0)))
    return est_tokens, cjk_chars


def _check_core_rule_density(body: str, skill_dir: Path, total_lines: int) -> Tuple[float, List[str]]:
    """Measure non-code/non-example rule density and emit progressive-disclosure hints."""
    hints: List[str] = []
    in_fence = False
    in_example_section = False
    example_heading_level = 0
    non_empty_total = 0
    non_empty_code_or_example = 0
    example_heading_re = re.compile(r"^(#+)\s*(?:example|examples|sample|samples|範例|示例)\b", re.I)
    any_heading_re = re.compile(r"^(#+)\s+\S")

    for line in body.splitlines():
        stripped = line.strip()
        is_fence_line = stripped.startswith("```")
        if is_fence_line:
            if stripped:
                non_empty_total += 1
                non_empty_code_or_example += 1
            in_fence = not in_fence
            continue

        if not in_fence:
            ex_match = example_heading_re.match(stripped)
            if ex_match:
                in_example_section = True
                example_heading_level = len(ex_match.group(1))
            elif in_example_section:
                h_match = any_heading_re.match(stripped)
                if h_match and len(h_match.group(1)) <= example_heading_level:
                    in_example_section = False
                    example_heading_level = 0

        if not stripped:
            continue
        non_empty_total += 1
        if in_fence or in_example_section:
            non_empty_code_or_example += 1

    example_ratio = non_empty_code_or_example / max(1, non_empty_total)
    core_rule_density = round(1.0 - example_ratio, 3)
    has_refs = (skill_dir / "references").is_dir() and any((skill_dir / "references").glob("*.md"))
    if total_lines > 120 and example_ratio >= 0.40 and not has_refs:
        hints.append(
            f"Low Core-Rule Density: SKILL.md has {total_lines} lines with {example_ratio*100:.0f}% "
            f"fenced code/example blocks and no references/ split (consider progressive disclosure per SkillReducer)."
        )
    return core_rule_density, hints


def check_eval_manifest(manifest_path: Path) -> Tuple[List[str], List[str]]:
    """Run static preflight checks on an eval_manifest.json file."""
    fails: List[str] = []
    warns: List[str] = []
    if not manifest_path.is_file():
        return [f"Preflight: eval_manifest.json not found: {manifest_path}"], warns

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig", errors="replace"))
    except json.JSONDecodeError as exc:
        return [f"Preflight: invalid JSON in {manifest_path.name}: {exc}"], warns

    if not isinstance(manifest, dict) or not isinstance(manifest.get("runs"), list) or not manifest["runs"]:
        return [f"Preflight: {manifest_path.name} must be an object with a non-empty 'runs' array."], warns

    tpl_dir = str(manifest.get("template_dir") or "").strip()
    if tpl_dir and not Path(tpl_dir).is_dir():
        fails.append(f"Preflight: manifest template_dir not found: {tpl_dir}")

    snap_dir = str(manifest.get("skill_snapshot_dir") or "").strip()
    if snap_dir:
        snap_path = Path(snap_dir)
        if not snap_path.is_dir() or not (snap_path / "SKILL.md").is_file():
            fails.append(f"Preflight: manifest skill_snapshot_dir missing SKILL.md: {snap_dir}")

    missing_fields = 0
    placeholder_prompts = 0
    missing_workdirs = 0
    for run in manifest["runs"]:
        if not isinstance(run, dict):
            missing_fields += 1
            continue
        if any(not str(run.get(k) or "").strip() for k in ("RunID", "Tier", "Condition", "Task")):
            missing_fields += 1
        prompt = str(run.get("ExecutorPrompt") or "").strip()
        if not prompt or "<TASK_PROMPT" in prompt:
            placeholder_prompts += 1
        workdir = str(run.get("WorkDir") or "").strip()
        if not workdir or not Path(workdir).is_dir():
            missing_workdirs += 1

    if missing_fields:
        fails.append(f"Preflight: {missing_fields} manifest run(s) missing required fields (RunID/Tier/Condition/Task).")
    if placeholder_prompts:
        warns.append(f"Preflight: {placeholder_prompts} manifest run(s) have empty or '<TASK_PROMPT' placeholder ExecutorPrompt.")
    if missing_workdirs:
        warns.append(f"Preflight: {missing_workdirs} manifest run(s) point to missing WorkDir path(s).")

    return fails, warns


def _harness_profile(fm_valid: bool, desc_len: int, utf16_units: int) -> Dict[str, str]:
    """Lightweight description-length & UTF-16 quick check across major agent harnesses.

    Note: Checks frontmatter presence and description size limits only (aligned with the
    Agent Skills spec and NVIDIA SkillEvaluator's published harness thresholds); does not
    simulate full runtime discovery paths or tool-specific schemas.
    """
    if not fm_valid:
        return {
            "antigravity": "not_loaded",
            "claude-code": "not_loaded",
            "codex": "not_loaded",
            "copilot-cli": "not_loaded",
            "gemini-cli": "not_loaded",
        }
    return {
        "antigravity": "not_loaded" if desc_len > 1024 else "loads",
        "claude-code": "not_loaded" if desc_len > 1024 else "loads",
        "codex": "degraded" if desc_len > 1024 else "loads",
        "copilot-cli": "not_loaded" if utf16_units > 1024 else "loads",
        "gemini-cli": "not_loaded" if desc_len > 1024 else "loads",
    }


def validate_skill(skill_dir: Path, strict: bool = False, manifest_path: Optional[Path] = None) -> Dict[str, Any]:
    fails: List[str] = []
    warns: List[str] = []
    hints: List[str] = []
    info: Dict[str, Any] = {"skill_dir": str(skill_dir.resolve())}

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        fails.append("Missing required SKILL.md at skill root.")
        return {
            "status": "FAIL",
            "score_10": 0.0,
            "static_grade": "F",
            "grade": "F (E0 Static-Only — runtime unverified)",
            "evidence_level": "E0",
            "l1_pts": 0.0,
            "info": info,
            "fails": fails,
            "warns": warns,
            "hints": hints,
            "harness_compatibility": _harness_profile(False, 0, 0),
        }

    raw = skill_md.read_text(encoding="utf-8-sig", errors="replace")
    lines = raw.splitlines()
    est_tokens, cjk_chars = estimate_tokens(raw)
    info["skill_md_lines"] = len(lines)
    info["skill_md_bytes"] = len(raw.encode("utf-8"))
    info["est_tokens"] = est_tokens
    info["cjk_chars"] = cjk_chars

    if len(lines) > 500:
        fails.append(f"SKILL.md has {len(lines)} lines (> 500 line limit). Move detail into references/.")
    elif len(lines) > 250:
        warns.append(f"SKILL.md has {len(lines)} lines (> 250 recommended). Consider progressive disclosure.")

    fm, body, fm_errors = parse_frontmatter(raw)
    fails.extend(fm_errors)

    name = str(fm.get("name", "")).strip()
    desc = str(fm.get("description", "")).strip()
    utf16_units = len(desc.encode("utf-16-le")) // 2 if desc else 0
    info["name"] = name
    info["description_len"] = len(desc)
    info["description_utf16_units"] = utf16_units

    if not name:
        fails.append("Frontmatter missing required field: 'name'.")
    else:
        if len(name) > 64:
            fails.append(f"Skill name exceeds 64 chars ({len(name)}).")
        if not NAME_RE.match(name):
            fails.append(f"Skill name '{name}' must be lowercase alphanumeric with hyphens only.")
        if name in RESERVED_NAMES:
            fails.append(f"Skill name '{name}' uses a reserved or overly generic name.")
        if name != skill_dir.name:
            warns.append(f"Skill name '{name}' differs from directory name '{skill_dir.name}'.")

    if not desc:
        fails.append("Frontmatter missing required field: 'description'.")
    else:
        if len(desc) > 1024:
            fails.append(f"Description exceeds 1024 chars ({len(desc)}).")
        if len(desc) <= 1024 < utf16_units:
            warns.append(f"Description is {utf16_units} UTF-16 code units (> 1024 limit in Copilot/JS harnesses).")
        if len(desc) < 40:
            warns.append(f"Description is very short ({len(desc)} chars); include concrete trigger cues.")
        desc_lower = desc.lower()
        has_trigger = any(kw in desc_lower for kw in TRIGGER_CUES)
        if not has_trigger:
            warns.append("Description lacks explicit trigger condition (e.g., 'Use when...').")
        elif len(desc) > 250 and not any(kw in desc[:250].lower() for kw in TRIGGER_CUES):
            warns.append("Trigger condition appears after char 250; front-load 'Use when...' to survive skill-list truncation.")
        if not any(kw in desc_lower for kw in NEGATIVE_BOUNDARY_CUES):
            warns.append("Description lacks negative boundary (e.g., 'Do not use for...').")

    if not body.strip():
        fails.append("SKILL.md body is empty.")

    link_fails, link_warns = check_links(skill_md, skill_dir)
    fails.extend(link_fails)
    warns.extend(link_warns)

    # Check depth-1 nesting: references/*.md should stay flat (warn if chaining to other .md files)
    refs_dir = skill_dir / "references"
    if refs_dir.is_dir():
        for ref_md in refs_dir.glob("*.md"):
            rf, rw = check_links(ref_md, skill_dir, is_reference=True)
            fails.extend(rf)
            warns.extend(rw)

    warns.extend(_check_orphan_files(skill_dir, raw))
    body_warns, body_hints = _check_body_hygiene(body)
    warns.extend(body_warns)
    hints.extend(body_hints)

    core_rule_density, density_hints = _check_core_rule_density(body, skill_dir, len(lines))
    info["core_rule_density"] = core_rule_density
    hints.extend(density_hints)

    fails.extend(check_python_scripts(skill_dir))

    sec_fails, sec_warns = scan_security(skill_dir)
    fails.extend(sec_fails)
    warns.extend(sec_warns)

    if manifest_path is not None:
        m_fails, m_warns = check_eval_manifest(manifest_path)
        fails.extend(m_fails)
        warns.extend(m_warns)
        info["manifest_checked"] = str(manifest_path.resolve())

    status = "FAIL" if (fails or (strict and warns)) else "PASS"
    has_secret = any("secret" in f.lower() for f in fails)
    l1_pts = max(0.0, 2.0 - 0.7 * len(fails) - 0.2 * len(warns))
    score_10 = round((l1_pts / 2.0) * 10.0, 1)
    if score_10 >= 9.0:
        static_grade = "A"
    elif score_10 >= 8.0:
        static_grade = "B"
    elif score_10 >= 7.0:
        static_grade = "C"
    elif score_10 >= 6.0:
        static_grade = "D"
    else:
        static_grade = "F"

    if has_secret and static_grade in {"A", "B", "C"}:
        grade = "D (capped: security finding)"
    else:
        grade = f"{static_grade} (E0 Static-Only — runtime unverified)"

    fm_valid = (not fm_errors) and bool(name) and bool(desc)
    return {
        "status": status,
        "score_10": score_10,
        "static_grade": static_grade,
        "grade": grade,
        "evidence_level": "E0",
        "l1_pts": round(l1_pts, 2),
        "info": info,
        "fails": fails,
        "warns": warns,
        "hints": hints,
        "harness_compatibility": _harness_profile(fm_valid, len(desc), utf16_units),
    }


def _format_markdown(result: Dict[str, Any]) -> str:
    info = result["info"]
    lines = [
        f"# Skill Static Audit: `{info.get('name') or Path(info['skill_dir']).name}`",
        "",
        f"- **Score**: **{result['score_10']:.1f} / 10.0** (Grade: **{result['grade']}**, Layer 1: {result['l1_pts']:.2f}/2.00)",
        f"- **Evidence Level**: `{result.get('evidence_level', 'E0')}` (static scan only; run Layer 3 for behavioral lift)",
        f"- **OVERALL**: **{result['status']}** ({len(result['fails'])} fail(s), {len(result['warns'])} warn(s))",
        f"- **Path**: `{info['skill_dir']}`",
    ]
    if "skill_md_lines" in info:
        lines.append(
            f"- **SKILL.md**: {info['skill_md_lines']} lines | {info['skill_md_bytes']} bytes | ~{info['est_tokens']} est. tokens | description {info.get('description_len', 0)} chars ({info.get('description_utf16_units', 0)} UTF-16)"
        )
    hc = result.get("harness_compatibility") or {}
    if hc:
        hc_str = " | ".join(f"{k}: {v}" for k, v in hc.items())
        lines.append(f"- **Harnesses**: {hc_str}")
    lines.extend(["", "## Errors (`[FAIL]`)", ""])
    lines.extend([f"- [FAIL] {f}" for f in result["fails"]] or ["- None"])
    lines.extend(["", "## Warnings (`[WARN]`)", ""])
    lines.extend([f"- [WARN] {w}" for w in result["warns"]] or ["- None"])
    if result.get("hints"):
        lines.extend(["", "## Portability Hints (`[HINT]`)", ""])
        lines.extend([f"- [HINT] {h}" for h in result["hints"]])
    return "\n".join(lines) + "\n"


def scan_all_skills(skills_root: Path, strict: bool = False) -> Dict[str, Any]:
    """Scan all immediate subdirectories containing SKILL.md (including symlinks)."""
    entries: List[Dict[str, Any]] = []
    if not skills_root.is_dir():
        return {"root": str(skills_root.resolve()), "count": 0, "all_pass": False, "skills": []}

    for child in sorted(skills_root.iterdir(), key=lambda p: p.name.lower()):
        if child.name.startswith(".") or not child.is_dir():
            continue
        if not (child / "SKILL.md").is_file():
            continue
        res = validate_skill(child, strict=strict)
        entries.append(res)

    entries.sort(
        key=lambda r: (
            r["score_10"],
            -len(r["fails"]),
            -len(r["warns"]),
            (r["info"].get("name") or Path(r["info"]["skill_dir"]).name).lower(),
        )
    )
    all_pass = bool(entries) and all(r["status"] == "PASS" for r in entries)
    return {
        "root": str(skills_root.resolve()),
        "count": len(entries),
        "all_pass": all_pass,
        "skills": entries,
    }


def _format_scan_all_markdown(scan: Dict[str, Any]) -> str:
    lines = [
        f"# Skill Batch Static Audit (`{scan['root']}`)",
        "",
        f"- **Scanned**: {scan['count']} skill(s) | **Overall**: {'PASS' if scan['all_pass'] else 'FAIL'}",
        "",
        "| Skill | L1 Score | Static Grade | Status | Fails | Warns | Lines | Est. Tokens |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in scan["skills"]:
        info = r["info"]
        sname = info.get("name") or Path(info["skill_dir"]).name
        lines.append(
            f"| `{sname}` | {r['score_10']:.1f}/10.0 | {r['static_grade']} | {r['status']} "
            f"| {len(r['fails'])} | {len(r['warns'])} | {info.get('skill_md_lines', '-')} | {info.get('est_tokens', '-')} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate an Agent Skill directory or batch-scan a skills root.")
    parser.add_argument("skill_dir", help="Path to the skill directory (or skills root with --scan-all)")
    parser.add_argument("--scan-all", action="store_true", help="Batch-scan all child skill directories under skill_dir")
    parser.add_argument("--json", action="store_true", help="Output JSON report to stdout")
    parser.add_argument("--out", default="", help="Optional path to save UTF-8 JSON report")
    parser.add_argument("--out-md", default="", help="Optional path to save UTF-8 Markdown audit report")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as failures")
    parser.add_argument("--manifest", default="", help="Optional eval_manifest.json path for preflight prompt/template checks")
    args = parser.parse_args()

    target = Path(args.skill_dir)
    if args.scan_all:
        scan = scan_all_skills(target, strict=args.strict)
        if args.out:
            out_path = Path(args.out).resolve()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(scan, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.out_md:
            md_path = Path(args.out_md).resolve()
            md_path.parent.mkdir(parents=True, exist_ok=True)
            md_path.write_text(_format_scan_all_markdown(scan), encoding="utf-8")
        if args.json:
            print(json.dumps(scan, ensure_ascii=False, indent=2))
        else:
            print(_format_scan_all_markdown(scan))
        return 0 if scan["all_pass"] else 1

    manifest_p = Path(args.manifest).resolve() if args.manifest else None
    result = validate_skill(target, strict=args.strict, manifest_path=manifest_p)
    if args.out:
        out_path = Path(args.out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.out_md:
        md_path = Path(args.out_md).resolve()
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(_format_markdown(result), encoding="utf-8")

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        info = result["info"]
        print(f"=== Skill Static Validation: {info.get('name') or info['skill_dir']} ===")
        print(f"Score       : {result['score_10']:.1f} / 10.0 (Grade: {result['grade']})")
        print(f"Path        : {info['skill_dir']}")
        if "skill_md_lines" in info:
            print(f"SKILL.md    : {info['skill_md_lines']} lines | {info['skill_md_bytes']} bytes | ~{info['est_tokens']} est. tokens")
            print(f"Description : {info.get('description_len', 0)} chars ({info.get('description_utf16_units', 0)} UTF-16)")
        hc = result.get("harness_compatibility") or {}
        if hc:
            print("Harnesses   : " + " | ".join(f"{k}={v}" for k, v in hc.items()))
        for f in result["fails"]:
            print(f"  [FAIL] {f}")
        for w in result["warns"]:
            print(f"  [WARN] {w}")
        for h in result.get("hints", []):
            print(f"  [HINT] {h}")
        if not result["fails"] and not result["warns"]:
            print("  All checks passed cleanly.")
        print(f"\nOVERALL: {result['status']}")

    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
