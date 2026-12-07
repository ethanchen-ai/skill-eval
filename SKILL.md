---
name: skill-eval
description: "Validate, benchmark, and measure Token-ROI of workflow-oriented Agent Skills (SKILL.md) with verifiable outputs across static/harness checks, neighbor-aware trigger F1, and cross-model On-vs-Off A/B trials. Use when auditing a workflow SKILL.md, measuring subscription quota savings (Pass-Only Tokens, ETPS, Quota Stretch, Model Downgrade Savings), or gating version regressions. Do not use for creative/subjective skills (writing articles, slide styling, copywriting/polishing), cloud/API billing FinOps, or general software unit testing."
license: MIT
compatibility: "Requires Python 3.8+ (standard library only). Supports Antigravity, Claude Code, Codex, and Gemini CLI logs on Windows, macOS, and Linux."
metadata:
  author: ethanchen-ai
  version: "2.0.0"
  category: agent-evaluation
  tags: [skill-eval, token-roi, quota-efficiency, benchmark, validation, regression-gate]
---

# Skill Eval

4-layer validation, `E0–E2` evidence-gated 0–10 scoring, and subscription quota Token-ROI profiling for **workflow-oriented Agent Skills** (verifiable tasks where a crisp skill cuts retries/tokens or lets a lightweight model replace a frontier model).
Methodology (`E0–E3`, Pass-Only Tokens, `ETPS`, `Quota Stretch`, `Model Downgrade Savings`, read-only regression gate): [references/eval-methodology.md](./references/eval-methodology.md) | [繁體中文](./references/eval-methodology.zh-TW.md) (read only when asked about methodology).
`SKILL_DIR` = `~/.gemini/config/skills/skill-eval`.

## Execution & Output Rules
- **Lead with the score**: Begin replies with the **0.0–10.0 Score, Grade (`A–F` + Evidence Level `E0–E2`), and 1-sentence verdict**, then details.
- **Black-box CLIs**: Run `scripts/*.py` directly via shell—do **not** read script source files or `references/` unless debugging an error.

## Workflows

### 1. Static, Cross-Harness & Batch Audit (Layer 1 — `E0`)
```powershell
python "SKILL_DIR/scripts/validate_skill.py" "TARGET_SKILL_DIR" --out "EVAL_DIR/layer1_lint.json" --out-md "EVAL_DIR/audit_report.md"
python "SKILL_DIR/scripts/validate_skill.py" "SKILLS_ROOT_DIR" --scan-all --out-md "EVAL_DIR/batch_audit.md"
```

### 2. Neighbor-Aware Trigger Routing Eval (Layer 2 — `E1`)
Split ≥ 10 Positive/Negative queries 60/40, build distractor-packed router prompts, run $k = 3$ trials, then score confusion:
```powershell
python "SKILL_DIR/scripts/prepare_eval.py" split-triggers "triggers.json" --out-dir "EVAL_DIR/triggers"
python "SKILL_DIR/scripts/prepare_eval.py" build-triggers --triggers "EVAL_DIR/triggers/test.json" --skill-dir "TARGET_SKILL_DIR" --out-dir "EVAL_DIR/triggers/prompts"
python "SKILL_DIR/scripts/summarize_eval.py" score-triggers --truth "EVAL_DIR/triggers/test.json" --predictions "EVAL_DIR/triggers/predictions.json" --skill-name "TARGET_SKILL_NAME" --out "EVAL_DIR/layer2_trigger.json"
```

### 3. Isolated Cross-Model A/B Eval (Layer 3 — `E2`)
Default: `flash_lite` vs `pro` × `Off` vs `On` × ≥ 2–3 verifiable tasks × $k = 3$ trials ($k = 5\text{--}10$ for release gates). Pass `--skill-dir` to snapshot cleanly (strips `evals/`/`tests/`):
```powershell
python "SKILL_DIR/scripts/prepare_eval.py" init-runs --template "EVAL_DIR/template" --skill-dir "TARGET_SKILL_DIR" --out-dir "EVAL_DIR" --models flash_lite,pro --tasks T1,T2 --conditions Off,On --reps 3
```
Run one fresh subagent per `eval_manifest.json` row using its `ExecutorPrompt` in `WorkDir`, then record `ConvID` (and run `--verifier-cmd` during `collect`).

### 4. Multi-Harness Collect, Token-ROI Report & Size Ratchet (Layer 4)
```powershell
python "SKILL_DIR/scripts/summarize_eval.py" collect --manifest "EVAL_DIR/eval_manifest.json" --harness auto --out "EVAL_DIR/results.csv" --out-diagnostics "EVAL_DIR/optimizer_feedback.json"
python "SKILL_DIR/scripts/summarize_eval.py" report --csv "EVAL_DIR/results.csv" --lint-json "EVAL_DIR/layer1_lint.json" --trigger-json "EVAL_DIR/layer2_trigger.json" --baseline "EVAL_DIR/baseline_results.csv" --baseline-skill "BASELINE_SKILL_DIR" --candidate-skill "TARGET_SKILL_DIR" --history-tsv "EVAL_DIR/history.tsv" --out "EVAL_DIR/report.md"
```
Optional Shields.io badge outputs on `report` (via `scripts/publish_badge.py`): add `--badge-json "EVAL_DIR/skill-eval-badge.json" --repo "owner/repo"` for zero-backend static JSON, or `--publish --repo "owner/repo" --skill-md "TARGET_SKILL_DIR/SKILL.md"` (uses your own `SKILL_EVAL_PUBLISH_URL` + `SKILL_EVAL_PUBLISH_SECRET` env vars) for an immutable Worker report.

## Guardrails
1. **Isolation**: Always use fresh subagents, clean snapshots (`--skill-dir`), and isolated `runs/` workdirs.
2. **Untrusted Skills**: Inspect third-party `scripts/` before executing with write access.
3. **Fair Metrics**: Compare Pass Rate ($\text{pass@}k$, $\text{pass}^k$, Hake $g$) and **Pass-Only / ETPS (`Quota Stretch`)** before raw token medians.
