# GS-Min v0.1 — 最小可行制度化 General Staff(設計草案)

日期:2026-09-17 · 狀態:DRAFT(未經 Gemini gate、未呈司令)
來源:PROJECT TRINITY GS Reform v1.0(司令)+ Manager 審查 10 點

---

## 0. 設計前提(3 條)

- **P1** 制度 = 檔案 + **可機械檢查嘅狀態轉移**,唔係新 agent。
- **P2** function = **artifact + owner(role-hat)**,唔係常駐 process。
- **P3** 一切完成聲明必須有**外部證據**;claim ≠ observed ≠ verified。

成本上限:新增 0 個 agent、0 個常駐 process、1 個 script。

---

## 1. 七個 function → 實際載體(唔係七個 agent)

| Function | 載體 | 何時醒 |
|---|---|---|
| GS-1 Chief | main/001 角色 + mission 檔 | 有 mission 時 |
| GS-2 Plans | COA 檔(唔常駐) | 非平凡 mission |
| GS-3 Ops | mission 狀態轉移 | 執行中 |
| GS-4 Control/Verification | `gs.py verify` + evidence 檔 | 每次完成聲明 |
| GS-5 Doctrine | AAR 檔 → lessons 追加 | mission 收尾 |
| GS-6 Capability | `capability_matrix.jsonl` | 每次 mission 後 |
| GS-7 Liaison | 現有 kanban board task | 跨部門時 |

**和平時期工作** = 寄生於既有 cron job(唔新開常駐 agent)。

---

## 2. 四個 schema(落地檔案,全部在 `store/`)

1. `mission.json` — id / intent / objective / end_state / constraints /
   authority_level(R0–R5) / success_criteria[] / verification{type,artifact|command} /
   escalation[] / priority / status / owner / created
2. `order.md` — Mission Order: Mission / Purpose / End State / Authority /
   Constraints / Reporting / Escalation + **Verification**
3. `verification.md` — 每個 task class 嘅「完成證據」定義表(機械可檢)
4. `aar.md` — EXPECTED / OBSERVED / DELTA / CAUSE / FAILED_ASSUMPTION /
   EVIDENCE / LESSON / CAPABILITY / DOCTRINE

## 3. 狀態機(script 可強制)

`PLANNED → AUTHORIZED → ACTIVE → {VERIFYING → COMPLETED | FAILED | PAUSED}`

鐵規:**冇 verification artifact → script 拒絕寫 COMPLETED**。

## 4. 三個 graph → 對應現有載體(唔互通寫入)

- Org graph → roster + board + OWNERSHIP_MANIFEST
- Execution graph → `gs/` mission store + `cron/executions.db`
- World graph → ID / QIA / kernel

規則:世界事實只由 ID 寫;執行狀態只由 gs store 寫;**禁止自動 promote**。

## 5. Step 0 — Baseline(唔改任何嘢)

由既有日誌機械抽 5 個數:
M1 任務完成率 · M2 false-DONE 率(完成後 7 日內被重開)· M3 rework 次數 ·
M4 Commander 干預次數 · M5 time-to-verify(claim → 證據)。

## 6. Step 1 — 試點 mission class

**資料完整性校驗**(live case:DSE 2022 中文卷一 3 頁 vs 其他年 14–17 頁)。
走完 Mission Record → Order → 執行 → 驗證 → AAR,跑 3 次後才決定 GS-2/GS-4 要唔要升格。

## 7. 已知風險

- R1 變文件墳墓 → mitigation:`gs.py` 拒非法狀態轉移 + 每 mission 一次 AAR
- R2 官僚化拖慢例行工作 → mitigation:只 major mission 用,小任務走現有流程
- R3 同 kanban 重複 → mitigation:board 仍係唯一 communication channel,gs store 只存 mission 骨架
