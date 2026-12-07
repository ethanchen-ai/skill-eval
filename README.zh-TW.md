# skill-eval

[English](./README.md) | **繁體中文**

在自己電腦上實際跑 **關 Skill（Off）vs. 開 Skill（On）** 對照測試，確認你寫的 **Workflow 型 `SKILL.md`** 裝上去後，是不是真的能**提升任務成功率或減少 Token 消耗**。

![skill-eval 概念圖](./assets/concept_eval.jpg)

## 它幫你做什麼？

每個 Skill 都會先多佔一筆上下文 Token。`skill-eval` 提供兩種評測模式：

1. **Quick Evaluation（預設 — 低 Token 快速驗證）**
   適合日常開發與修改後立即驗證（「寫完 Skill，立刻測試」）：
   - 執行 `validate_skill.py` 靜態檢查（0 LLM Token）。
   - 使用 **1 個模型**、**1 個代表性任務**，各跑 **1 次 Off 與 1 次 On**（共 `2` 次執行，不派發多 Subagent、不跑 Trigger Routing）。
   - 依據 `Uncached Input + Output` 與 **±5% 雜訊門檻**，給出 **`0–2` 分**（`IMPROVED`、`NO CLEAR IMPROVEMENT`、`REGRESSION`）或 **`Inconclusive`**。
   - **不會**換算為 Full 的 `0–10` 分，也**不會**產生 Full 徽章。
2. **Full Evaluation（選用 — 完整跨模型基準測試）**
   僅在使用者明確要求完整評測時執行。涵蓋完整 4 層：靜態檢查（`E0`）、鄰近 Skill 混淆觸發率測試（`E1`）、多模型跨任務 A/B 重複測試（`E2`，`k ≥ 3`）、`0.0–10.0`（`A–F`）Token-ROI 報告（`ETPS`、額度放大倍數、輕量模型替代效果）、回歸把關與選用 README 徽章。

兩種模式詳細比較請見 [references/modes.md](./references/modes.md)。

## Quick 與 Full 評分差異與 Token 計算方式

- **Quick 分數（`0–2` 或 `Inconclusive`）**：衡量單一任務表現（`2` = 原本失敗變成功，或通過且 Token 省 ≥ 5% 且無品質退化，或已驗證品質顯著提升；`1` = 皆通過且 Token 差異在 ±5% 雜訊內；`0` = On 失敗、品質退化或 Token 多 ≥ 5% 且無品質提升；`Inconclusive` = 皆失敗、無法驗證、比較無效或 Token 紀錄不完整）。不可將 Quick 分數換算成 Full 10 分制。
- **Full 分數（`0.0–10.0`、`A–F`）**：須經多任務、多模型與證據門檻（`E0–E2`）驗證，方可產生完整報告與 README 徽章。
- **Token 計算口徑**：主要比較 **`Uncached Input + Output`**（`(On - Off) / Off × 100`）。`Cache Read` 分開紀錄、不併入計算。Token 節省不直接等同於等比例金額節省（實際費用依各模型輸入／輸出／快取定價而異）。
- **單任務限制**：Quick Evaluation 僅能證明受測單一任務的表現，無法推論跨任務穩定度、觸發準確率或跨模型通用性。

## 適用與不適用的 Skill 類型

