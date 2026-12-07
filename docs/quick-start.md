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

1. Replace `/path/to/skill` with the target skill directory. Choose an unused output directory such as `eval_out/live-quick`. The commands below use the sample sorting task to illustrate the workflow. For your own task, supply a prompt keyed by `T1`, inputs under `template/T1/`, and a verifier that checks the output and returns exit code 0 on success.

   ```sh
   python scripts/validate_skill.py /path/to/skill --out eval_out/live-quick/lint.json
   python scripts/prepare_eval.py init-runs --mode quick --template examples/quick/template --prompts-json examples/quick/prompts.json --skill-dir /path/to/skill --out-dir eval_out/live-quick --models selected --tasks T1 --verifier-cmd "python verify.py"
   ```

2. Open `eval_out/live-quick/eval_manifest.json`. For each run, start a fresh session in its `WorkDir` and submit its `ExecutorPrompt`. Use the same actual model and settings. Keep the target skill disabled or unavailable for Off and make the manifest's skill snapshot available for On. If your agent loads skills automatically, confirm Off cannot load the target. If you cannot verify isolation, pass `--invalid-comparison "Could not isolate the target skill"` to `quick-report`.
3. Add the absolute path of each saved session log to that run's `LogPath` in the manifest. The collector reads Antigravity, Claude Code, Codex, and Gemini CLI logs. For Antigravity you can set `ConvID` instead if the collector can locate its brain directory. Antigravity's `run_workflow` can dispatch Full trials. Manual sessions work with any supported log format.

   ```sh
   python scripts/summarize_eval.py collect --manifest eval_out/live-quick/eval_manifest.json --harness auto --reverify --out eval_out/live-quick/quick_results.csv
   python scripts/summarize_eval.py quick-report --csv eval_out/live-quick/quick_results.csv --lint-json eval_out/live-quick/lint.json --out eval_out/live-quick/quick_report.md
   ```

   If you have no deterministic verifier, omit `--verifier-cmd` and pass `--quality-verdict unverified` to `quick-report`. Use `--force` on a reused output directory only if you intend to replace its `runs/`, `skill_snapshot/`, and `eval_manifest.json`.

For the Full command sequence, see [Full evaluation workflow](../references/full-workflow.md). See also the [evaluation methodology](../references/eval-methodology.md) and [benchmark results](./benchmark-example.md).

## 繁體中文

在專案根目錄執行 `python examples/quick/replay.py`。範例會建立 Off 和 On 工作目錄，以驗收程式檢查排序結果，並收集合成的 Gemini CLI 日誌。範例不用呼叫模型，預期輸出 `IMPROVED`、`2/2`，Token 減少 9.1%。

### 範例報告

| 合成日誌回放 | 關閉 Skill | 開啟 Skill |
| --- | ---: | ---: |
| 輸出已排序且無重複 | 通過 | 通過 |
| 未快取輸入＋輸出 Token | 1,100 | 1,000 |

Quick 評分 **2/2**。兩份輸出均通過驗收，開啟 Skill 後少用 **9.1% Token**。

### 手動執行評測

從專案根目錄依序執行下列步驟。

1. 把 `/path/to/skill` 換成目標 Skill 路徑，選擇新的輸出目錄。若改測自己的任務，在提示詞 JSON 中以 `T1` 為鍵，將任務輸入放在 `template/T1/`，並提供成功時回傳 0 的驗收程式。

   ```sh
   python scripts/validate_skill.py /path/to/skill --out eval_out/live-quick/lint.json
   python scripts/prepare_eval.py init-runs --mode quick --template examples/quick/template --prompts-json examples/quick/prompts.json --skill-dir /path/to/skill --out-dir eval_out/live-quick --models selected --tasks T1 --verifier-cmd "python verify.py"
   ```

2. 根據 `eval_manifest.json`，在每筆 `WorkDir` 開啟全新工作階段並送出 `ExecutorPrompt`。使用相同模型和設定。Off 必須停用目標 Skill，On 則使用清單指定的 Skill 快照。無法確認隔離時，將原因傳給 `quick-report --invalid-comparison`，結果會標記為 `Inconclusive`。
3. 將兩份本機日誌的絕對路徑分別填入清單的 `LogPath`，再執行 `collect` 和 `quick-report`。支援 Antigravity、Claude Code、Codex 和 Gemini CLI 的日誌。Antigravity 若可定位 brain 目錄，也可用 `ConvID` 收集日誌。

   ```sh
   python scripts/summarize_eval.py collect --manifest eval_out/live-quick/eval_manifest.json --harness auto --reverify --out eval_out/live-quick/quick_results.csv
   python scripts/summarize_eval.py quick-report --csv eval_out/live-quick/quick_results.csv --lint-json eval_out/live-quick/lint.json --out eval_out/live-quick/quick_report.md
   ```

4. 若沒有可重複執行的驗收程式，省略 `--verifier-cmd` 並加上 `quick-report --quality-verdict unverified`。重用輸出目錄時，只有在確定要替換 `runs/`、`skill_snapshot/` 和 `eval_manifest.json` 時才使用 `--force`。

[Full 評測流程（英文）](../references/full-workflow.md) · [評測方法論](../references/eval-methodology.zh-TW.md) · [實測結果](./benchmark-example.zh-TW.md)
