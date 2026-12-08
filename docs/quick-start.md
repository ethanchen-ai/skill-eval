# Quick evaluation guide

[繁體中文](#繁體中文)

## Replay the example

From the repository root, run `python examples/quick/replay.py`. The example reads a [task prompt](../examples/quick/prompts.json), creates isolated Off and On workspaces from the [input](../examples/quick/template/T1/input.txt), and checks each `result.txt` with [the verifier](../examples/quick/template/T1/verify.py). It replays sample outputs and synthetic Gemini CLI logs locally. Expect `IMPROVED`, `2/2`, and a 9.1% token reduction in the sample report.

### Sample report

| Synthetic replay | Skill Off | Skill On |
| --- | ---: | ---: |
| Sorted, unique output | Pass | Pass |
| Uncached input + output tokens | 1,100 | 1,000 |

Quick score **2/2**. Both outputs passed and Skill On used **9.1% fewer tokens**.

## Evaluate a skill with real sessions

For a fixed PNG provenance task that can be run in both Codex and Antigravity, see the [figure-provenance example](../examples/figure-provenance/README.md).

1. Replace `/path/to/skill` with the target skill directory. Choose an unused output directory such as `eval_out/live-quick`. The commands below use the sample sorting task to illustrate the workflow. For your own task, supply a prompt keyed by `T1`, inputs under `template/T1/`, and a verifier that checks the output and returns exit code 0 on success.

   ```sh
   python scripts/validate_skill.py /path/to/skill --out eval_out/live-quick/lint.json
   python scripts/prepare_eval.py init-runs --mode quick --template examples/quick/template --prompts-json examples/quick/prompts.json --skill-dir /path/to/skill --out-dir eval_out/live-quick --models selected --tasks T1 --verifier-cmd "python verify.py"
   ```

2. Open `eval_out/live-quick/eval_manifest.json`. For each run, start a fresh session in its `WorkDir` and submit its `ExecutorPrompt`. Use the same actual model and settings. Keep the target skill disabled or unavailable for Off and make the manifest's skill snapshot available for On. If your agent loads skills automatically, confirm Off cannot load the target. If you cannot verify isolation, pass `--invalid-comparison "Could not isolate the target skill"` to `quick-report`.
3. Set each run's `LogPath` to its saved session log. For Codex Quick scoring, use the native rollout JSONL containing the model and token usage. `collect` also accepts `codex exec --json` for token accounting. If `ActualModel` is missing, point `LogPath` to the same session's rollout and rerun `collect`. The collector also supports Claude Code, Gemini CLI and Antigravity (`transcript.jsonl`). On Antigravity, `ConvID` alone works when the brain directory is available. For Quick runs via `invoke_subagent`, record the returned ID and transcript path. Antigravity's `run_workflow` can dispatch Full trials.
   Review Off warnings for possible target-skill access. The check includes Gemini CLI tool-call arguments and Antigravity child sessions included in the run's token totals.

   ```sh
   python scripts/summarize_eval.py collect --manifest eval_out/live-quick/eval_manifest.json --harness auto --reverify --out eval_out/live-quick/quick_results.csv
   python scripts/summarize_eval.py quick-report --csv eval_out/live-quick/quick_results.csv --lint-json eval_out/live-quick/lint.json --out eval_out/live-quick/quick_report.md
   ```

   If you have no deterministic verifier, omit `--verifier-cmd` and pass `--quality-verdict unverified` to `quick-report`. Use `--force` on a reused output directory only if you intend to replace its `runs/`, `skill_snapshot/`, and `eval_manifest.json`.

For the Full command sequence, see [Full evaluation workflow](../references/full-workflow.md). See also the [evaluation methodology](../references/eval-methodology.md) and [benchmark results](./benchmark-example.md).

## 繁體中文

在專案根目錄執行 `python examples/quick/replay.py`。這個範例會建立關閉 Skill（Off）與開啟 Skill（On）兩個隔離工作目錄，用驗收腳本檢查排序結果，並讀取預先錄製的 Gemini CLI 模擬紀錄（完全離線、不消耗模型額度）。預期輸出為 `IMPROVED`、`2/2`，且 Token 用量減少 9.1%。

### 範例報告

| 離線模擬回放（排序去重任務） | 關閉 Skill | 開啟 Skill |
| --- | ---: | ---: |
| 輸出結果已排序且無重複 | 通過 | 通過 |
| 未快取輸入＋輸出 Token | 1,100 | 1,000 |

Quick 評分 **2/2**。關閉 Skill 與開啟 Skill 兩次執行的輸出均通過驗收，且開啟 Skill 後少用了 **9.1% Token**。

### 手動執行評測

若想不透過 Agent 自動調度、自行在終端機跑一次 Quick 評測，請從專案根目錄依序執行下列步驟：

1. 把 `/path/to/skill` 換成目標 Skill 的路徑，並指定一個尚未存在的輸出目錄（例如 `eval_out/live-quick`）。若要改測自己的任務，請在提示詞設定檔（`prompts.json`）中，用 `T1` 作為這道測試題的代號並寫入任務指令，將任務所需的輸入檔放在 `template/T1/`，同時放一份成功時回傳結束碼 `0` 的驗收腳本 `verify.py`。

   ```sh
   python scripts/validate_skill.py /path/to/skill --out eval_out/live-quick/lint.json
   python scripts/prepare_eval.py init-runs --mode quick --template examples/quick/template --prompts-json examples/quick/prompts.json --skill-dir /path/to/skill --out-dir eval_out/live-quick --models selected --tasks T1 --verifier-cmd "python verify.py"
   ```

2. 打開產出的評測清單（`eval_manifest.json`），在每筆執行紀錄指定的 `WorkDir` 目錄內，各開啟一個全新對話／執行環境並送出對應的 `ExecutorPrompt`。兩次測試必須使用相同模型與設定：關閉組（Off）必須確保無法載入目標 Skill，開啟組（On）則使用清單指定的 Skill 快照。若無法確認兩組之間完全隔離，請在產生報告時傳入 `--invalid-comparison "無法隔離目標 Skill"`，報告會標記為 `Inconclusive`。
3. 將各次對話紀錄的絕對路徑填入對應的 `LogPath`。Codex Quick 評分請使用含模型名稱與 token 用量的原生 rollout JSONL。`collect` 也能從 `codex exec --json` 統計 token；若缺少 `ActualModel`，將 `LogPath` 改為同一次對話的 rollout，再執行 `collect`。收集器也支援 Claude Code、Gemini CLI 與 Antigravity（`transcript.jsonl`）。Antigravity 若可定位 brain 目錄，只填 `ConvID` 即可；若透過 `invoke_subagent` 執行 Quick，可記下回傳的 ID 與紀錄路徑。
   檢查 Off 組疑似存取目標技能的警告。稽核範圍包含 Gemini CLI 的工具呼叫參數，以及已計入該次 token 總數的 Antigravity 子對話。

   ```sh
   python scripts/summarize_eval.py collect --manifest eval_out/live-quick/eval_manifest.json --harness auto --reverify --out eval_out/live-quick/quick_results.csv
   python scripts/summarize_eval.py quick-report --csv eval_out/live-quick/quick_results.csv --lint-json eval_out/live-quick/lint.json --out eval_out/live-quick/quick_report.md
   ```

4. 若沒有自動化驗收腳本，請在執行 `prepare_eval.py` 時省略 `--verifier-cmd`，並在執行 `quick-report` 時加上 `--quality-verdict unverified`。若要重複使用同一個輸出目錄，只有在確定要覆寫裡面的 `runs/`、`skill_snapshot/` 和 `eval_manifest.json` 時才加上 `--force`。

[Full 評測流程（英文）](../references/full-workflow.md) · [評測方法論](../references/eval-methodology.zh-TW.md) · [實測結果](./benchmark-example.zh-TW.md)
