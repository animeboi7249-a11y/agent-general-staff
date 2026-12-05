# Objection Record(範本 — 由 gs.py objection / respond 寫入)

**Objection ID:** O-XXX
**Mission:** M-XXX
**Raised by:** GS-__ (challenger;唔可以係 COA 作者或執行者)
**Type(必選一):** FACTUAL_ERROR / MISSING_EVIDENCE / INVALID_ASSUMPTION / AUTHORITY_CONFLICT /
RISK / ALTERNATIVE_EXPLANATION / TECHNICAL_FAILURE / UNKNOWN
**Evidence refs:**(冇 = 唔計入 DEBATE_THEATRE_SUSPECTED)
**Statement:**(一句講清反對咩)

---

## Response(MUST_BE_ANSWERED — 冇回應會自動 escalate)

**Responded by:**
**Response:** ACCEPT / REJECT_WITH_REASON / DEFER / ESCALATE
**Reason type:**(REJECT 只准 EVIDENCE 或 AUTHORITY —— 唔准「多數意見」或「時間緊」)
**Changed attributes(ACCEPT 必填,≥1 項):** cost / risk / dependencies / tier / evidence_refs
**Note:**

## Status
RESOLVED / CONDITIONAL / UNRESOLVED / ESCALATED

> **UNRESOLVED 係合法結果** —— 保留 minority report 交 Commander 裁決,唔准強行共識。
> 已 ACCEPT 嘅變化必須存活到 mission 結束;消失 = `OBJECTION_REVERTED`(gs.py check 會 flag)。
