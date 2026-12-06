# Skill 評測方法論與文獻參考（v2.0）

> 📍 **評測導覽**
>
> **本章**：鳥瞰「體檢 → 觸發測試 → 隔離實測 → 防退步」的完整評測路線，並用白話卡片拆解每個專有名詞與計分公式。

---

## 1. 評測旅程地圖：從文件檢查到實際驗收

**E0 靜態體檢 → E1 觸發測試 → E2 隔離式 A/B 實測（或盲測） → E3 正式環境驗收**

`SKILL.md` 寫得越長、排版越漂亮，不代表 AI 實際執行任務就一定會變強。NVIDIA 的 ACES 研究實測發現，**只看文件內容給的分數，與 Skill 實際改善 AI 任務表現的相關性幾乎是零（$r \approx -0.02$）**。

這就像評估一位求職者：履歷寫得再漂亮，也不能直接證明他具備實際工作能力。因此 `skill-eval` 將驗證分成四個由淺入深的階段，稱為**證據階梯（Evidence Ladder，`E0–E3`）**，每一階段都代表不同強度的實證依據：

| 階段 | 對應指令 | 驗證內容 |
| :---: | :--- | :--- |
| **E0** | `validate_skill.py`（不花 Token） | **履歷格式體檢**：確認文件格式正確、有無失效連結或危險指令，以及是否符合各 AI 工具的載入規範。 |
| **E1** | `score-triggers` | **點名測驗**：把電腦中其他 Skill 設為干擾項，測試 AI 該用時叫不叫得出來、不該用時會不會誤觸（計算 `F1` 分數）。 |
| **E2** | 隔離式 A/B 實測或盲測 | **上機實戰考**：讓 AI 分別在未啟用 Skill（Off）與啟用 Skill（On）下執行相同任務，直接比較通過率、速度與 Token 消耗。 |
| **E3** | 正式環境實際執行 | **真實環境驗收**：在真實工作環境操作外部系統或檔案後，由人工確認安全性與結果是否正確。 |

