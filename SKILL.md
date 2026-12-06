---
name: skill-eval
description: "Validate, benchmark, and regression-test Antigravity Agent Skills across static spec/security checks, trigger precision/recall, and cross-model On-vs-Off A/B trials using Antigravity transcripts. Use when auditing a SKILL.md before publishing, measuring token/time/pass-rate impact across models, or checking for regressions after editing a skill. Do not use for general software unit testing or non-skill prompt engineering."
license: MIT
compatibility: "Requires Python 3.8+ (standard library only). Designed for Antigravity workspaces on Windows, macOS, and Linux."
metadata:
  author: ethanchen-ai
  version: "1.4.0"
  category: agent-evaluation
  tags: [skill-eval, benchmark, validation, progressive-disclosure, regression-gate]
---

# Skill Eval

4-layer validation, 0–10 scoring, and cross-model benchmarking for Antigravity Agent Skills.
Methodology (`pass@k` vs `pass^k`, 10-point formula, model tiers, 9-dimension rubric): [references/eval-methodology.md](./references/eval-methodology.md) (read only when asked about methodology).
`SKILL_DIR` = `~/.gemini/config/skills/skill-eval`.

## Execution & Output Rules
- **Lead with the score**: Begin replies and reports with the **0.0–10.0 Score, Grade (A–F), and 1-sentence verdict**, then details.
- **Black-box CLIs**: Run `scripts/*.py` directly via shell—do **not** read script source files or `references/` unless debugging an error.

## Workflows

### 1. Static Spec, Links & Security Lint (Layer 1)
```powershell
python "SKILL_DIR/scripts/validate_skill.py" "TARGET_SKILL_DIR" --out "EVAL_DIR/layer1_lint.json" --out-md "EVAL_DIR/audit_report.md"
```
- Directly prints the **0–10 Layer 1 Score & Grade** and writes both JSON and Markdown audit reports (no need to call `summarize_eval.py` or manually re-scan files for Layer 1-only audits).
- Omit `--out` or `--out-md` when not needed. Fix all `[FAIL]` items before publishing.

### 2. Trigger Routing Eval (Layer 2)
Split ≥ 10 Positive/Negative queries 60/40, test **only** `name` + `description` (+ 3–5 distractors) for $k = 3$ trials, then score:
```powershell
python "SKILL_DIR/scripts/prepare_eval.py" split-triggers "triggers.json" --out-dir "EVAL_DIR/triggers"
python "SKILL_DIR/scripts/summarize_eval.py" score-triggers --truth "EVAL_DIR/triggers/test.json" --predictions "EVAL_DIR/triggers/predictions.json" --skill-name "TARGET_SKILL_NAME" --out "EVAL_DIR/layer2_trigger.json"
```

### 3. Cross-Model On-vs-Off A/B Benchmark (Layer 3)
Default: `flash_lite` vs `pro` × `Off` vs `On` × ≥ 2–3 tasks × $k = 3$ trials ($k = 5\text{--}10$ for release gates; switch UI model + `inherit` for exact model IDs).
```powershell
python "SKILL_DIR/scripts/prepare_eval.py" init-runs --template "EVAL_DIR/template" --out-dir "EVAL_DIR" --models flash_lite,pro --tasks T1,T2 --conditions Off,On --reps 3
```
Run one fresh subagent per `eval_manifest.json` row in its isolated `runs/<run_id>/`, record `ConvID`, and verify deterministically.

### 4. Metrics, 10-Point Report & Ratchet Gate (Layer 4)
```powershell
python "SKILL_DIR/scripts/summarize_eval.py" collect --manifest "EVAL_DIR/eval_manifest.json" --out "EVAL_DIR/results.csv"
python "SKILL_DIR/scripts/summarize_eval.py" report --csv "EVAL_DIR/results.csv" --lint-json "EVAL_DIR/layer1_lint.json" --trigger-json "EVAL_DIR/layer2_trigger.json" --baseline "EVAL_DIR/baseline_results.csv" --max-token-regression 0.20 --out "EVAL_DIR/report.md"
```
- Omit optional `--lint-json`, `--trigger-json`, or `--baseline` flags when not applicable. Compare Pass Rate ($\text{pass@}k$, $\text{pass}^k$) before tokens/latency.

## Guardrails
1. **Isolation**: Always use fresh subagents and isolated `runs/` directories.
2. **Untrusted Skills**: Inspect third-party `scripts/` before executing with write access.
3. **Fair Metrics**: Report Uncached Input, Cache Read, Output Tokens, Wall Time, and Tool Calls using Median (Min–Max).
