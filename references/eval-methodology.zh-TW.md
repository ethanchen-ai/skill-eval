# Skill 評測方法論與文獻參考（v2.1）

> 📍 **評測導覽**
>
> **本章**：鳥瞰「體檢 → 觸發測試 → 隔離實測 → 防退步」的完整評測路線，並用白話卡片拆解每個專有名詞與計分公式。

---

## 1. 評測旅程地圖：從文件檢查到實際驗收

**E0 靜態體檢 → E1 觸發測試 → E2 隔離式 A/B 實測 → E3 正式環境驗收**

`SKILL.md` 寫得越長、排版越漂亮，不代表 AI 實際執行任務就一定會變強。NVIDIA 的 ACES 研究實測發現，**只看文件內容給的分數，與 Skill 實際改善 AI 任務表現的相關性幾乎是零（`r ≈ -0.02`）**。

這就像評估一位求職者：履歷寫得再漂亮，也不能直接證明他具備實際工作能力。因此 `skill-eval` 將驗證分成四個由淺入深的階段，稱為**證據階梯（Evidence Ladder，`E0–E3`）**，每一階段都代表不同強度的實證依據：

| 階段 | 對應指令 | 驗證內容 |
| :---: | :--- | :--- |
| **E0** | `validate_skill.py`（不花 Token） | **履歷格式體檢**：確認文件格式正確、有無失效連結或危險指令，採用混合中英文 `est_tokens` 估算、受 `SkillReducer` 啟發的核心規則密度 `[HINT]`、選用 `--manifest` 預檢，以及輕量級跨工具描述長度／UTF-16 門檻檢查（比照 Agent Skills 規格與 [NVIDIA SkillEvaluator](https://github.com/NVIDIA/SkillEvaluator) 公開門檻）。 |
| **E1** | `score-triggers` | **點名測驗**：透過濾除停用詞的 **TF-IDF 餘弦相似度**（`build-triggers`）挑選電腦中最相近的其他 Skill 設為干擾項，測試 AI 該用時叫不叫得出來、不該用時會不會誤觸（計算 `F1` 分數）。 |
| **E2** | 隔離式 A/B 實測 | **上機實戰考**：讓 AI 分別在未啟用 Skill（Off）與啟用 Skill（On）下執行相同可驗證的 Workflow 任務，直接比較通過率、速度與 Token 消耗。 |
| **E3** | 正式環境實際執行 | **真實環境驗收**：在真實工作環境操作外部系統或檔案後，由人工確認安全性與結果是否正確。 |

> [!NOTE]
> **📖 名詞｜證據階梯（Evidence Ladder，`E0–E3`）**
>
> - **定義**：源自實證醫學「證據金字塔」，在 AI 評測中由 [`polarisxb/evidence-ladder`](https://github.com/polarisxb/evidence-ladder) 系統化為多源證據分層，並由 [`darwin-skill` 3.0](https://github.com/alchaincyf/darwin-skill/blob/master/SKILL.md#L31-L42) 導入 Agent Skill 評測（`E0–E3`）——越往上層爬（`E0` 格式檢查 → `E1` 觸發測試 → `E2` 對照實測 → `E3` 真實環境驗收），越能證明 Skill 真的有效。
> - **簡單例子**：`E0` 滿分就像「履歷寫得很漂亮」，`E2` 實測通過才像「真的上機寫出可運作的程式」。如果只跑過 `E0` 或 `E1`，報告會標示 `E0/E1 Only: runtime unverified`（尚未實際跑過任務）。

---

## 2. 跨模型測試與「輕量模型替代效果」：用適合的模型完成任務

日常使用 AI 時，Token 額度最容易消耗在三種情況：**思考或輸出過長**、**任務失敗後反覆重試**，以及**把高階旗艦模型拿去處理例行工作**。

因此 `skill-eval` 在 **E2 階段**安排跨模型測試。下表列出在 Antigravity Subagent（`invoke_subagent`）中可選擇的 `Model` 參數與各自的測試目的：

| 模型層級 | 角色定位 | `Model`（Subagent 可選模型） | 測試目的 |
| :--- | :--- | :--- | :--- |
| **輕量／快速** | 省額度主力 | `flash_lite` | 檢查 Skill 的步驟與腳本是否足夠明確，讓小模型也能穩定完成任務。 |
| **平衡／預設** | 日常工作 | `flash` | 評估一般任務啟用 Skill 後，能否在維持品質下淨省 Token。 |
| **旗艦／推理** | 複雜整合任務 | `pro` | 評估 Skill 能否幫高階模型簡化流程，減少推理時間與輸出字數。 |
| **指定模型** | 固定版本對照 | `inherit` | 沿用目前介面選定的模型，在相同條件下做修改前後對比或回歸測試。 |

在跨模型實測中，最值得關注的省額度指標就是**輕量模型替代效果（高階 Off → 低階 On）**：

> [!TIP]
> **🔧 Know-how｜什麼是「輕量模型替代效果」（高階 Off → 低階 On）？**
>
> - **情境**：日常任務原本都要開旗艦模型（如 `pro`、`opus`、`gpt-5`）或中階模型（`sonnet`、`flash`）才做對，既慢又很快把高階額度燒光。
> - **做法**：在 **E2 階段**透過三層通用能力階級（`Lightweight < Balanced < Frontier`，亦可用 `--tier-order` 自訂順序）將較低階模型（On）與較高階模型（Off）直接比對；只要低階模型通過率追平或超過高階模型，系統就自動算出**變快幾倍**與**省了幾 % Token**。
> - **為什麼**：好比老手把步驟寫成清楚的 SOP 給新人照著做——小模型不需要靠自己「硬想」，照著明確步驟也能一次做對。
> - **沒做會怎樣**：不管任務簡不簡單都繼續叫旗艦模型硬算，每次對話都花幾倍時間跟輸出 Token，高階額度很快就見底。

---

## 3. 核心評測指標：任務可靠度與 Token 效益

在 **E2 階段**，所有指標依照以下流程從實驗紀錄中產出：

```text
E2 隔離實測流程（Off vs. On 跨模型對照）
├── 1. 建立隔離環境（prepare_eval.py init-runs）
│   ├── 依條件分組：Model Tier（flash_lite / flash / pro / inherit）× Task × Condition（Off / On）
│   └── 每次重複試驗（r01..rk）建立獨立 runs/rXX 目錄並啟動全新 Subagent（確保 i.i.d. 獨立性）
├── 2. 收集本機執行紀錄（summarize_eval.py collect）
│   ├── 判定單次 Pass / Fail 結果（依 verifier_cmd 或人工驗收）
│   └── 擷取 UncachedInput、Output Tokens、Wall Time、Tool Calls
└── 3. 計算核心評測指標（summarize_eval.py report）
    ├── 可靠度指標
    │   ├── ① pass@k 與 pass^k（能力上限 vs. 連續穩定度 → pass^k 計入 Layer 3a）
    │   └── ② Hake 正規化增益 g（啟用 Skill 後補齊了多少原本失敗的空間）
    └── Token 效益（Token-ROI）指標
        ├── ③ Pass-Only Tokens（僅計成功樣本的中位數，排除提早失敗的假性省 Token）
        ├── ④ ETPS（含失敗重試成本的「每次成功預期消耗 Token」）
        └── ⑤ Quota Stretch & Skill Context Payback（額度放大倍數 & 上下文成本回收倍數）
```

### ① `pass@k` 與 `pass^k`：偶爾做對，還是每次都能穩定完成？

這兩項指標用於 **E2 階段**，評估同一任務在獨立環境下重複執行 `k` 次（例如 `k = 3`）的表現。為滿足統計上的獨立同分布（i.i.d.）假設，`prepare_eval.py init-runs` 會替每次重複執行建立獨立的 `runs/rXX` 目錄，並要求啟動全新 Subagent。

在評分用途上，**`pass^k` 會直接計入 Layer 3a 的跨模型穩定度得分**；`pass@k` 則用來觀察輕量模型啟用 Skill 後，是否突破原本做不到的上限。

> [!NOTE]
> **📖 名詞｜`pass@k` 與 `pass^k`（唸作 pass power k）**
>
> - **定義**：**`pass@k`** 源自 OpenAI 寫程式評測（[Chen et al., 2021](https://arxiv.org/abs/2107.03374)），代表重複嘗試 `k` 次內「只要成功 1 次」的機率（看能力上限）；**`pass^k`** 源自 [*τ-bench*](https://arxiv.org/abs/2406.12045) 客服 Agent 評測，代表「連續 `k` 次每一次都成功」的機率（看穩定度）。注意 `skill-eval` 採用插件估計量 **`p̂^k = (c/k)^k`**（例如 3 次過 2 次顯示 `30%`），與 τ-bench 組合式 `C(c,k)/C(n,k)` 口徑不同。
> - **簡單例子**：某任務單次成功率只有 `50%`，連跑 3 次「至少對 1 次（`pass@3`）」高達 `87.5%`，但「連對 3 次（`pass^3`）」只剩 `12.5%`——真要交給 AI 自動執行，不能只看 `pass@3`，要看 `pass^3`。

### ② Hake 正規化增益（`g`）

$$
g = \frac{\text{Pass}_{\text{On}} - \text{Pass}_{\text{Off}}}{1 - \text{Pass}_{\text{Off}}}
$$

用於 **E2 階段**，衡量啟用 Skill 後補齊了多少原本未能通過的空間。

> [!NOTE]
> **📖 名詞｜Hake 正規化增益（Hake's Normalized Gain，`g`）**
>
> - **定義**：物理教育學家 [Richard Hake（1998）](https://www.per-central.org/items/detail.cfm?ID=2662) 提出的指標，用來衡量「扣掉原本已經會的部分後，剩下的錯誤空間被改善了幾成」，避免高分起點任務受限於天花板效應。
> - **簡單例子**：一條 100 公分長的髒窗台，原本就乾淨 20 公分（還剩 80 公分髒污）；裝了 Skill 後變成乾淨 60 公分（多擦了 40 公分），等於清掉剩餘髒污的一半，因此 `g = 40 / 80 = +50%`。若原本就 `100%` 全對且維持 `100%`，則顯示 `N/A`。

### ③ 僅計成功任務的 Token（Pass-Only Tokens）

只納入成功通過（Pass）的樣本計算 Token 中位數，再比較啟用與未啟用 Skill 的差異，聚焦於「真正完成任務需要多少 Token」。

> [!TIP]
> **🔧 Know-how｜為什麼不能直接比「全部樣本」的平均 Token？**
>
> - **情境**：沒裝 Skill（Off）的 AI 寫沒兩句就卡住報錯結束，只花了 5,000 Tokens；裝了 Skill（On）的 AI 一步一步把整份報表做完並通過測試，花了 20,000 Tokens。
> - **做法**：算 Token 變化時，只把「真正成功（Pass）」的樣本挑出來算中位數（**Pass-Only Medians**）。
> - **為什麼**：就像考試「交白卷只花 1 滴墨水」，提早失敗本來就花很少資源，但你根本沒拿到成果。
> - **沒做會怎樣**：會出現「失敗反而看起來比較省」的荒謬結論，把一個救回任務成功率的 Skill 誤判成浪費 Token。

### ④ 每次成功預期消耗 Token（`ETPS`）

$$
\text{ETPS} = \frac{\sum_{i=1}^{k} \text{TotalTokens}_i}{\text{Passes}} \quad (\text{Passes} > 0)
$$

將 `k` 次試驗中所有執行（含失敗與重試）燒掉的總 Token（`UncachedInput + Output`）加總後除以成功次數。例如跑 3 次各花 `20,000` Tokens：僅成功 1 次時 `ETPS = 60,000`；3 次全過時 `ETPS = 20,000`（實質省下 `66.7%`）。

> [!NOTE]
> **📖 名詞｜`ETPS`（Expected Tokens Per Success，每次成功預期成本）**
>
> - **定義**：把成功與失敗重試所燒掉的總 Token 全部加起來，除以成功次數，代表「平均要付出多少 Token 才能換到 1 次真正的成功」。
> - **簡單例子**：夾娃娃機投 6 次共 60 元才夾到 1 隻，這隻娃娃的真實成本就是 60 元，不是單投 1 次的 10 元；如果 `k` 次測試全失敗（1 隻都沒夾到），報表會顯示 `Inf (0 pass)`。

### ⑤ 額度放大倍數（Quota Stretch）與回本倍數（Payback）

- **Quota Stretch**：`ETPS_Off / ETPS_On`。例如 `2.0x` 代表同樣一筆 Token 額度，開啟 Skill 後可完成的成功任務數變成兩倍；若原本 `Off` 全敗但 `On` 成功通關，則標示為 **`Unlocked (0->Pass)`**。
- **Skill Context Payback**：每次執行省下的中位數 Token，除以讀入 `SKILL.md` 先多花的 Token（`est_tokens` 採中英文混合估算：CJK 約 `1.5 tok/字`、ASCII 約 `0.25 tok/字`）。
- **逐題配對差異 95% 信賴區間（[Miller, 2024](https://arxiv.org/abs/2411.00640)）與效度警訊二分法**：當有 `>= 2` 組 A/B 配對時，Section 2 會加列 `On - Off` 配對差異平均與 95% Student-t 信賴區間，並將 **`0% -> 0%`** 標記為 `[WARN] Task Validity Alert`（提示檢查題目／驗證器／環境），與 **`100% -> 100%`** 的 **`Regression-Only Cell`** 明確區分。

> [!NOTE]
> **📖 名詞｜`Unlocked (0->Pass)` 與 `Payback`（回本倍數）**
>
> - **定義**：`Unlocked (0->Pass)` 指原本完全失敗（`0%`）的任務在裝上 Skill 後首度成功解鎖；`Payback` 則是每次執行省下的 Token 與讀入 `SKILL.md` 先花掉的上下文 Token 之比值。
> - **簡單例子**：就像花 100 元買一本食譜，結果每次自己煮省下 1,800 元外送費，這本食譜就是 **`18x` 回本**；如果食譜貴到 5,000 元卻每餐只省 500 元，就是還沒回本（`< 1.0x`）。

---

## 4. 10 分制評分與防止分數灌水

`skill-eval` 的 0–10 分由 `summarize_eval.py` 依各階段實測數據按公式計算；若只跑部分階段（例如僅 `E0`、`E1`），系統會依已測項目比例換算為 10 分制並標明證據等級。

| 評分項目 | 對應階段 | 配分 | 計算方式 |
| :--- | :---: | :---: | :--- |
| **Layer 1：靜態檢查與安全性** | **E0** | **2.0 分** | `max(0.0, 2.0 - 0.7 × fail 數 - 0.2 × warn 數)`，最低 `0` 分。若偵測到明文密碼或 API Key，總等第最高鎖定為 `D`。 |
| **Layer 2：觸發準確度** | **E1** | **2.0 分** | 觸發測試的 `F1 × 2.0`。越能避免漏觸發與誤觸發，得分越高。 |
| **Layer 3a：跨模型穩定度（On）** | **E2** | **3.5 分** | `avg(On 通過率) × 2.0 + avg(On pass^k) × 1.5`。 |
| **Layer 3b：開／關實測增益** | **E2** | **2.5 分** | 依各 `(Tier, Task)` 配對計算可靠度與效率增益，取所有配對平均得分比例 `r × 2.5`（詳細公式見下）。 |

<details>
<summary>展開查看 Layer 3b（2.5 分）詳細計分公式</summary>

對於每一組同時有 `Off` 與 `On` 結果的 `(Tier, Task)` 配對，先計算單格比例 `r ∈ [0, 1]`：

1. **通過率退步或 On 零通過直接歸零**：若 `Pass_On < Pass_Off` 或 `Passes_On == 0`，該格直接記 `r = 0`（失敗得更快不應拿效率分）。
2. **可靠度增益比例（`rel_ratio`）**：`rel_lift = max(0, Pass_On - Pass_Off)`；若 `rel_lift > 0`，則 `rel_ratio = min(1.0, 0.5 + rel_lift)`，否則為 `0`。
3. **效率增益比例（`eff_ratio`）**：
   - 當 `Off` 與 `On` 皆有成功樣本時，優先使用 **Pass-Only 中位數**；否則退回全部樣本中位數。
   - 分別計算**執行時間（Wall Time）**、**總 Token（Uncached + Output）**與**輸出 Token（Output Tokens）**三項節省率：`gain(old, new) = clamp((old - new) / old, -0.5, 1.0)`。
   - 取三項平均值 `eff_avg`，並套用連續 5% 雜訊死區曲線：
     - 若 `eff_avg < 0.05`：`eff_ratio = 0.0`（濾除試驗間隨機雜訊）。
     - 若 `0.05 <= eff_avg < 0.40`：`eff_ratio = (eff_avg - 0.05) / 0.35`。
     - 若 `eff_avg >= 0.40`：`eff_ratio = 1.0`。
4. **單格與總分加總**：若 `rel_lift > 0` 取 `r = max(rel_ratio, eff_ratio)`，否則取 `r = eff_ratio`；所有配對取平均後 `× 2.5` 即為 Layer 3b 得分。

</details>

### 等第對照表（`A–F`）

| 等第 | 分數區間 | 意義與使用建議 |
| :---: | :---: | :--- |
| **A** | `9.0 – 10.0` | **建議正式使用**：高穩定度，且對比未裝 Skill 有明顯省 Token、提速或提準確率效果。 |
| **B** | `8.0 – 8.9` | **表現穩健**：可直接使用，僅有少量警告或個別任務具優化空間。 |
| **C** | `7.0 – 7.9` | **堪用但不穩**：需補強腳本、護欄或觸發描述；也是 E2 實測無提升時的強制等第上限。 |
| **D** | `6.0 – 6.9` | **需大幅修正**：不建議直接安裝；也是偵測到明文金鑰／密碼時的強制等第上限。 |
| **F** | `< 6.0` | **不及格**：格式錯誤、任務失敗率高，或啟用後對比基線反而退步。 |

為了防止只靠文件格式灌水或隱性退步拿高分，系統還設有**實測無顯著提升（`avg_ab_ratio < 0.10` 且無可靠度提升）或通過率實質倒退（任一格退步且整體無淨正增益）時的等第上限（最高鎖定在 `C`）**：

> [!TIP]
> **🔧 Know-how｜為什麼實測無提升或通過率倒退時，等第最高鎖定在 `C`？**
>
> - **情境**：一份 `SKILL.md` 格式無可挑剔、觸發測試也 100% 準確，但進到 **E2 實戰**卻對任務幾無幫助（`avg_ab_ratio < 0.10` 且無通過率提升），甚至出現單格通過率倒退且整體無淨正增益。
> - **做法**：無論前面靜態分數多高，系統強制把這份 Skill 的總等第封頂在 **`C`**（`capped: zero/negligible runtime lift` 或 `capped: pass-rate regression`）。
> - **為什麼**：就像一張排版滿分的說明書，實際照著做卻對工作毫無幫助，不該給它 `A` 或 `B` 級推薦。
> - **沒做會怎樣**：作者會被靜態高分誤導，留下許多「看起來很專業、實際上每次載入都在白白佔用上下文」的無效 Skill。

---

## 5. 防膨脹回歸關卡（選用、唯讀：`report --baseline`）

`skill-eval` 只負責**量測與驗收把關**，**不會**自動改寫或自動 `git revert` 你的 `SKILL.md`。如果只是日常測試單一 Skill 省了多少 Token（Off vs. On），不需要啟用此關卡。

當你手動（或透過其他工具）改版 Workflow `SKILL.md`（例如 `v1` → `v2`）後，可在 `summarize_eval.py report` 傳入 `--baseline`、`--baseline-skill` 與 `--candidate-skill`，啟用參考 [*Ratchet*](https://arxiv.org/abs/2605.22148) 與軟體測試單向關卡設計的回歸檢查：

> [!TIP]
> **🔧 Know-how｜防膨脹回歸關卡（Size-based Ratchet）會檢查什麼？**
>
> - **情境**：改版多次後，擔心自己為了修小問題不斷往 `SKILL.md` 塞字，結果檔案越來越肥、效果卻沒變好。
> - **做法**：拿新版跟基準版（`--baseline`）比對時，只要任一 `(Tier, Task)` 通過率下降、**`ETPS`（每次成功預期消耗 Token）**增幅超過 `--max-token-regression`（預設 `20%`；若從 `0->Pass` 解鎖則自動通過）、`SKILL.md` 變大超過 `--max-skill-growth`（預設 `10%`）卻沒有通過率提升，或檔案變大卻未帶來通過率提升／至少 `5%` `ETPS` 節省，關卡直接判定 `RATCHET GATE: FAIL`（回傳 `exit code 1`）。同時會在 `--history-tsv` 寫入 **Protocol Provenance**（`actual_models`、`harness`、`skill_sha256`），一旦 `ActualModel` 或 `Harness` 與 `--baseline` 不同便自動輸出 `[WARN] Provenance Drift`。由你自行決定保留或退回。
> - **為什麼**：把目前的好成績鎖成不可退步的新底線，確保每次改版都「更準、更省、或更精簡」。
> - **沒做會怎樣**：Skill 會在一次次修補中失控膨脹，最後每次載入都先多燒一大段上下文，實戰表現反而倒退。

---

## 本章重點

1. **只看文件不準（`E0 ≠ E2`）**：`E0` 靜態檢查只驗證格式與載入規格，實際有沒有效要進 **E2 隔離實測**。
2. **穩定度看 `pass^k`，省 Token 看 `ETPS` 與 `Pass-Only`**：避免被「偶爾成功一次」或「提早失敗結束」的假象誤導。
3. **小模型＋好 Skill 可取代大模型（輕量模型替代效果）**：是節省高階模型額度最直接的做法。
4. **防灌水與防膨脹**：實測無提升鎖定 `C` 級上限與 `Size-based Ratchet` 確保「變長卻沒變強」的修改會被自動攔截。

---

## 延伸閱讀（參考論文與開源專案，核對截至 `2026-12-07`）

- Evan Miller：[*Adding Error Bars to Evals: A Statistical Approach to Language Model Evaluations*](https://arxiv.org/abs/2411.00640)（論文 `2024-11-01`，Paired Difference 95% 信賴區間方法出處）

- Microsoft Research：[*SkillOpt: Executive Strategy for Self-Evolving Agent Skills*](https://arxiv.org/abs/2605.23904)（論文 `2026-05-25`；[GitHub](https://github.com/microsoft/SkillOpt) `2026-12-02`）
- Microsoft Research：[*SkillLens*](https://arxiv.org/abs/2605.23899)（論文 `2026-05-22`；[GitHub](https://github.com/microsoft/SkillLens) `2026-12-02`）
- NVIDIA：[*ACES: Evaluating Skills, Not Just Agents*](https://arxiv.org/abs/2608.20614)（論文 `2026-08-20`；[SkillEvaluator](https://github.com/NVIDIA/SkillEvaluator) `2026-12-06`）
- [*SkillsBench: Benchmarking How Well Agent Skills Work Across Diverse Tasks*](https://arxiv.org/abs/2602.12670)（論文 v4 `2026-06-14`；[GitHub](https://github.com/benchflow-ai/skillsbench) `2026-12-05`）
- [*Ratchet: How Reliable Must an LLM Judge Be to Retire a Skill?*](https://arxiv.org/abs/2605.22148)（論文 v3 `2026-08-07`，Ratchet 機制出處）
- JetBrains Research：[*Skill Issue: Lessons from Optimizing Repository SKILLs*](https://arxiv.org/abs/2609.12742)（論文 `2026-09-11`）
- Zhang et al.：[*Evidence from 138K SKILL.md Files*](https://arxiv.org/abs/2608.08453)（論文 `2026-08-09`）
- Anthropic [`skill-creator`](https://github.com/anthropics/skills/tree/main/skills/skill-creator)（GitHub `2026-12-04`）、[`darwin-skill` 3.0](https://github.com/alchaincyf/darwin-skill)（GitHub `2026-12-05`），以及 Gemini CLI *Agent Skill Best Practices*
- [`polarisxb/evidence-ladder`](https://github.com/polarisxb/evidence-ladder)（GitHub `2026-11-26`，多源證據分層評測框架）
- Chen et al.：[*Evaluating Large Language Models Trained on Code*](https://arxiv.org/abs/2107.03374)（論文 `2021-07-14`，`pass@k` 原始出處）
- Yao et al.：[*τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains*](https://arxiv.org/abs/2406.12045)（論文 `2024-06-17`，`pass^k` 原始出處）
- Richard R. Hake：[*Interactive-engagement versus traditional methods*](https://www.per-central.org/items/detail.cfm?ID=2662)（1998，Hake 正規化增益原始出處）

## 相關專案與致謝

`skill-eval` 專注於**零外部依賴的 Workflow 型 Skill 本機 Token-ROI 實測**（多工具本機日誌自動解析、`ETPS`、額度放大倍數與輕量模型替代效果），與社群中其他優秀工具形成互補：

| 專案 | 核心定位 | 與 `skill-eval` 的關聯與靈感來源 |
| :--- | :--- | :--- |
| [**NVIDIA/SkillEvaluator**](https://github.com/NVIDIA/SkillEvaluator) | 企業級 CI/CD 閘門、500+ 安全規則、重複內容檢查與 Docker 沙盒評測 | 啟發了實測無提升時限制最高等第（C 級）的設計（ACES，arXiv:2608.20614）與輕量級 UTF-16 跨工具描述長度檢查。 |
| [**alchaincyf/darwin-skill**](https://github.com/alchaincyf/darwin-skill) | 自動迭代優化 Skill 與主觀創作類任務盲評 | 啟發了 `E0–E3` 證據分級、多 Skill 混測觸發準確率與防止檔案越改越肥的把關概念。 |
| **`ethanchen-ai/skill-eval`** | 多工具本機日誌解析、訂閱制 Token-ROI（`ETPS`）與用輕量模型取代大模型實測 | 純 Python 標準函式庫輕量評測套件（免 Docker／API Key），只負責量測與驗收把關，不自動改寫檔案。 |
