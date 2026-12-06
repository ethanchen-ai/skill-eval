# skill-eval

[English](./README.md) | **繁體中文**

一個 **以 Antigravity 為主（Antigravity-first）** 的 Agent Skill 與零依賴 Python CLI 工具，用來**量化評估安裝一個 Skill 後，對 AI Agent 消耗 Token 的效益、時間花費與任務成功率**。

![skill-eval concept](./assets/concept_eval.jpg)

## 為什麼需要這個工具？

安裝每個 Skill 都會增加 Context 負擔（載入 `SKILL.md`）。`skill-eval` 透過跨模型、隔離執行的 **Skill OFF vs. Skill ON** 對照實驗（$k \ge 3$），用真實數據回答：**裝這個 Skill 到底省不省 Token、省不省時間？**

- **先驗成功率，再比成本**：先確認輸出正確（$\text{pass@}k$、$\text{pass}^k$），避免模型「快速做錯」反而看起來很省 Token。
- **完整 Token 與耗時拆解**：記錄 Uncached Input、Cache Read、Output Tokens、總耗時與 Tool Calls（以中位數與區間呈現）。
- **4 層驗證流程**：靜態資安檢查、觸發精確率 F1、跨模型 A/B 實測、0–10 總分與防退化閘門（Ratchet Gate）。

## 實測案例（[`figure-provenance`](https://github.com/ethanchen-ai/figure-provenance)，24 次獨立測試）

| 模型層級 | 任務 | 成功率 (Off → On) | 總 Token 中位數 | Output Tokens | 耗時中位數 |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Flash-Lite** | T1 無損嵌入 | 0% → **100%** | 39,401 → **21,408 (-46%)** | 1,699 → **583 (-66%)** | 17.0s → **8.0s (-53%)** |
| **Flash-Lite** | T4 無損清除 | 33% → **100%** | 18,241* → **22,357** | 699* → **482 (-31%)** | 8.0s* → **7.0s** |
| **Pro** | T1 無損嵌入 | 100% → **100%** | 85,802 → **44,957 (-48%)** | 24,060 → **7,067 (-71%)** | 157.0s → **50.0s (快 3.1 倍)** |
| **Pro** | T4 無損清除 | 100% → **100%** | 87,745 → **68,058 (-22%)** | 29,271 → **10,640 (-64%)** | 157.0s → **70.0s (快 2.2 倍)** |

*\*Flash-Lite T4 Off 組有 2/3 因有損重存 JPG 而快速失敗；唯一成功那次耗時 **20.0s**、消耗 **37,526 tokens**。*

## 平台支援說明

各家平台的 Subagent 呼叫機制與 Log 格式不同，因此本工具定位為 **Antigravity-first**：
- **Antigravity（完整自動化）**：原生支援 Subagent 隔離測試與 `summarize_eval.py collect` 自動解析 `transcript.jsonl`。
- **其他平台（Claude Code / Gemini CLI / Codex / Cursor）**：`validate_skill.py`、`prepare_eval.py`、`score-triggers` 與 `report` 皆跨平台通用，只需自備標準 `results.csv` 即可產出報表。

## 安裝與快速使用

需要 **Python 3.8+**（僅使用標準函式庫，無外部依賴）。

```bash
git clone https://github.com/ethanchen-ai/skill-eval.git ~/.gemini/config/skills/skill-eval
```

```bash
# 1. 靜態規格、連結與資安檢查（直接給 0-10 分）
python scripts/validate_skill.py /path/to/skill --out-md eval_out/audit.md

# 2. 建立隔離 A/B 實驗環境（2 模型 x 2 任務 x Off/On x 各 3 遍）
python scripts/prepare_eval.py init-runs --template eval_out/template --out-dir eval_out \
  --models flash_lite,pro --tasks T1,T2 --conditions Off,On --reps 3

# 3. 收集 Antigravity Transcripts 並產出 0-10 分效益報告
python scripts/summarize_eval.py collect --manifest eval_out/eval_manifest.json --out eval_out/results.csv
python scripts/summarize_eval.py report --csv eval_out/results.csv --out eval_out/report.md
```

完整方法論（$\text{pass@}k$ vs. $\text{pass}^k$、10 分制公式與 9 維度審查表）見 [references/eval-methodology.md](./references/eval-methodology.md)。

## Idea 來源與參考資料

起心動念來自實測 [`figure-provenance`](https://github.com/ethanchen-ai/figure-provenance) 時想驗證「裝 Skill 多花的 Context Token 能不能靠省試錯與提速賺回來」，並整合以下工具與文章的精華：
- **[Anthropic `skill-creator`](https://github.com/anthropics/skills/tree/main/skills/skill-creator)**：有／無 Skill 行為 A/B 實測
- **[`darwin-skill`](https://github.com/alchaincyf/darwin-skill)**：9 維度文件品質評分 + Ratchet 迭代防退化
- **[Microsoft `SkillOpt`](https://github.com/microsoft/SkillOpt)**：Validation Gate 驗證閘門與自動化調參概念
- **[Anthropic Skill 撰寫最佳實踐](https://platform.claude.com/docs/zh-TW/agents-and-tools/agent-skills/best-practices)**：漸進式揭露、負面觸發測試與跨模型評估
- **[Gemini CLI Agent Skills 最佳實踐](https://geminicli.com/docs/cli/skills-best-practices/)**：自由度分級與隔離邊界測試
- **[Qiita：Agent Skills 評価ツール3種比較](https://qiita.com/Syoitu/items/78d45bee1160d059c972)** 與 **[Verb.tw：驗證與發布](https://verb.tw/tech/agent-skills-starter/agent-skills-04-validate-and-publish/)**：工具選型整理與發布前安全檢查

## 授權條款

採用 MIT License，詳見 [LICENSE](./LICENSE)。