| 適用性 | 類型 | 常見例子 |
| :--- | :--- | :--- |
| **適合** | **有客觀對錯標準的 Workflow 型 Skill** | 函式庫／CLI／API 參考、資料抓取與分析、產品驗證、程式碼骨架、CI／維運 SOP |
| **不適合** | **缺乏客觀標準的主觀／創作型 Skill** | 寫文章、簡報與視覺美化、摘要潤稿、語氣規範、開放式創意發想（建議改用 [`darwin-skill`](https://github.com/alchaincyf/darwin-skill)） |

## 實測案例：[`figure-provenance`](https://github.com/ethanchen-ai/figure-provenance)（Gemini 本機 24 次測試）

以下為透過 Antigravity 在 **Gemini** 上實際執行的結果（`2` 模型 × `2` 任務 × 開/關 × 各 `3` 次 = `24` 次）：

- **模型（Model）**：`flash_lite`（輕量模型）vs. `pro`（旗艦模型）
- **任務（Task）**：`T1`、`T2`（`figure-provenance` 任務 1 與 2）

> **總分**：**10.0 / 10.0**（**A** 級）· **回本倍數**：`SKILL.md` 佔 `~1,011 tokens`，每次執行中位數淨省 **18,840 tokens**（**18.6 倍回本**）

### 關 Skill（Off）vs. 開 Skill（On）結果

| 模型 | 任務 | 通過率 | 每次成功 Token（ETPS） | 輸出 Token | 耗時 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `flash_lite` | T1 | 0% → 100% | 解鎖成功（`0` → `20,569`） | -65.7% | -52.9% |
| `flash_lite` | T2 | 33% → 100% | -70.9%（`73,952` → `21,497`） | -31.0% | -12.5% |
| `pro` | T1 | 100% → 100% | -49.5%（`88,753` → `44,811`） | -70.6% | -68.2% |
| `pro` | T2 | 100% → 100% | -23.7%（`90,150` → `68,747`） | -63.7% | -55.4% |

### 輕量模型替代效果（小模型＋Skill 取代大模型）

| 對照組合 | 通過率 | 加速倍數 | 每次成功 Token（ETPS） | 輸出 Token |
| :--- | :---: | :---: | :---: | :---: |
| `pro` 關 → `flash_lite` 開（T1） | 100% → 100% | **快 19.6 倍** | **-76.8%** | **-97.6%** |
| `pro` 關 → `flash_lite` 開（T2） | 100% → 100% | **快 22.4 倍** | **-76.2%** | **-98.4%** |

## 快速開始

需要 **Python 3.8+**。

```bash
git clone https://github.com/ethanchen-ai/skill-eval.git ~/.gemini/config/skills/skill-eval
```

```bash
# --- Quick Evaluation（預設：1 模型 × 1 任務 × Off/On = 2 次執行）---
# 1. 靜態體檢（0 LLM Token）
python scripts/validate_skill.py /path/to/skill --out eval_out/layer1_lint.json

# 2. 建立 1 Off + 1 On 隔離測試環境
python scripts/prepare_eval.py init-runs --mode quick --template eval_out/template \
  --skill-dir /path/to/skill --out-dir eval_out --models selected --tasks T1

# 3. 讀取本機紀錄並產出精簡 0-2 Quick 結果
python scripts/summarize_eval.py collect --manifest eval_out/eval_manifest.json --harness auto --out eval_out/quick_results.csv
python scripts/summarize_eval.py quick-report --csv eval_out/quick_results.csv --lint-json eval_out/layer1_lint.json --out eval_out/quick_report.md
```

若要執行 **Full Evaluation（選用）** 多模型（`flash_lite,pro`、`k=3`）完整基準測試：

```bash
python scripts/prepare_eval.py init-runs --template eval_out/template --skill-dir /path/to/skill \
  --out-dir eval_out --models flash_lite,pro --tasks T1,T2 --conditions Off,On --reps 3
python scripts/summarize_eval.py collect --manifest eval_out/eval_manifest.json --harness auto --out eval_out/results.csv
python scripts/summarize_eval.py report --csv eval_out/results.csv --lint-json eval_out/layer1_lint.json --out eval_out/report.md
```

詳細評分規則、觸發率測試與選用改版回歸關卡，請見 [references/eval-methodology.zh-TW.md](./references/eval-methodology.zh-TW.md)；動態 README 徽章（`--badge-json` / `--publish`）請見 [references/badges.zh-TW.md](./references/badges.zh-TW.md)。

## 相關專案與致謝

`skill-eval` 專注於**零外部依賴的 Workflow 型 Skill 本機 Token-ROI 實測**（多工具本機日誌自動解析、`ETPS`、額度放大倍數與輕量模型替代效果），與社群中其他優秀工具形成互補：

| 專案 | 核心定位 | 與 `skill-eval` 的關聯與靈感來源 |
| :--- | :--- | :--- |
| [**NVIDIA/SkillEvaluator**](https://github.com/NVIDIA/SkillEvaluator) | 企業級 CI/CD 閘門、500+ 安全規則、重複內容檢查與 Docker 沙盒評測 | 啟發了實測無提升時限制最高等第（C 級）的設計（ACES，arXiv:2608.20614）與輕量級 UTF-16 跨工具描述長度檢查。 |
| [**alchaincyf/darwin-skill**](https://github.com/alchaincyf/darwin-skill) | 自動迭代優化 Skill 與主觀創作類任務盲評 | 啟發了 `E0–E3` 證據分級、多 Skill 混測觸發準確率與防止檔案越改越肥的把關概念。 |
| **`ethanchen-ai/skill-eval`** | 多工具本機日誌解析、訂閱制 Token-ROI（`ETPS`）與用輕量模型取代大模型實測 | 純 Python 標準函式庫輕量評測套件（免 Docker／API Key），只負責量測與驗收把關，不自動改寫檔案。 |

完整參考論文與開源專案列表請見 [references/eval-methodology.zh-TW.md](./references/eval-methodology.zh-TW.md)。

## 授權

MIT License — 詳見 [LICENSE](./LICENSE)。
