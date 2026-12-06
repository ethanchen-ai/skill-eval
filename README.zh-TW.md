# skill-eval

[English](./README.md) | **繁體中文**

一個 **以 Antigravity 為主（Antigravity-first）** 的 Agent Skill 與零外部依賴 Python CLI 工具組，核心目標是**量化評估安裝一個 Agent Skill 後，對 AI Agent 消耗 Token 的實際效益、時間花費與任務可靠度影響**。

## 核心目標：裝一個 Skill 到底值不值得？

安裝任何 Agent Skill 都會帶來額外的 Context 成本（啟動時預載 `name` + `description`，觸發時載入完整 `SKILL.md`）。`skill-eval` 最主要的目的，就是用客觀的實驗數據回答：

> **安裝這個 Skill 後，與沒裝 Skill 相比，到底省了多少 Token 與時間？跨不同等級模型（輕量 vs 旗艦）的任務成功率提升了多少？**

為了避免「沒有 Skill 時模型很快做錯，表面上反而看起來省 Token、省時間」的評估盲點，`skill-eval` 嚴格執行 **「先驗成功率，再比 Token 與時間效益」** 的跨模型 A/B 基準流程，統一量化：
- **Token 結構拆解**：`Uncached Input Tokens`、`Cache Read Tokens`、`Output Tokens` 與總消耗（`Uncached + Output`）
- **流程效率**：總耗時（Wall-clock Time）、對話回合數（Turns）與 Tool Call 次數（以 $k \ge 3$ 次獨立實驗的 **中位數 (Min–Max)** 呈現）
- **可靠度指標**：Pass Rate、$\text{pass@}k$（能力上限）與 $\text{pass}^k$（穩定不翻車率）

---

## 實測案例（以 `figure-provenance` 為例，共 24 次獨立測試）

