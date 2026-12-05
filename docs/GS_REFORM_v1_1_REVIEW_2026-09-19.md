# GS REFORM v1.1 — 全架構審閱報告

**日期:** 2026-09-19
**審閱者:** main assistant (Manager / 001)
**底本:** PROJECT TRINITY — GENERAL STAFF REFORM v1.0(Commander + GPT,48 節)
**方法:** 逐節審閱(§0–§40 逐條與 Commander 對答定案;§41–§48 元層於本報告合併處理)
**Gate 狀態:** §15.4E 獨立挑戰 **WAIVED**(Gemini web 不可用:driver 掛 >11 分鐘、零 usage log、Commander 帳號無新 chat)。已記入 `logs/proposal_gate.log`(2026-09-17 19:39)。**本報告為單一模型審閱,未經第二模型挑戰。**

---

## 1. 總結判定

| 維度 | v1.0 審閱 | v1.1 修訂後 |
|---|---|---|
| 目標架構 | A− | A− |
| 可執行性 | **C** | **B+** |
| 成本可控性 | 未評估 | 可控(零新常駐、零新 agent、1 script) |
| 最大剩餘風險 | 文件化 ≠ 制度化 | 缺少 baseline 數據 + 未經獨立挑戰 |

**核心判斷不變:** 呢份文件嘅**思想係對嘅**,問題從來唔係方向,而係「有冇 artifact、有冇 witness、有冇機械檢查」。v1.1 已為每一節補上呢三樣。

---

## 2. 逐節判定表(§0–§48)

