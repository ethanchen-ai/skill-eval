---
name: skill-eval
description: "Use when auditing, benchmarking, or measuring Token-ROI of workflow-oriented Agent Skills (SKILL.md) with verifiable outputs. Defaults to low-token Quick Evaluation (static audit + 1 task Off/On A/B test, 0-2 score), with full 4-layer cross-model benchmarking available on explicit request. Do not use for creative/subjective skills, cloud/API billing FinOps, or general software unit testing."
license: MIT
compatibility: "Requires Python 3.8+ (standard library only). Supports Antigravity, Claude Code, Codex, and Gemini CLI logs on Windows, macOS, and Linux."
metadata:
  author: ethanchen-ai
  version: "2.2.0"
  category: agent-evaluation
  tags: [skill-eval, token-roi, quota-efficiency, benchmark, validation, regression-gate]
---

# Skill Eval

Evaluate **workflow-oriented Agent Skills** with verifiable outputs.
- **Default (`Quick Evaluation`)**: 1 model × 1 representative task × `Off/On` (2 runs total, 1 rep, no subagent fan-out, no trigger routing, `0–2` score or `Inconclusive`, no Full badge).
- **Opt-in (`Full Evaluation`)**: Run **only** when the user explicitly requests a full/comprehensive evaluation (`E0–E2` 0–10 score, trigger routing, cross-model tiers, k≥3 reps, badges).

Mode details: [references/modes.md](./references/modes.md). Methodology: [references/eval-methodology.md](./references/eval-methodology.md) | [繁體中文](./references/eval-methodology.zh-TW.md). Badges (Full only): [references/badges.md](./references/badges.md) | [繁體中文](./references/badges.zh-TW.md). (Read `references/` only when needed.)
`SKILL_DIR` = the directory containing this `SKILL.md`.

## Execution Rules
- **Default to Quick**: Never launch Full Evaluation, multi-model matrices, trigger routing, or subagent fan-outs unless the user explicitly asks for a full evaluation.
- **Black-box CLIs**: Run `scripts/*.py` directly via shell—do **not** read script source files unless debugging an error.
- **Quick Lead**: Start Quick replies with `**Overall: <VERDICT>**` and `**Quick Score: <X/2 | Inconclusive>**` (never convert Quick scores to `0–10` or generate Full badges).
- **Full Lead**: Start Full replies with **0.0–10.0 Score, Grade (`A–F` + Evidence `E0–E2`), and 1-sentence verdict**.

## Quick Evaluation Workflow (Default)

1. **Static Audit (no LLM call)**:
   ```powershell
   python "SKILL_DIR/scripts/validate_skill.py" "TARGET_SKILL_DIR" --out "EVAL_DIR/layer1_lint.json"
   ```
2. **Select One Representative Task**: Priority: (1) user-supplied task, (2) task from the Skill's examples, (3) task derived from the Skill's documented purpose. Prefer objectively verifiable outputs. If acceptance criteria are missing, ask the user before proceeding; do not fabricate success.
3. **Prepare & Run Off vs. On (2 isolated runs total)**:
   ```powershell
   python "SKILL_DIR/scripts/prepare_eval.py" init-runs --mode quick --template "EVAL_DIR/template" --skill-dir "TARGET_SKILL_DIR" --out-dir "EVAL_DIR" --models selected --tasks T1 --verifier-cmd "python VERIFY.py --task {task} --work-dir {work_dir}"
   ```
   Execute `Off` (`r01`) and `On` (`r02`) in separate, clean contexts using the same model, task input, and environment (no cross-contamination). If the environment cannot reliably toggle the target Skill, report the limitation and mark `Inconclusive`.
4. **Verify & Collect Deterministically**: Prioritize deterministic verifiers (files, schemas, exit codes) over LLM judging. If no deterministic verifier is available, pass `--quality-verdict unverified` to `quick-report`.
   ```powershell
   python "SKILL_DIR/scripts/summarize_eval.py" collect --manifest "EVAL_DIR/eval_manifest.json" --harness auto --reverify --out "EVAL_DIR/quick_results.csv"
   python "SKILL_DIR/scripts/summarize_eval.py" quick-report --csv "EVAL_DIR/quick_results.csv" --lint-json "EVAL_DIR/layer1_lint.json" --out "EVAL_DIR/quick_report.md"
   ```
5. **Conditional Feedback**: Report deterministic results first. Only request extra LLM diagnosis if the user asks, `Skill On` fails, or `Skill On` uses ≥ 5% more tokens without quality gain.

## Full Evaluation Workflow (Opt-In Only)

Run only when explicitly requested by the user:
1. **Layer 1 (`E0`)**: `python "SKILL_DIR/scripts/validate_skill.py" "TARGET_SKILL_DIR" --out "EVAL_DIR/layer1_lint.json" --out-md "EVAL_DIR/audit_report.md"`
2. **Layer 2 (`E1`)**:
   ```powershell
   python "SKILL_DIR/scripts/prepare_eval.py" split-triggers "triggers.json" --out-dir "EVAL_DIR/triggers"
   python "SKILL_DIR/scripts/prepare_eval.py" build-triggers --triggers "EVAL_DIR/triggers/test.json" --skill-dir "TARGET_SKILL_DIR" --out-dir "EVAL_DIR/triggers/prompts"
   python "SKILL_DIR/scripts/summarize_eval.py" score-triggers --truth "EVAL_DIR/triggers/test.json" --predictions "EVAL_DIR/triggers/predictions.json" --skill-name "TARGET_SKILL_NAME" --out "EVAL_DIR/layer2_trigger.json"
   ```
3. **Layer 3 (`E2`)**:
   ```powershell
   python "SKILL_DIR/scripts/prepare_eval.py" init-runs --template "EVAL_DIR/template" --skill-dir "TARGET_SKILL_DIR" --out-dir "EVAL_DIR" --models flash_lite,pro --tasks T1,T2 --conditions Off,On --reps 3 --verifier-cmd "python VERIFY.py --task {task} --work-dir {work_dir}"
   ```
   Dispatch isolated subagents (returning compact structured JSON `{run_id, condition, model, task_id, passed, uncached_input, output, cache_read, wall_time_seconds}` rather than full transcripts) via `invoke_subagent` or `scripts/run_eval_workflow.py`.
4. **Layer 4**:
   ```powershell
   python "SKILL_DIR/scripts/summarize_eval.py" collect --manifest "EVAL_DIR/eval_manifest.json" --harness auto --reverify --out "EVAL_DIR/results.csv" --out-diagnostics "EVAL_DIR/optimizer_feedback.json"
   python "SKILL_DIR/scripts/summarize_eval.py" report --csv "EVAL_DIR/results.csv" --lint-json "EVAL_DIR/layer1_lint.json" --trigger-json "EVAL_DIR/layer2_trigger.json" --baseline "EVAL_DIR/baseline_results.csv" --baseline-skill "BASELINE_SKILL_DIR" --candidate-skill "TARGET_SKILL_DIR" --history-tsv "EVAL_DIR/history.tsv" --out "EVAL_DIR/report.md"
   ```

## Guardrails
1. **Isolation**: Always use clean contexts, `--skill-dir` snapshots, per-task `template/<TaskID>/`, and isolated `runs/` workdirs.
2. **Untrusted Skills**: Inspect third-party `scripts/` before executing with write access.
3. **Honest Reporting**: Never convert Quick `0–2` to Full `0–10`, never emit Full badges for Quick runs, and never combine `Cache Read` into `Uncached Input + Output`.
