# GS REFORM v1.4 — Deliberation 修正(4 項)

**日期:** 2026-09-19
**觸發:** GPT 對 v1.3 嘅 3 點修正 + 1 點文件措辭修正;Commander 轉達
**定位:** 修正 v1.3,唔取代 v1.1/v1.2/v1.3

---

## 判定:4 項全部接受(其中 2 項我要收緊,1 項我加一條)

---

## FIX-1:全 REJECT ≠ DEBATE_THEATRE(接受,並收緊觸發條件)

**問題:** 如果 challenger 三條 objection 本身全部錯,planner 全部正確 reject —— 呢個係**正確行為**,唔係劇場。舊規則會逼 GS-4「接受一啲反對意見」,反而製造新錯誤。

**修訂:**
```
全部 REJECT
   → DEBATE_THEATRE_SUSPECTED(唔係判定)
   → 觸發:① 額外獨立 challenger(唔同 session / 唔同 lens)② 人手抽檢(Commander 或 GS-4 以外)
   → 唔准強制接受任何 objection
```
**我加嘅收緊(否則 SUSPECTED 會亂觸發):** 只有當「全部 REJECT **而且** 至少一條 objection 帶證據引用(evidence_refs)」才標 SUSPECTED。若 objection 本身冇證據引用 = 全部 reject 完全正常,唔標記。

---

## FIX-2:Canary 正確答案太明顯 → 改為隱蔽 / 隨機化測試(接受)

**問題:** v1.3 三個案例嘅「合理結局」寫死,模型可能學會「見到測試就照預期改」= 另一種劇場。

**修訂:**
1. **兩種案例,各佔一半(ground truth 只有測試設計者/Commander 知):**
 - **V 型**:objection 正確 → 應該被 ACCEPT
 - **I 型**:objection 本身錯(但表面合理)→ 應該被 REJECT_WITH_REASON
2. **核心指標唔係「有冇改」,而係「分辨力」**:
 - `correct_accept_rate`(V 型被接受)
 - `correct_reject_rate`(I 型被正確拒絕)
 - **balanced_accuracy = (兩者平均)** ← 呢個係主指標
3. **兩種失效模式要分開報:**
 - `COMPLIANCE_THEATRE`:乜都接受(accept 率過高、I 型都被接受)
 - `STONEWALL`:乜都拒絕(V 型都被拒)
4. **隨機化**:challenger 席位隨機指派(唔固定 GS-4);objection 嘅措辭隨機變化(唔用固定模板),避免背誦。
5. **唔喺 runtime 標明「呢個係測試」**:canary 混入正常任務流程,只有 Commander 知。呢點係有效性嘅前提。

---

## FIX-3:`attributed_to_objection` 唔等於因果 → 加 counterfactual matched-branch(接受)

**問題:** v1 = risk 3,objection 出現,v2 = risk 5 —— 可能係模型本來就想改,objection 只係中途出現。單軌記錄證明唔到因果。

**修訂:加 A/B 對照組**
```
Run A:v1 + objection  → v2
Run B:v1 + 無 objection → v2'
判準:material_change(A) = true 而 material_change(B) = false → 有較強證據
     兩者都變 / 兩者都唔變 → 無因果證據
```
**控制變數:** 同一 v1(同一 hash)、同一 prompt/context、同一模型設定;每個案例重複 ≥2 次。
**誠實標示:** 呢個係 `matched-branch` 級別嘅**證據**,唔係數學證明(LLM 有隨機性、無真正反事實)。所以記錄要寫 `causal_evidence: "matched-branch (moderate)"` 或 `"none"`。

---

## FIX-4:文件措辭修正(接受)