| 節 | 判定 | 一句理由 |
|---|---|---|
| §0 執行定義 | FIX | 加 4 條可證偽測試(離線存在 / 有人離場 / 權威指向紀錄 / 新人可接手) |
| §1 根本改革 | KEEP | 五個「≈」升格為驗收測試;補 root cause(冇 artifact 層)+ scope 收窄 |
| §2 新 GS 圖 | FIX | ID/WD 改平級;拆「權威圖 / 執行圖」兩張 |
| §3 三部門關係 | KEEP | 加一條:GS→ID 只存在 IR |
| §4 權威 | KEEP | 加:驗證獨立性、保留事項不可下放、`internal execution` 定義 |
| §5 七個 function | FIX | 全建(Commander 決定)但全部事件觸發;每席位補觸發/產出/空缺 |
| §6 常設+pool+臨時 | KEEP | 加空缺規則、臨時 cell 退役、入池 n≥3、script 優先於 LLM |
| §7 Staff Formation | KEEP | 加欄位化、cell registry、減法規則、recurring 量化、無 bot 實作 |
| §8 Prime 角色 | **FIX→不採用** | 改寫為 runtime capability contract;Prime 標「已研究、不採用」 |
| §9 Runtime≠權威 | KEEP | 加:技術能力≠授權、runtime 動作要帶 mission_id、無 mission_id 背景工作=違規 |
| §10 Staff Method | KEEP | 分級路徑;Deliberation 正式編入 6a/6b/6c;每步要 artifact |
| §11 Mission Intake | KEEP | 加 Schwerpunkt 必填、success criteria 綁證據、欄位分必填/選填、一句式確認 |
| §12 Staff Estimate | KEEP | decision criteria 移前;unknown 帶 impact+deadline;assumption 帶 owner/過期 |
| §13 ID 介面 | KEEP | IR 走 subsystem-x;機械友好格式;兩條授權線分離;GS 可請求不可單方面開 ID LLM |
| §14 QIA + Topology | KEEP | QIA=概念(判斷層);寫入權分離;三個跨域接口;QIA 回流四步 |
| §15 COA | KEEP | 2–3 條;強制 COA-0(唔做);標可逆性+T 級;assumptions 清單;cost 具體 |
| §16 WD 介面 | KEEP→DORMANT | WD 未建;用「紅隊 session」做替身;設啟用觸發條件 |
| §17 Mission Orders | KEEP | 帶 tier+R 級;方法自由唔可以改 end state;有效期;Resources 具體 |
| §18 唔係 agent 自由 | KEEP | 併入自主權格;加「沉默≠授權」「唔可以借用權限」 |
| §19 Execution Lifecycle | KEEP | 每轉移加 guard condition;WAITING/BLOCKED 分開;狀態帶期限;CONTAIN 定義 |
| §20 Persistent Missions | KEEP | 6 類加第 7 類 STANDING DIRECTIVE;喚醒成本閘;persistent≠常駐 process |
| §21 Staff Communication | KEEP | 直連只限資訊;訊息帶類型;禁「幫手越權」;need-to-know;失聯≠默許 |
| §22 Executor Selection | KEEP | 矩陣自動生成;n≥5;加 spec_defect 欄;backup executor |
| §23 Staff Qualification | KEEP | JSONL;AAR 後更新;降級路徑;資格≠身份;failure_patterns;training 可行動 |
| §24 Rotation | KEEP | 翻譯為「capability 服務多 function」;防席位壟斷;知識回流;安全位唔輪 |
| §25 Skills | KEEP | 可跑檢查;失效條件+驗證日期;無機密;owner+review date;先查現成 |
| §26 Continual Harness | KEEP | 改前備份+diff;trial+measure 用 CQL;單一變數;防 salami 漂移;review date |
| §27 Memory Architecture | KEEP | 六層對應現實:只有第 4、5 層係新;寫入權分離;升級不跳級 |
| §28 AAR | KEEP | 觸發條件寫死;JSONL 可 grep;接 QIA outcome;禁「下次小心」;要量改善 |
| §29 Learning Gates | KEEP | 每級機械判準;加 **fingerprint + 自動計數**;不跳級;SUPERSEDED 出口;上限 |
| §30 Change Control | KEEP | 加「唔改會點」;rollback 具體;measure 帶期限;T1/T2 分流;記錄未採用提案 |
| §31 和平時期工作 | KEEP | 寄生既有 cron;**動態成本閾值(通知 2× / 自動暫停 5×)**;無變化係合法結論 |
| §32 Capability Gap | KEEP | 帶 owner+期限;入口=board task;三選一決定日;防偽造 gap;上限 3–5 |
| §33 唔優化 agent 數 | KEEP | 每指標要 baseline+量法;防 Goodhart(配對指標);Commander burden 客觀定義 |
| §34 Runtime Architecture | KEEP | 四層權威寫死;狀態單一來源;compaction 風險;復原要驗;唔加新 runtime |
| §35 Security Boundary | KEEP | 分區執行;唔准假設沙盒;憑證用 hash;T4 逐次批;刪除三樣;審計 |
| §36 Real-World Action | KEEP | 每類動作要事實來源;記外部 ID;超時=UNKNOWN;重試要 idempotent |
| §37 Escalation Policy | KEEP | 固定格式;分「要決定/通知」;帶 default 動作;監控次數;禁推卸 |
| §38 Branches/Sequels | KEEP | 觸發條件機械可檢;預先授權;指定對比 owner;replan 留痕;上限 3 |
| §39 三個 Graph | KEEP | 寫入權=機械保證;只 2 個跨域接口;讀可跨域寫不可;禁 auto-promote |
| §40 Final Loop | FIX | 重畫 v1.1:標 artifact / T 級 / bypass / failure 出口 / 標 DORMANT 同「不採用」 |
| §41 五原則 | KEEP | 制度>人格、方法>數量、使命>微管、執行>報告、學習>自我改寫 — 全部保留 |
| §42 Prime 貢獻 | **CUT** | Prime 不採用;改為 runtime capability contract 嘅參考 |
| §43 Prime 不控制 | KEEP | 內容正確(GS/Commander/ID/WD 權威唔屬 runtime),保留為通用條文 |
| §44 修好什麼 | KEEP | 對照表有效,但「New GS」欄要按 v1.1 更新 |
| §45 GS 最終定義 | KEEP | 不取代 Commander/ID/WD — 正確 |
| §46 最終關係圖 | FIX | 同 §2(ID/WD 平級、拆圖) |
| §47 Status Rule | KEEP | 係全份文件最重要嘅自律條款,原封保留 |
| §48 Source Basis | KEEP | 歷史誠實聲明正確;Prime 部分改標「不採用」 |

