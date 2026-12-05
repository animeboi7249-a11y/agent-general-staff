# AAR(After-Action Review)範本 — 每格必填,「無」都要寫「無」

> 寫完之後,對應事件要入 `gs.py fingerprint`(指紋計數),AAR 本身入 `gs.py aar`。

**Mission ID:**
**日期:**
**結果:** COMPLETED / FAILED / KILLED

---

**EXPECTED**(我們以為會點)
**OBSERVED**(實際發生咩 —— 附證據路徑)
**DELTA**(差喺邊)
**CAUSE**(根因;未確定要寫 UNKNOWN 並列出假設)

**FAILED ASSUMPTION**(邊個假設錯咗)

**EVIDENCE**(可查路徑)

**LESSON**(必須係以下其中一種,唔准寫「下次小心」)
- [ ] 可行動規則:______
- [ ] 已建 regression fixture(路徑):______
- [ ] 無可行動(理由):______

**CAPABILITY**(要唔要更新 capability matrix / skill)

**DOCTRINE**(要唔要提請改規則 —— 要經 Commander 批)

**FINGERPRINT**(寫入指紋,令重複可自動偵測)
- fp:______  subsystem:______  root_cause_type:______
