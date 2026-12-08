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

Use Quick by default. Run the [Full workflow](./references/full-workflow.md) only on an explicit request for a comprehensive evaluation.

## Shared setup

- `SKILL_DIR` contains this file. `TARGET_SKILL_DIR` contains the skill under test. Choose a fresh `EVAL_DIR` outside both skill directories. Use `--force` only when intentionally replacing managed run outputs.
- Before model calls, confirm the host can isolate Off from the target skill, expose the snapshot to On, save supported logs with token usage, and retain outputs for the acceptance check. If a prerequisite is missing, identify it and report the comparison as inconclusive.
- Run the supplied CLIs directly. Inspect third-party scripts before granting write access. Read implementation source when debugging.

## Quick Evaluation Workflow (Default)

1. **Gate — Require User-Supplied Data & Confirmation**: Do not invent or auto-select tasks from the skill's examples or purpose.
   - **If missing**: If the user did not provide the task prompt and required input data/files, stop immediately and reply: `Please provide the required evaluation data for the skill; this skill only calculates scores.`
   - **Before running**: List the **Inputs** (files/materials), **Task** (exact prompt/action), and **Acceptance Criteria** (if omitted by the user, propose concrete pass/fail criteria — or mark as `unverified` if they only want token comparison), and wait for the user to confirm before creating `EVAL_DIR` or running commands.
2. **Static Audit (no LLM call)**:
   ```powershell
   python "SKILL_DIR/scripts/validate_skill.py" "TARGET_SKILL_DIR" --out "EVAL_DIR/layer1_lint.json"
   ```
3. **Prepare and run Off vs. On (2 isolated runs total)**. Put task inputs and `verify.py` in `EVAL_DIR/template/T1/`. Map `T1` to the exact task prompt in `EVAL_DIR/prompts.json`. Omit `--verifier-cmd` if no deterministic verifier is available.
   ```powershell
   python "SKILL_DIR/scripts/prepare_eval.py" init-runs --mode quick --template "EVAL_DIR/template" --prompts-json "EVAL_DIR/prompts.json" --skill-dir "TARGET_SKILL_DIR" --out-dir "EVAL_DIR" --models selected --tasks T1 --verifier-cmd "python verify.py"
   ```
   Execute each manifest entry's `ExecutorPrompt` in its `WorkDir` using separate clean sessions with the same model and settings. Set `LogPath` to each session's absolute log path. For Codex Quick scoring, use each session's native rollout JSONL to verify its model and token counts. On Antigravity, you can invoke `self` subagents and record each returned `conversationId` in `ConvID` and its `transcript.jsonl` in `LogPath`. Review any Off tool-call warnings from `collect`. If the environment cannot reliably toggle the target Skill, report the limitation with `quick-report --invalid-comparison`.
4. **Verify & Collect Deterministically**: Prioritize deterministic verifiers (files, schemas, exit codes) over LLM judging. Verifier commands are split into arguments and run without a shell, in the run workdir, with a 120-second default timeout. If no deterministic verifier is available, pass `--quality-verdict unverified` to `quick-report`.
   ```powershell
   python "SKILL_DIR/scripts/summarize_eval.py" collect --manifest "EVAL_DIR/eval_manifest.json" --harness auto --reverify --verifier-timeout 120 --out "EVAL_DIR/quick_results.csv"
   python "SKILL_DIR/scripts/summarize_eval.py" quick-report --csv "EVAL_DIR/quick_results.csv" --lint-json "EVAL_DIR/layer1_lint.json" --out "EVAL_DIR/quick_report.md"
   ```
5. **Conditional Feedback**: Report deterministic results first. Only request extra LLM diagnosis if the user asks, `Skill On` fails, or `Skill On` uses ≥ 5% more tokens without quality gain.

Report `Overall` and `Quick Score` first (0–2 or Inconclusive), followed by the observed Off/On outcomes and uncached input plus output tokens. Report cache reads separately. Whenever the report references task IDs (such as `T1`, `T2`), define each task ID upfront (its input and goal) before showing tables or scores. Keep Quick conclusions scoped to this task. Reserve 10-point scores and badges for complete Full evaluations.

[Scoring rules](./references/modes.md) · [Methodology](./references/eval-methodology.md) · [方法論](./references/eval-methodology.zh-TW.md) · [Badges](./references/badges.md) · [徽章](./references/badges.zh-TW.md)