---

## 3. 已定案嘅新增條文(按主題)

### 3.1 可證偽定義(§0)
1. LLM 全停時 GS 仍然存在(檔案在 = 制度在,唔係 persona)
2. 有人離場,function 仍然被履行(空缺規則)
3. 權威可以指向一份紀錄,而唔係一段對話
4. 新人可以只讀紀錄接手

### 3.2 權威與自主
- **自主權 = f(可逆性, 外部性)**;分級 **T1–T4**(T1 自動、T2 試行、T3 通知、T4 你簽)
- 升格規則:T1/T2 一旦不可逆或有外部效果 → 即時 T4,冇例外
- 降格只有 CoS 可以,要寫理由,你抽檢;**T4 永遠唔可以降**
- **沉默 ≠ 授權**;**權限唔可以借用**(緊急例外只限防止即時損害 + 事後立即報告)
- 技術能力 ≠ 授權;runtime 動作要帶 mission_id
- 完成聲明唔可以由發出者或執行者自己確認(**驗證獨立性**)
- 保留事項(不可逆 / 對外承諾 / 憲法)唔可以代簽、唔可以下放

### 3.3 組織與席位
- 七個 function **全部建立**,但**全部事件觸發**;只有 CoS 有 Telegram bot
- 每個席位必須有:觸發條件 / 產出 artifact / 空缺規則 / **review date(建議 90 日)**
- 新席位 = 你批;臨時 cell(mission-scoped、零花費、零外部效果)= CoS 可自決但留痕
- 撤銷準則 6 條(零觸發 / 零決定影響 / 可被吸收 / 已被機械取代 / 成本>價值 / UNMANNED)
- 防席位壟斷:任何 function 唔可以長期只有一個 executor

### 3.4 成本控制
- **零新增常駐 process、零新增 agent、1 個 script(`gs.py`)**
- 和平時期工作寄生於既有 cron
- 動態閾值:**2× baseline 通知、5× 自動暫停+通知**(Baseline 未量之前唔會生效)
- 喚醒成本閘:冇新資料 = 唔做嘢直接睡;連續 N 次無變化 → 降頻或停
- 機會探索上限:零花費 + 唔加 process + 一個 session 內

### 3.5 學習(機械化)
- AAR 九格 → 一行 **JSONL**(可 grep 統計)
- **Fingerprint + 自動計數**:受控詞彙(如 `silent-failure` / `false-DONE` / `acl-denied`),count ≥2 = REPEATED,**寫入時自動查數**,唔靠記憶
- 升級階梯每級有機械判準(n≥3、A/B、30 日運行證據);**唔准跳級**;**你批才入 doctrine**
- 降級路徑 + SUPERSEDED 出口 + 每級數量上限
- 學習成效唯一證據 = 同類任務 A/B 有改善(記憶數目唔算證據)

### 3.6 記憶對應現實(§27 關鍵發現)
六層之中**只有兩層係新**:
- 第 4 層 STAFF KNOWLEDGE → capability matrix(新)
- 第 5 層 MISSION STATE → mission store(新)
其餘四層已有載體(規則書 / AGENTS.md / decision memory + archive + CQL / sessions+executions.db+child agents)。
QIA 回流四步:IN(guard 必讀,命中同冇命中都記)→ USE(標 used)→ OUT(寫 outcome,帶 task_id)→ PROMOTE(n≥3 升格)。
**強制點 = mission 狀態機**:冇 outcome 記錄 → mission close 唔到。