> [!NOTE]
> **📖 名詞｜證據階梯（Evidence Ladder，`E0–E3`）**
>
> - **定義**：源自實證醫學「證據金字塔」，在 AI 評測中由 [`polarisxb/evidence-ladder`](https://github.com/polarisxb/evidence-ladder) 系統化為多源證據分層，並由 [`darwin-skill` 3.0](https://github.com/alchaincyf/darwin-skill/blob/master/SKILL.md#L31-L42) 導入 Agent Skill 評測（`E0–E3`）——越往上層爬（`E0` 格式檢查 → `E1` 觸發測試 → `E2` 對照實測 → `E3` 真實環境驗收），越能證明 Skill 真的有效。
> - **簡單例子**：`E0` 滿分就像「履歷寫得很漂亮」，`E2` 實測通過才像「真的上機寫出可運作的程式」。如果只跑過 `E0` 或 `E1`，報告會標示 `E0/E1 Only: runtime unverified`（尚未實際跑過任務）。

---

## 2. 先認識幾個基本名詞（生活比喻對照）

| 名詞 | 意思 | 比喻 |
|---|---|---|
| **Harness（宿主工具）** | 負責載入並執行 `SKILL.md` 的 AI 程式（如 Antigravity、Claude Code、Codex） | 播放影片的播放器（規格不合就播不出來） |
| **i.i.d. 隔離測試** | 每次重複測試都在全新目錄與新 Subagent 中執行，互不干擾 | 每次考試都換新考卷、進新考場，不能帶上一場的筆記 |
| **ETPS** | 含失敗重試在內，「平均花多少 Token 才換到 1 次成功」 | 夾娃娃機平均花多少錢才夾到 1 隻（不是投 1 次的價格） |
| **Payback（回收倍數）** | 讀入 Skill 先花的上下文 Token，靠省下的執行 Token 賺回幾倍 | 花 100 元買食譜，照著煮省下 1,800 元外送費（18x 回本） |
| **Size-based Ratchet** | 只准版本變好或變短、不准「變長又沒變強」的防退步關卡 | 單向齒輪：只能往前轉，不能往後鬆脫 |

---

## 3. 跨模型測試與「輕量模型替代效果」：用適合的模型完成任務

日常使用 AI 時，Token 額度最容易消耗在三種情況：**思考或輸出過長**、**任務失敗後反覆重試**，以及**把高階旗艦模型拿去處理例行工作**。

因此 `skill-eval` 在 **E2 階段**安排跨模型測試。下表列出在 Antigravity Subagent（`invoke_subagent`）中可選擇的 `Model` 參數與各自的測試目的：

| 模型層級 | 角色定位 | `Model`（Subagent 可選模型） | 測試目的 |
| :--- | :--- | :--- | :--- |
| **輕量／快速** | 省額度主力 | `flash_lite` | 檢查 Skill 的步驟與腳本是否足夠明確，讓小模型也能穩定完成任務。 |
| **平衡／預設** | 日常工作 | `flash` | 評估一般任務啟用 Skill 後，能否在維持品質下淨省 Token。 |
| **旗艦／推理** | 複雜整合任務 | `pro` | 評估 Skill 能否幫高階模型簡化流程，減少推理時間與輸出字數。 |
| **指定模型** | 固定版本對照 | `inherit` | 沿用目前介面選定的模型，在相同條件下做修改前後對比或回歸測試。 |

在跨模型實測中，最值得關注的省額度指標就是**輕量模型替代效果（小模型＋Skill 取代大模型）**：

> [!TIP]
> **🔧 Know-how｜什麼是「輕量模型替代效果」（小模型＋Skill 取代大模型）？**
>
> - **情境**：日常任務原本都要開旗艦模型（`pro`）才做對，既慢又很快把高階額度燒光。
> - **做法**：在 **E2 階段**把「輕量模型 `flash_lite`＋開 Skill（On）」拿去跟「旗艦模型 `pro`＋關 Skill（Off）」直接比對；只要小模型通過率追平或超過大模型，系統就自動算出**變快幾倍**與**省了幾 % Token**。
> - **為什麼**：好比老手把步驟寫成清楚的 SOP 給新人照著做——小模型不需要靠自己「硬想」，照著明確步驟也能一次做對。
> - **沒做會怎樣**：不管任務簡不簡單都繼續叫旗艦模型硬算，每次對話都花幾倍時間跟輸出 Token，高階額度很快就見底。

---

## 4. 核心評測指標：任務可靠度與 Token 效益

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
        └── ⑤ Quota Stretch & Skill Context Payback（額度延伸倍數 & 上下文成本回收倍數）
```

### ① `pass@k` 與 `pass^k`：偶爾做對，還是每次都能穩定完成？

這兩項指標用於 **E2 階段**，評估同一任務在獨立環境下重複執行 $k$ 次（例如 $k = 3$）的表現。為滿足統計上的獨立同分布（i.i.d.）假設，`prepare_eval.py init-runs` 會替每次重複執行建立獨立的 `runs/rXX` 目錄，並要求啟動全新 Subagent。

在評分用途上，**`pass^k` 會直接計入 Layer 3a 的跨模型穩定度得分**；`pass@k` 則用來觀察輕量模型啟用 Skill 後，是否突破原本做不到的上限。

> [!NOTE]
> **📖 名詞｜`pass@k` 與 `pass^k`（唸作 pass power k）**
>
> - **定義**：**`pass@k`** 源自寫程式評測，代表重複嘗試 $k$ 次內「只要成功 1 次」的機率（看能力上限）；**`pass^k`** 源自 [*$\tau$-bench*](https://arxiv.org/abs/2406.12045) 客服 Agent 評測，代表「連續 $k$ 次每一次都成功」的機率（$\hat{p}^k$，看穩定度）。
> - **簡單例子**：某任務單次成功率只有 `50%`，連跑 3 次「至少對 1 次（`pass@3`）」高達 `87.5%`，但「連對 3 次（`pass^3`）」只剩 `12.5%`——真要交給 AI 自動執行，不能只看 `pass@3`，要看 `pass^3`。

### ② Hake 正規化增益（$g$）

$$
g = \frac{\text{Pass}_{\text{On}} - \text{Pass}_{\text{Off}}}{1 - \text{Pass}_{\text{Off}}}
$$

用於 **E2 階段**，衡量啟用 Skill 後補齊了多少原本未能通過的空間。例如未啟用 Skill 時 10 題對 4 題（錯 6 題），啟用後對 7 題（多對 3 題），相當於補齊了原本 6 題錯誤空間的一半，因此 $g = +50\%$。

> [!NOTE]
> **📖 名詞｜Hake 正規化增益（Hake's Normalized Gain，$g$）**
>
> - **定義**：物理教育學家 [Richard Hake（1998）](https://www.per-central.org/items/detail.cfm?ID=2662) 提出的指標，用來衡量「扣掉原本已經會的部分後，剩下的錯誤空間被改善了幾成」，避免高分起點任務受限於天花板效應。
> - **簡單例子**：一條 100 公分長的髒窗台，原本就乾淨 20 公分（還剩 80 公分髒污）；裝了 Skill 後變成乾淨 60 公分（多擦了 40 公分），等於清掉剩餘髒污的一半，因此 $g = 40 / 80 = +50\%$。若原本就 `100%` 全對且維持 `100%`，則顯示 `N/A`。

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
\text{ETPS} = \frac{\sum_{i=1}^{k} \text{TotalTokens}_i}{\text{Passes}} \quad (\text{當 } \text{Passes} > 0)
$$

將 $k$ 次試驗中所有執行（含失敗與重試）燒掉的總 Token（`UncachedInput + Output`）加總後除以成功次數。例如跑 3 次各花 `20,000` Tokens：僅成功 1 次時 `ETPS = 60,000`；3 次全過時 `ETPS = 20,000`（實質省下 `66.7%`）。

> [!NOTE]
> **📖 名詞｜`ETPS`（Expected Tokens Per Success，每次成功預期成本）**
>
> - **定義**：把成功與失敗重試所燒掉的總 Token 全部加起來，除以成功次數，代表「平均要付出多少 Token 才能換到 1 次真正的成功」。
> - **簡單例子**：夾娃娃機投 6 次共 60 元才夾到 1 隻，這隻娃娃的真實成本就是 60 元，不是單投 1 次的 10 元；如果 $k$ 次測試全失敗（1 隻都沒夾到），報表會顯示 `Inf (0 pass)`。

### ⑤ 額度延伸倍數（Quota Stretch）與回本倍數（Payback）

- **Quota Stretch**：$\text{ETPS}_{\text{Off}} / \text{ETPS}_{\text{On}}$。例如 `2.0x` 代表同樣一筆 Token 額度，開啟 Skill 後可完成的成功任務數變成兩倍；若原本 `Off` 全敗但 `On` 成功通關，則標示為 **`Unlocked (0->Pass)`**。
- **Skill Context Payback**：每次執行省下的中位數 Token，除以讀入 `SKILL.md` 先多花的 Token（例如先花 `1,000` Tokens、每次淨省 `18,000` Tokens，即 **`18.0x` 回本**）。

> [!NOTE]
> **📖 名詞｜`Unlocked (0->Pass)` 與 `Payback`（回本倍數）**
>
> - **定義**：`Unlocked (0->Pass)` 指原本完全失敗（`0%`）的任務在裝上 Skill 後首度成功解鎖；`Payback` 則是每次執行省下的 Token 與讀入 `SKILL.md` 先花掉的上下文 Token 之比值。
> - **簡單例子**：就像花 100 元買一本食譜，結果每次自己煮省下 1,800 元外送費，這本食譜就是 **`18x` 回本**；如果食譜貴到 5,000 元卻每餐只省 500 元，就是還沒回本（`< 1.0x`）。

---

## 5. 10 分制評分與防止分數灌水

`skill-eval` 的 0–10 分由 `summarize_eval.py` 依各階段實測數據按公式計算；若只跑部分階段（例如僅 `E0`、`E1`），系統會依已測項目比例換算為 10 分制並標明證據等級。

| 評分項目 | 對應階段 | 配分 | 計算方式 |
| :--- | :---: | :---: | :--- |
| **Layer 1：靜態檢查與安全性** | **E0** | **2.0 分** | $\max(0.0,\ 2.0 - 0.7 \times \text{fail 數} - 0.2 \times \text{warn 數})$，最低 `0` 分。若偵測到明文密碼或 API Key，總等第最高鎖定為 `D`。 |
| **Layer 2：觸發路由準確度** | **E1** | **2.0 分** | 觸發測試的 `F1` 分數 $\times 2.0$。越能避免漏觸發與誤觸發，得分越高。 |
| **Layer 3a：跨模型穩定度（On）** | **E2** | **3.5 分** | 啟用 Skill 後的平均通過率 $\times 2.0$ ＋ 平均 `pass^k` $\times 1.5$。 |
| **Layer 3b：開／關實測增益** | **E2** | **2.5 分** | 依各 `(Tier, Task)` 配對計算可靠度與效率增益，取所有配對平均得分比例 $r \times 2.5$（詳細公式見下）。 |

<details>
<summary>展開查看 Layer 3b（2.5 分）詳細計分公式與等第對照</summary>

對於每一組同時有 `Off` 與 `On` 結果的 `(Tier, Task)` 配對，先計算單格比例 $r \in [0, 1]$：

1. **通過率退步直接歸零**：若 $\text{Pass}_{\text{On}} < \text{Pass}_{\text{Off}}$，該格直接記 $r = 0$。
2. **可靠度增益比例（`rel_ratio`）**：$\text{rel\_lift} = \max(0,\ \text{Pass}_{\text{On}} - \text{Pass}_{\text{Off}})$；若 $\text{rel\_lift} > 0$，則 $\text{rel\_ratio} = \min(1.0,\ 0.5 + \text{rel\_lift})$，否則為 $0$。
3. **效率增益比例（`eff_ratio`）**：
   - 當 `Off` 與 `On` 皆有成功樣本時，優先使用 **Pass-Only 中位數**；否則退回全部樣本中位數。
   - 分別計算**執行時間（Wall Time）**、**總 Token（Uncached + Output）**與**輸出 Token（Output Tokens）**三項節省率：
     $$\text{gain}(\text{old}, \text{new}) = \text{clamp}\left(\frac{\text{old} - \text{new}}{\text{old}},\ -0.5,\ 1.0\right)$$
   - 取三項平均值 $\text{eff\_avg}$：
     - 若 $\text{rel\_lift} \le 0$ 且 $\text{eff\_avg} \le 0$：$\text{eff\_ratio} = 0$。
     - 若 $\text{eff\_avg} \le 0$（但有通過率提升）：$\text{eff\_ratio} = \max(0,\ 0.4 + \text{eff\_avg})$。
     - 若 $0 < \text{eff\_avg} < 0.40$：$\text{eff\_ratio} = 0.4 + \frac{\text{eff\_avg}}{0.40} \times 0.6$。
     - 若 $\text{eff\_avg} \ge 0.40$：$\text{eff\_ratio} = 1.0$。
4. **單格與總分加總**：若 $\text{rel\_lift} > 0$ 取 $r = \max(\text{rel\_ratio}, \text{eff\_ratio})$，否則取 $r = \text{eff\_ratio}$；所有配對取平均後 $\times 2.5$ 即為 Layer 3b 得分。

**等第對照**：`A`（9.0–10.0）、`B`（8.0–8.9）、`C`（7.0–7.9）、`D`（6.0–6.9）、`F`（< 6.0）。

</details>

為了防止只靠文件格式灌水拿高分，系統還設有 **Zero-Lift Cap（無增益上限鎖定）** 機制：

> [!TIP]
> **🔧 Know-how｜什麼是「無增益上限鎖定（Zero-Lift Cap）」？**
>
> - **情境**：一份 `SKILL.md` 格式無可挑剔、觸發測試也 100% 準確，但進到 **E2 實戰**卻發現對任務完全沒幫助——既沒提高通過率、也沒省 Token 或時間（`Layer 3b == 0.0`）。
> - **做法**：無論前面分數多高，系統強制把這份 Skill 的總等第封頂在 **`C`**。
> - **為什麼**：就像一張排版滿分的說明書，實際照著做卻對工作毫無幫助，不該給它 `A` 或 `B` 級推薦。
> - **沒做會怎樣**：作者會被靜態高分誤導，留下許多「看起來很專業、實際上每次載入都在白白佔用上下文」的無效 Skill。

---

## 6. 盲測兩兩比較與 Size-based Ratchet（依檔案大小設計的防退步機制）

當 Skill 的產出是文章、報告或設計稿，無法寫自動化程式直接判斷對錯時，**E2 階段**會改用**盲測評審**，搭配軟體測試與效能監控常見的 **Size-based Ratchet** 機制：

1. **匿名盲測（`prepare_eval.py blind-pair`）**：將「舊版／未啟用」與「新版／啟用」的兩份結果並列，移除對話紀錄與時間戳記、遮蔽資料夾路徑並隨機交換 `A / B` 順序；僅授權 Judge 1 讀取 `--skill-dir` 核對產出提及的腳本是否真實存在。
2. **三位評審計票（`summarize_eval.py tally`）**：
   - **事實優先於票數（Fact-Claim Override）**：開啟 `--strict-facts` 時，只要有可查證的事實爭議（`fact_claim`，如 AI 虛構參數），決策直接暫停為 `HOLD_FOR_FACT_CHECK` 待人工核對，不以多數票為準。
   - **平手取短（Tie-Goes-To-Shorter）**：新舊版表現打平時，只有新版 `SKILL.md` 位元組數嚴格小於舊版才保留；檔案變大卻沒改善則一律退回舊版（`REVERT`）。

> [!TIP]
> **🔧 Know-how｜什麼是「Size-based Ratchet（容量棘輪機制）」？**
>
> - **情境**：改版多次後，擔心自己為了修小問題不斷往 `SKILL.md` 塞字，結果檔案越來越肥、效果卻沒變好。
> - **做法**：軟體測試與效能監控常用的「棘輪（Ratchet）」就像**單向棘輪扳手——只能往前鎖緊，不准往後鬆脫**。當你拿新版跟基準版（`--baseline`）比對時，只要通過率下降、Token 增幅超過 `--max-token-regression`（預設 `20%`）、`SKILL.md` 變大超過 `--max-skill-growth`（預設 `10%`）卻沒有通過率提升，或檔案變大卻未帶來通過率提升／至少 `5%` Token 節省，關卡直接判定 `FAIL`。
> - **為什麼**：強迫每次改版都必須「更準、更省、或更精簡」，把目前的好成績鎖成不可退步的新底線。
> - **沒做會怎樣**：Skill 會在一次次修補中失控膨脹，最後每次載入都先多燒一大段上下文，實戰表現反而倒退。

---

## 本章重點

1. **只看文件不準（`E0 ≠ E2`）**：`E0` 靜態檢查只驗證格式與載入規格，實際有沒有效要進 **E2 隔離實測**。
2. **穩定度看 `pass^k`，省 Token 看 `ETPS` 與 `Pass-Only`**：避免被「偶爾成功一次」或「提早失敗結束」的假象誤導。
3. **小模型＋好 Skill 可取代大模型（輕量模型替代效果）**：是節省高階模型額度最直接的做法。
4. **防灌水與防膨脹**：`Zero-Lift Cap` 與 `Size-based Ratchet` 確保「變長卻沒變強」的修改會被自動攔截。

---

## 延伸閱讀（參考論文與開源專案，核對截至 `2026-12-06`）

- Microsoft Research：[*SkillOpt: Executive Strategy for Self-Evolving Agent Skills*](https://arxiv.org/abs/2605.23904)（論文 `2026-05-25`；[GitHub](https://github.com/microsoft/SkillOpt) `2026-12-02`）
- Microsoft Research：[*SkillLens*](https://arxiv.org/abs/2605.23899)（論文 `2026-05-22`；[GitHub](https://github.com/microsoft/SkillLens) `2026-12-02`）
- NVIDIA：[*ACES: Evaluating Skills, Not Just Agents*](https://arxiv.org/abs/2608.20614)（論文 `2026-08-20`；[SkillEvaluator](https://github.com/NVIDIA/SkillEvaluator) `2026-12-06`）
- [*SkillsBench: Benchmarking How Well Agent Skills Work Across Diverse Tasks*](https://arxiv.org/abs/2602.12670)（論文 v4 `2026-06-14`；[GitHub](https://github.com/benchflow-ai/skillsbench) `2026-12-05`）
- JetBrains Research：[*Skill Issue: Lessons from Optimizing Repository SKILLs*](https://arxiv.org/abs/2609.12742)（論文 `2026-09-11`）
- Zhang et al.：[*Evidence from 138K SKILL.md Files*](https://arxiv.org/abs/2608.08453)（論文 `2026-08-09`）
- Peng et al.：[*SSO: Self-Supervised Skill Optimization*](https://arxiv.org/abs/2607.28777)（論文 `2026-07-30`）
- Anthropic [`skill-creator`](https://github.com/anthropics/skills/tree/main/skills/skill-creator)（GitHub `2026-12-04`）、[`darwin-skill` 3.0](https://github.com/alchaincyf/darwin-skill)（GitHub `2026-12-05`），以及 Gemini CLI *Agent Skill Best Practices*
- [`polarisxb/evidence-ladder`](https://github.com/polarisxb/evidence-ladder)（GitHub `2026-11-26`，多源證據分層評測框架）
- Yao et al.：[*$\tau$-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains*](https://arxiv.org/abs/2406.12045)（論文 `2024-06-17`，`pass^k` 原始出處）
- Richard R. Hake：[*Interactive-engagement versus traditional methods*](https://www.per-central.org/items/detail.cfm?ID=2662)（1998，Hake 正規化增益原始出處）
