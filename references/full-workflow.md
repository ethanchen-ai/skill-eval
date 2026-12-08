# Full evaluation workflow

Use the shared setup in SKILL.md. Lead the final response with the 0-10 score, grade, evidence level, and a one-sentence verdict. Whenever the report references task IDs (such as `T1`, `T2`), define each task ID upfront (its input and goal) before showing tables or scores.

**Gate — Require User-Supplied Data & Confirmation**:
- **If missing**: If the user did not supply triggers and task inputs/prompts, stop immediately and reply: `Please provide the required evaluation data for the skill; this skill only calculates scores.`
- **Before running**: List the **Inputs** (files/materials), **Tasks** (exact prompts/actions), and **Acceptance Criteria** (if omitted by the user, propose concrete pass/fail criteria for confirmation), and wait for the user to confirm before creating `EVAL_DIR` or running commands.

1. **Layer 1 (`E0`)**: `python "SKILL_DIR/scripts/validate_skill.py" "TARGET_SKILL_DIR" --out "EVAL_DIR/layer1_lint.json" --out-md "EVAL_DIR/audit_report.md"`
2. **Layer 2 (`E1`)**:
   Prepare `triggers.json` with positive and negative queries. Each entry in the JSON array needs a unique `id`, a `prompt`, and a boolean `should_trigger`.
   ```powershell
   python "SKILL_DIR/scripts/prepare_eval.py" split-triggers "triggers.json" --out-dir "EVAL_DIR/triggers"
   python "SKILL_DIR/scripts/prepare_eval.py" build-triggers --triggers "EVAL_DIR/triggers/test.json" --skill-dir "TARGET_SKILL_DIR" --out-dir "EVAL_DIR/triggers/prompts"
   ```
   Run each generated `trial_*_router_prompt.md` in a fresh session with only that prompt. Check that every query ID has a choice (skill name or `none`). Save the returned objects as one JSON array in `EVAL_DIR/triggers/predictions.json`, one object per trial, then score them.
   ```powershell
   python "SKILL_DIR/scripts/summarize_eval.py" score-triggers --truth "EVAL_DIR/triggers/test.json" --predictions "EVAL_DIR/triggers/predictions.json" --skill-name "TARGET_SKILL_NAME" --out "EVAL_DIR/layer2_trigger.json"
   ```
3. **Prepare the task matrix (`E2`)**. For each task ID, create `EVAL_DIR/template/<TaskID>/` containing its inputs and a `verify.py` that exits 0 when the acceptance criteria are met. Map each ID to its exact prompt in `EVAL_DIR/prompts.json`. For a sorting skill, for example:

   | ID | Prompt | Acceptance check |
   | --- | --- | --- |
   | T1 | Sort input.txt alphabetically and write every line to result.txt. | Exact order and duplicate count match the expected file. |
   | T2 | Write unique lines from input.txt to result.txt in first-seen order. | First occurrences match the expected file in order. |

   Use tasks appropriate to the target. Keep input, prompt, model and settings fixed within each Off/On pair. Select two available model tiers and run at least three repetitions per condition.
   ```powershell
   python "SKILL_DIR/scripts/prepare_eval.py" init-runs --mode full --prompts-json "EVAL_DIR/prompts.json" --template "EVAL_DIR/template" --skill-dir "TARGET_SKILL_DIR" --out-dir "EVAL_DIR" --models flash_lite,pro --tasks T1,T2 --conditions Off,On --reps 3 --verifier-cmd "python verify.py"
   ```
   For each manifest row, execute its `ExecutorPrompt` in a fresh session in its `WorkDir` with the model for its tier. Keep the resulting files there for verification.

   - **Antigravity**. Invoke `scripts/run_eval_workflow.py` through `run_workflow` with the absolute manifest path in `Args.manifest`. It saves returned conversation IDs in the corresponding rows. Check each `ConvID` resolves to the run log.
   - **Other supported sessions, or missing IDs**. Match each session to its `RunID` and set that row's `LogPath` to the absolute session log path in `eval_manifest.json`.

4. **Layer 4**:
   ```powershell
   python "SKILL_DIR/scripts/summarize_eval.py" collect --manifest "EVAL_DIR/eval_manifest.json" --harness auto --reverify --verifier-timeout 120 --out "EVAL_DIR/results.csv" --out-diagnostics "EVAL_DIR/optimizer_feedback.json"
   python "SKILL_DIR/scripts/summarize_eval.py" report --csv "EVAL_DIR/results.csv" --lint-json "EVAL_DIR/layer1_lint.json" --trigger-json "EVAL_DIR/layer2_trigger.json" --out "EVAL_DIR/report.md"
   ```
   For a regression check against an earlier evaluation, add `--baseline`, `--baseline-skill`, and `--candidate-skill` with the corresponding CSV and skill directories.