### 3.7 真實性(§36)
- 每類外部動作要定義**事實來源**(API 查回 / HTTP+hash / message id / 檔案 hash)
- 要記**外部 ID**(交易號 / message id / commit sha)
- 超時或失敗 = **UNKNOWN**,唔准當成功
- 重試要 idempotent,冇 key = 唔准自動重試

---

## 4. 刪除 / 降級清單

| 項目 | 處置 | 理由 |
|---|---|---|
| Prime Agent(§8/§34/§42) | **不採用** | 零新增常駐嘅底線 + 官方自述「not a security sandbox」+ 功能與 Hermes 重疊 + 需另立評估 |
| WD(§16) | **DORMANT** | 未建;用紅隊 session 替身;設啟用觸發條件(累積 ≥N 個 R4–R5 且紅隊不足) |
| §2 / §46 圖 | 重畫 | ID/WD 平級;制度層與技術層分開 |
| 舊 GS 名分與舊權威模型 | 廢除(聲明層) | 機制分步遷移(唔 big-bang,接 §47) |
| 「活動量」指標 | 降為附註 | 報告數/任務數唔係價值 |

---

## 5. 未解問題(Open Items)

1. **WD 建唔建、幾時建** — 未定(需要真實 R4–R5 累積證據)
2. **QIA `guard` + 第一個只讀 handler** — 待你批(現行規矩:handlers 未批唔准註冊)
3. **0-LLM lock**(`INTEL_LLM_ENABLED=0`) — 你未落明確指令;ID/subsystem-x 現行機械模式
4. **Gemini gate 修復** — §15.4 獨立挑戰目前靠 waiver;未修好之前所有重大提案都缺第二模型證據
5. **Baseline 未量** — 所有動態閾值(2×/5×)同效果量度都要 baseline 才生效
6. **§41–§48 未逐節對答** — 本報告合併處理(判定多為 KEEP,僅 §42/§46 需改)

---

## 6. 實證:今日兩單事件點中設計條文

| 事件 | 命中條文 | 結論 |
|---|---|---|
| subsystem-x 靜默死亡 2.5 日(09-16 19:27 → 09-19 02:15) | §19 狀態帶期限、§29 fingerprint(`silent-failure`)、§6 席位 review date、§24 防壟斷 | 設計條文成立:「移除監控須留 review date」係真實需求,唔係理論 |
| Baidu 頑固檔 5 種方法刪唔到(ACL deny + shell extension 被 explorer 載入) | §35 權限最小化 + 逐次 UAC + 審計、§36 外部事實來源 | 刪除流程(清單+回收筒路徑+例外授權+審計)係必需,已有模板 |

---

## 7. 建議下一步(最小切片)

- **Step 0 — Baseline(唔改任何嘢)**
 從既有日誌機械抽 5 個數:任務完成率 / false-DONE 率 / rework 次數 / Commander 干預次數 / time-to-verify。
 **理由:** 冇 baseline,改革永遠證明唔到有效;亦係動態成本閾值嘅前提。
- **Step 1 — 一個 mission class 走完全程**(建議:資料完整性校驗,有現成 live case)
 Mission Record → Order → 執行 → 驗證 → AAR,全部落 artifact。
- **Step 2 — 跑 3 次 AAR 之後**,才決定 GS-2 / GS-4 要唔要正式化(接 §47 DESIGN→SHADOW→ONE FUNCTION→VERIFY→EXPAND)

---

## 8. 誠實聲明

- 本報告 **未經獨立(第二模型)挑戰**;§15.4E 目前以 Commander waiver 運作。
- §0–§40 係逐節與 Commander 對答定案;§41–§48 屬合併處理,未逐條對答。
- 報告內所有「實證」均附可查來源;凡未確定者已標 UNKNOWN,冇當成事實。
