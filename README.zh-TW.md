# skill-eval

[English](./README.md) | **繁體中文**

在自己電腦上實際跑 **關 Skill（Off）vs. 開 Skill（On）** 對照測試，確認你寫的 `SKILL.md` 裝上去後，是不是真的能**減少任務執行失敗、省下 Token、跑得更快**。

![skill-eval 概念圖](./assets/concept_eval.jpg)

## 它幫你做什麼？

每個 Skill 都會先多佔一筆上下文 Token。`skill-eval` 用三個步驟幫你驗證這份 Skill 值不值得裝：

1. **快速體檢（`validate_skill.py`）**
   不用花 Token，1 秒內先檢查 `SKILL.md` 是否符合各家 AI 工具（Antigravity、Claude Code、Codex、Copilot CLI、Gemini CLI）的載入規格，並抓出失效連結、多餘檔案與高風險指令；加上 `--scan-all` 可一次檢查整個資料夾裡的所有 Skill。
2. **本機開／關對照測試（`prepare_eval.py`）**
   建立乾淨隔離的測試資料夾，讓小模型與大模型分別在**沒裝 Skill（Off）**與**有裝 Skill（On）**的狀態下跑同一組任務。
3. **自動讀紀錄與 0–10 評分（`summarize_eval.py`）**
   自動讀取 Antigravity、Claude Code、Codex CLI、Gemini CLI 的本機執行紀錄，算出通過率、每次成功消耗的 Token（`ETPS`）、速度變化，以及「輕量模型替代效果（小模型＋Skill 取代大模型）」。

## 實測案例：[`figure-provenance`](https://github.com/ethanchen-ai/figure-provenance)（Gemini 本機 24 次測試）

以下為透過 Antigravity 在 **Gemini**（`flash_lite` 與 `pro`）上實際執行的結果：

> **總分**：**10.0 / 10.0**（**A** 級）· **回本倍數**：`SKILL.md` 佔 `~1,011 tokens`，每次執行中位數淨省 **18,840 tokens**（**18.6 倍回本**）

### 關 Skill（Off）vs. 開 Skill（On）結果

| 模型 | 任務 | 通過率 | 每次成功 Token（ETPS） | 輸出 Token | 耗時 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `flash_lite` | T1 | 0% → 100% | 解鎖成功（`0` → `20,569`） | -65.7% | -52.9% |
| `flash_lite` | T4 | 33% → 100% | -70.9%（`73,952` → `21,497`） | -31.0% | -12.5% |
| `pro` | T1 | 100% → 100% | -49.5%（`88,753` → `44,811`） | -70.6% | -68.2% |
| `pro` | T4 | 100% → 100% | -23.7%（`90,150` → `68,747`） | -63.7% | -55.4% |

### 輕量模型替代效果（小模型＋Skill 取代大模型）

| 對照組合 | 通過率 | 加速倍數 | 每次成功 Token（ETPS） | 輸出 Token |
| :--- | :---: | :---: | :---: | :---: |
| `pro` 關 → `flash_lite` 開（T1） | 100% → 100% | **快 19.6 倍** | **-76.8%** | **-97.6%** |
| `pro` 關 → `flash_lite` 開（T4） | 100% → 100% | **快 22.4 倍** | **-76.2%** | **-98.4%** |

## 快速開始

需要 **Python 3.8+**。

```bash
git clone https://github.com/ethanchen-ai/skill-eval.git ~/.gemini/config/skills/skill-eval
```

```bash
# 1. 對單一 Skill 做靜態體檢（或加 --scan-all 掃描整個 skills 資料夾）
python scripts/validate_skill.py /path/to/skill --out-md eval_out/audit.md

# 2. 建立隔離的 Off vs. On 對照測試環境
python scripts/prepare_eval.py init-runs --template eval_out/template --skill-dir /path/to/skill \
  --out-dir eval_out --models flash_lite,pro --tasks T1,T2 --conditions Off,On --reps 3

# 3. 自動讀取本機紀錄並產出 0-10 Token-ROI 報告
python scripts/summarize_eval.py collect --manifest eval_out/eval_manifest.json --harness auto --out eval_out/results.csv
python scripts/summarize_eval.py report --csv eval_out/results.csv --lint-json eval_out/layer1_lint.json --out eval_out/report.md
```

詳細評分規則、盲測評分、觸發率測試與版本回歸檢查，請見 [references/eval-methodology.zh-TW.md](./references/eval-methodology.zh-TW.md)。

## 授權

MIT License — 詳見 [LICENSE](./LICENSE)。