以下為使用 `skill-eval` 對 [`figure-provenance`](https://github.com/ethanchen-ai/figure-provenance) 實測的真實 On vs. Off 數據（2 種模型層級 × 2 項自動化驗收任務 × 2 組別 × 各 3 遍獨立 Subagent）：

| 模型層級 | 任務 | 組別 (Off → **On**) | 成功率 | Total Tokens 中位數 | Output Tokens 中位數 | 耗時中位數 | Tool Calls |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Flash-Lite** | T1 新圖無損嵌入 | Off → **On** | 0/3 (0%) → **3/3 (100%)** | 39,401 → **21,408 (-46%)** | 1,699 → **583 (-66%)** | 17.0s → **8.0s (-53%)** | 10 → **5** |
| **Flash-Lite** | T4 發布前無損清除 | Off → **On** | 1/3 (33%) → **3/3 (100%)** | 18,241* → **22,357** | 699* → **482 (-31%)** | 8.0s* → **7.0s** | 4* → **5** |
| **Pro** | T1 新圖無損嵌入 | Off → **On** | 3/3 (100%) → **3/3 (100%)** | 85,802 → **44,957 (-48%)** | 24,060 → **7,067 (-71%)** | 157.0s → **50.0s (快 3.1 倍)** | 17 → **10** |
| **Pro** | T4 發布前無損清除 | Off → **On** | 3/3 (100%) → **3/3 (100%)** | 87,745 → **68,058 (-22%)** | 29,271 → **10,640 (-64%)** | 157.0s → **70.0s (快 2.2 倍)** | 12 → **13** |

*\*Flash-Lite 在 T4 Off 組有 2/3 因用 Pillow 重存 JPEG 失真而「快速失敗」；唯一做對的那 1 次實際花費 **20.0s** 與 **37,526 tokens**（Output 3,713），正好印證必須先檢核成功率再比 Token 的重要性。*

---

## 平台相容性說明（為什麼定位為 Antigravity-first？）

各家 AI Coding Agent 平台的 Subagent 呼叫機制與執行紀錄格式並不相同（例如 Antigravity 使用 `invoke_subagent` 並將 Token／時間紀錄於 `~/.gemini/antigravity/brain/<conv_id>/.system_generated/logs/transcript.jsonl`，而 Claude Code、Gemini CLI、Cursor、Codex 各自有不同的 CLI / Subagent 介面與 Log 結構）。

因此 **`skill-eval` 明確定位為「Antigravity 原生完整自動化」，同時將底層靜態檢查、資料集切分與報表計分保持跨平台通用**：

| 層級 / 腳本 | Antigravity | 其他平台（Claude Code / Gemini CLI / Cursor / Codex） |
| :--- | :---: | :--- |
| **Layer 1：`validate_skill.py`**（規格、連結、資安檢查） | 原生支援 | **完全通用**（符合開放 Agent Skills `SKILL.md` 規範） |
| **Layer 2：`prepare_eval.py split-triggers` & `summarize_eval.py score-triggers`** | 原生支援 | **完全通用**（標準 JSON 格式輸入輸出） |
| **Layer 3：`prepare_eval.py init-runs`**（建立隔離 `runs/` 與清單） | 原生支援 | **完全通用** |
| **Layer 3：Subagent 執行與 `summarize_eval.py collect`** | **Antigravity 專屬**（自動解析 `transcript.jsonl`） | 需以該平台方式跑獨立對話，將數據填入標準 `results.csv` 或自行撰寫 log parser |
| **Layer 4：`summarize_eval.py report`**（0–10 總分、ROI 對比表與防迴歸閘門） | 原生支援 | **完全通用**（直接讀取標準 `results.csv` 與選用 JSON） |

---

## 靈感與 Idea 來源（References）

這個工具的起點，是我們在評估自製科學繪圖技能 `figure-provenance` 時的實際需求——想知道「啟用 Skill 所增加的初始 `SKILL.md` Input Token，能否透過減少試錯、縮短耗時與提高輕量模型成功率賺回來？」。

後續整合了以下 4 份業界與社群的核心參考資料，發展為完整的 4 層驗證與 0–10 分計分系統：

1. **Anthropic 官方文件 — [Skill 撰寫最佳實踐 (Skill Authoring Best Practices)](https://platform.claude.com/docs/zh-TW/agents-and-tools/agent-skills/best-practices) 與 *Demystifying evals for AI agents***
   - 漸進式揭露（Progressive Disclosure）Token 控管、負面觸發測試（Negative Testing）、跨模型測試、自我驗證迴圈，以及 $\text{pass@}k$ vs. $\text{pass}^k$ 指標。
2. **Gemini CLI 官方文件 — [Agent Skills Best Practices](https://geminicli.com/docs/cli/skills-best-practices/)**
   - 自由度分級（Degrees of Freedom：脆弱操作應封裝為低自由度腳本）、反模式檢查與隔離邊界測試。
3. **Qiita (Syoitu) — [そのスキル、本当に効いてる？ Agent Skills を「評価」する3つのツールを比べてみた](https://qiita.com/Syoitu/items/78d45bee1160d059c972)**
   - 整合三種互補工具的設計思路：`skill-creator`（有／無 Skill 行為 A/B 實測）、`darwin-skill`（9 維度文件品質評分 + Ratchet 迭代防退化）、Microsoft `SkillOpt`（Validation Gate 驗證閘門）。
4. **Verb.tw — [Agent Skills Starter 04：驗證與發布 (Validate and Publish)](https://verb.tw/tech/agent-skills-starter/agent-skills-04-validate-and-publish/)**
   - 發布前的靜態 YAML Frontmatter 驗證、內部路徑連結檢查，以及機密／本機個人路徑安全掃描。

---

## 安裝方式

需要 **Python 3.8+**（僅使用標準函式庫，**零外部套件依賴**）。

### 安裝為 Antigravity 全域 Skill
```bash
git clone https://github.com/ethanchen-ai/skill-eval.git ~/.gemini/config/skills/skill-eval
```

---

## 快速開始（4 層評估流程）

### Layer 1：靜態規格、連結與安全掃描
```bash
python scripts/validate_skill.py /path/to/target-skill \
  --out eval_out/layer1_lint.json \
  --out-md eval_out/audit_report.md
```

### Layer 2：觸發路由精確率 / 召回率測試（60/40 切分）
```bash
python scripts/prepare_eval.py split-triggers triggers.json --out-dir eval_out/triggers
python scripts/summarize_eval.py score-triggers \
  --truth eval_out/triggers/test.json \
  --predictions eval_out/triggers/predictions.json \
  --skill-name target-skill \
  --out eval_out/layer2_trigger.json
```

### Layer 3：跨模型 On vs. Off A/B 基準測試
```bash
# 建立隔離執行資料夾 runs/r01..rNN 與 eval_manifest.json
python scripts/prepare_eval.py init-runs \
  --template eval_out/template \
  --out-dir eval_out \
  --models flash_lite,pro \
  --tasks T1,T2 \
  --conditions Off,On \
  --reps 3
```
依 `eval_manifest.json` 為每筆測試啟動全新隔離的 Subagent，填入 `ConvID` 並執行確定性驗收腳本。

### Layer 4：收集 Antigravity Transcripts、產出 0–10 分報告與防迴歸閘門
```bash
python scripts/summarize_eval.py collect \
  --manifest eval_out/eval_manifest.json \
  --out eval_out/results.csv

python scripts/summarize_eval.py report \
  --csv eval_out/results.csv \
  --lint-json eval_out/layer1_lint.json \
  --trigger-json eval_out/layer2_trigger.json \
  --baseline eval_out/baseline_results.csv \
  --max-token-regression 0.20 \
  --out eval_out/report.md
```

完整方法論（$\text{pass@}k$ vs. $\text{pass}^k$、10 分制公式與 9 維度審查表）請參閱 [references/eval-methodology.md](./references/eval-methodology.md)。

## 授權條款

採用 MIT License，詳見 [LICENSE](./LICENSE)。
