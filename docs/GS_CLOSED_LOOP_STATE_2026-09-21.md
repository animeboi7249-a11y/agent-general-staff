# GS 閉環真實現況 + WD 定義 + 財務證據路徑（留底）

- 日期:2026-09-21 · 記錄者:main(001) · 性質:**純記錄**,唔改任何 pipeline、唔建任何嘢
- 起因:Commander 問「So we need WD and a financial staff to have a closed circle?」
- Commander 決定(2026-09-21):**維持現狀、唔做架構變更、唔建財務證據生產者** → 「Then lets wait for it」

---

## 1. Commander 決定（留底，防止將來被當新主意重提）

| 項目 | 決定 | 後果（已向 Commander 明示） |
|---|---|---|
| 免費 XBRL→L2 證據擷取器 | **唔建** | 候選繼續 16/16 blocked |
| 加判斷 seat / financial agent | **唔建** | — |
| 架構變更 | **唔做** | 唔觸發 §15.4 Gemini gate |
| GS 狀態 | **維持** | 兩本書（LONG/SHORT）無限期空倉 |

**誠實後果**:GS 會繼續「唔會蝕錢,但亦唔會做任何事」。唯一已排程動作 = 週一 2026-09-21 22:50 JST 清倉 5 隻舊倉。

## 2. WD（兵棋推演）—— 權威定義

來源:`memory/_shared/projects/trinity-state.md`(權威,非我發明)

> 「**ID 提供事實 → GS 落決定 → WD 推演後果 + 事後評分。**」
> 「**為何兵棋(WD)腿最便宜又最值錢:** WD 係 Trinity 唯一可以**客觀評分**嘅部門 —— 預測對照實際 → 校準曲線 / Brier score。紅隊無得量度,WD 有。而 WD 正好構成閉環:GS 落計劃 → WD 推演後果 → 實際發生 → 回頭評分(同時評 GS 同 WD)。」

### 2.1 關鍵區分:**閉環 ≠ 校準**

| | 評嘅對象 | 需要事前預測? | 誰做 |
|---|---|---|---|
| **閉環** | 結果(outcome → cohort → 政策證據) | ❌ | **GS 已有**(`learning.py` / `cohort.py` / learning gate n≥3 → policy evidence) |
| **校準** | 預測(事前推演 vs 實際) | ✅ **必須** | **只有 WD** |

**mandate §7 禁止 GS 預測**(無目標價、無次日預測、無 timing model)。
→ 所以 GS **法律上做唔到「事前預測 + 事後評分」**。呢個就係 WD 存在嘅理由,**唔係重複 GS**。

**結論:**
- 要「**閉環**」→ **唔需要 WD**(GS 嘅鏈已經足夠閉合)。
- 要「**可評分校準**」（即真正量度能力）→ **需要 WD**。
- 冇 WD:GS 嘅「學習」只係對已發生結果嘅**事後統計**,唔係可驗證嘅預測能力。

### 2.2 現況:WD **完全唔存在**

- `profiles/` 只有角色席位:`gs-1-cos`~`gs-7-requirements` 與 `gs-r`（紅隊）
- **冇 WD profile、冇任何兵棋 code**(已 grep 全 `scripts/`,零命中)

## 3. 閉環真實現況（`gs/arch` 實際記錄數,2026-09-21）

```
raw_evidence        20   ← 唯一有數嘅一層
normalized_evidence  0
assessment           0
decision             0
execution            0
outcome              0
cohort               0   ← CLI:"cohort layer is empty — no decision has been recorded yet"
policy               0
factor               0
mechanism            0
```

**閉環連一次都冇跑過。** `trinity-state.md` 要求「**跑 8 週** → 記錄結果,量度方法事先寫死」:
今日係 20 條證據入、**零決定、零執行、零結果**。

## 4. Financial staff —— 只需要一半

| 層 | 需要人? | 實測證據 |
|---|---|---|
| 財務數字(ROE／毛利率／現金流) | ❌ **唔需要** | SEC EDGAR XBRL:**無 key、免費、0.4 秒**;回傳 264 條股東權益記錄(附 `form` 10-Q + `end` 日期)+ 淨利 → ROE 可自動計算、有出處 |
| 判斷(行業週期／監管／價值陷阱／同業) | ✅ **需要**(seat 或 ID) | 要推理 + 引用來源,唔係查數 |

**API 為何係瓶頸**:facts layer 只提供 `pe_ttm, pb, market_val, earnings_yield, book_yield, price, turnover`。
篩選器自己寫明:「**quality (ROE, margins, cash flow) and news must be verified per name before any position**」。
→ **任何要求 ROE／毛利率／現金流嘅證據門檻,單靠 API 永遠無法滿足。**

**警告(已寫入 skill)**:冇數據源嘅 LLM「財務專員」只會產生幻覺數字 → 違反無捏造規則。**來源比座位重要。**

## 5. 正確次序（如果將來要動）

| 步 | 需要 | 現況 |
|---|---|---|
| 1 | 有東西入去(證據) | 20 條,但冇一條係目標公司財務基本面 |
| 2 | 有事發生(決定 + 執行) | 0 —— 冇證據就冇決定 |
| 3 | 有結果記錄 | 0 |
| 4 | 加 WD 去**評分** | WD 唔存在 |

**WD 係第 4 步嘅部門。加 WD 今日 = 多一個無嘢可評分嘅部門。**

## 6. 會改變局面嘅條件（資訊,非建議）

1. 有一個 **ROE／毛利／現金流來源**(US 已證明免費可行;HK 需處理 PDF)
2. 或 Commander 決定接受**非基本面**嘅證據類別
3. 或 Commander 決定由 ID 提供(注意:IR 通道 0 回覆,且 ID 屬另一部門 → CAKE 規則:先問 owner)

**真正嘅限制唔係部門數目,係零決定。而零決定係因為零證據。**