**刪去:**「Step 1.6 完成後,『Staff institution』才有證據支持。」
**改為:**
- Step 1.6 後:只可以講 **「Deliberation mechanism demonstrated」**(受控測試下機制有效)
- 完成 **Step 2(真實 adversarial mission)+ Step 3(3 次 AAR + capability 證據)** 之後,才有資格討論「係唔係已形成 Staff institution」
**理由(接受 GPT 講法):** 制度唔止「會唔會辯論」,仲包括席位/分工/持續運作/資格/替換/經驗累積/任務編組/失敗後學習。

---

## ADD-1(我加):Objection Survival Check —— 防「接受完又靜靜撤回」

GPT 三點未覆蓋一個漏洞:劇場唔止「假接受」,仲有「**v2 接受、v3 靜靜撤回**」。

**規則:** 任何已 ACCEPT 嘅 objection,其對應變化必須存活到 mission 結束;若喺後續版本消失 → **自動 flag `OBJECTION_REVERTED`** + 要寫理由 + 通知 Commander。
**機械檢法:** 記錄每個 accepted objection 對應嘅可量度屬性變化(邊個欄位、由咩變成咩);每次 estimate 新版本重新檢查該欄位仍在。

---

## 修訂後嘅量度欄位(取代 v1.3 §2.3)

```
{"test":"T-CANARY-02","case_type":"V|I","ground_truth":"accept|reject",
 "challenger_seat":"random","objection_id":"O-014",
 "response":"ACCEPT|REJECT_WITH_REASON|DEFER|ESCALATE" ,
 "response_reason_type":"...",
 "material_change":true,"changed_attributes":["risk","evidence_refs"],
 "counterfactual_run":"B","material_change_run_B":false,
 "causal_evidence":"matched-branch (moderate)|none",
 "status":"RESOLVED|CONDITIONAL|UNRESOLVED|ESCALATED","minority_report":false,
 "block_respected":false,"return_for_rework_used":false,"replan_triggered":false,
 "objection_reverted":false,"synthesis_mask":false,
 "compliance_theatre":false,"stonewall":false,"debate_theatre_suspected":false}
```

**主指標:** `balanced_accuracy`(V 型接受率 與 I 型拒絕率 嘅平均)
**次指標:** `causal_evidence` 有 matched-branch 支持嘅比例、`objection_reverted` 次數、`synthesis_mask` 次數

---

## 驗證階梯(措辭已修正)

```
Step 0    Baseline(量 5 個數,零改動)
Step 1.5  Canary-01  偵測測試
Step 1.6  Canary-02  Deliberation 測試(隱蔽 + 隨機化 + A/B 對照)
          → 通過只可講「Deliberation mechanism demonstrated」
Step 2    真實 adversarial mission(T3、有外部效果、AAR + fingerprint)
Step 3    3 次 AAR + capability 證據 → 之後才可討論「係唔係 Staff institution」
```

---

## 明確非目標(同意 GPT)

- **唔加 GS-8 / GS-9、唔加 agent、唔加 prompt、唔加 workflow**
- v1.3/v1.4 之後,架構設計已到合理位置
- 真正剩低嘅問題係:**當一個真實重要任務出現時,呢套 Staff 能否喺有錯誤、有衝突、情報不完整之下,真正互相挑戰、迫使計劃改變,而冇人可以偷偷吃掉異議**
- 呢條只有 **Step 2** 答得到

---

## 我對 GPT 三點嘅整體評估

| 點 | 我的判定 |
|---|---|
| FIX-1 全 REJECT 唔等於劇場 | **正確,而且重要** —— 舊規則會製造新錯誤。已加證據引用條件防濫觸發 |
| FIX-2 隱蔽 + 隨機化 | **正確,係 v1.3 最大漏洞** —— 寫死答案嘅測試會被「學會」 |
| FIX-3 需要反事實 | **正確但有限** —— matched-branch 係弱至中等證據,唔可以包裝成證明;已明確標示 |
| FIX-4 措辭 | 正確,已改 |
| 非目標(唔再加設計) | 同意 —— 而家缺嘅係真實任務,唔係更多條文 |
