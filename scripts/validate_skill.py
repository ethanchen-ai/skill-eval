#!/usr/bin/env python3
"""
Layer 1 Static Spec, Link Integrity & Security Validator for Antigravity Agent Skills.

Zero external dependencies (Python 3.8+ standard library only).

Usage:
  python validate_skill.py <skill_dir> [--json] [--strict]
"""

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple


NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
RESERVED_NAMES = {"anthropic-helper", "claude-tools", "skill", "default", "test"}
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")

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


def validate_skill(skill_dir: Path, strict: bool = False) -> Dict[str, Any]:
    fails: List[str] = []
    warns: List[str] = []
    info: Dict[str, Any] = {"skill_dir": str(skill_dir.resolve())}

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        fails.append("Missing required SKILL.md at skill root.")
        return {"status": "FAIL", "info": info, "fails": fails, "warns": warns}

    raw = skill_md.read_text(encoding="utf-8", errors="replace")
    lines = raw.splitlines()
    est_tokens = max(1, len(raw) // 4)
    info["skill_md_lines"] = len(lines)
    info["skill_md_bytes"] = len(raw.encode("utf-8"))
    info["est_tokens"] = est_tokens

    if len(lines) > 500:
        fails.append(f"SKILL.md has {len(lines)} lines (> 500 line limit). Move detail into references/.")
    elif len(lines) > 250:
        warns.append(f"SKILL.md has {len(lines)} lines (> 250 recommended). Consider progressive disclosure.")

    fm, body, fm_errors = parse_frontmatter(raw)
    fails.extend(fm_errors)

    name = str(fm.get("name", "")).strip()
    desc = str(fm.get("description", "")).strip()
    info["name"] = name
    info["description_len"] = len(desc)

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
        if len(desc) < 40:
            warns.append(f"Description is very short ({len(desc)} chars); include concrete trigger cues.")
        desc_lower = desc.lower()
        if not any(kw in desc_lower for kw in ("use when", "use for", "use this", "when ", "triggered")):
            warns.append("Description lacks explicit trigger condition (e.g., 'Use when...').")
        if not any(kw in desc_lower for kw in ("do not use", "don't use", "not for", "avoid")):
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

    fails.extend(check_python_scripts(skill_dir))

    sec_fails, sec_warns = scan_security(skill_dir)
    fails.extend(sec_fails)
    warns.extend(sec_warns)

    status = "FAIL" if (fails or (strict and warns)) else "PASS"
    has_secret = any("secret" in f.lower() for f in fails)
    l1_pts = max(0.0, 2.0 - 0.7 * len(fails) - 0.2 * len(warns))
    score_10 = round((l1_pts / 2.0) * 10.0, 1)
    if score_10 >= 9.0:
        grade = "A"
    elif score_10 >= 8.0:
        grade = "B"
    elif score_10 >= 7.0:
        grade = "C"
    elif score_10 >= 6.0:
        grade = "D"
    else:
        grade = "F"
    if has_secret and grade in {"A", "B", "C"}:
        grade = "D (capped: security finding)"
    return {
        "status": status,
        "score_10": score_10,
        "grade": grade,
        "l1_pts": round(l1_pts, 2),
        "info": info,
        "fails": fails,
        "warns": warns,
    }


def _format_markdown(result: Dict[str, Any]) -> str:
    info = result["info"]
    lines = [
        f"# Skill Static Audit: `{info.get('name') or Path(info['skill_dir']).name}`",
        "",
        f"- **Score**: **{result['score_10']:.1f} / 10.0** (Grade: **{result['grade']}**, Layer 1: {result['l1_pts']:.2f}/2.00)",
        f"- **OVERALL**: **{result['status']}** ({len(result['fails'])} fail(s), {len(result['warns'])} warn(s))",
        f"- **Path**: `{info['skill_dir']}`",
    ]
    if "skill_md_lines" in info:
        lines.append(
            f"- **SKILL.md**: {info['skill_md_lines']} lines | {info['skill_md_bytes']} bytes | ~{info['est_tokens']} est. tokens | description {info.get('description_len', 0)} chars"
        )
    lines.extend(["", "## Errors (`[FAIL]`)", ""])
    lines.extend([f"- [FAIL] {f}" for f in result["fails"]] or ["- None"])
    lines.extend(["", "## Warnings (`[WARN]`)", ""])
    lines.extend([f"- [WARN] {w}" for w in result["warns"]] or ["- None"])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate an Antigravity Agent Skill directory.")
    parser.add_argument("skill_dir", help="Path to the skill directory containing SKILL.md")
    parser.add_argument("--json", action="store_true", help="Output JSON report to stdout")
    parser.add_argument("--out", default="", help="Optional path to save UTF-8 JSON report")
    parser.add_argument("--out-md", default="", help="Optional path to save UTF-8 Markdown audit report")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as failures")
    args = parser.parse_args()

    result = validate_skill(Path(args.skill_dir), strict=args.strict)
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
            print(f"Description : {info.get('description_len', 0)} chars")
        for f in result["fails"]:
            print(f"  [FAIL] {f}")
        for w in result["warns"]:
            print(f"  [WARN] {w}")
        if not result["fails"] and not result["warns"]:
            print("  All checks passed cleanly.")
        print(f"\nOVERALL: {result['status']}")

    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
