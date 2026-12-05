"""Layered GS store: append-only, hash-chained JSONL per data layer + a DERIVED SQLite query index.

Mandate s21: RAW EVIDENCE / NORMALIZED EVIDENCE / ASSESSMENT / DECISION / EXECUTION / OUTCOME /
COHORT / POLICY are separate layers — not one JSONL and not markdown prose. The hash-chained JSONL
stays the audit record of authority; `arch.db` is a derived index that can be deleted and rebuilt
from the JSONL at any time (so a lost index can never fabricate state — same self-healing principle
as `equity_peak.json`).

Writes validate the contract for that layer BEFORE the record is appended: a record that violates
its contract is refused, never stored with a warning.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from .contracts import (
    Assessment,
    CohortRecord,
    ContractError,
    Decision,
    Evidence,
    ExecutionIntent,
    ExecutionResult,
    Factor,
    Mechanism,
    PolicyRecord,
    assert_no_forecast_fields,
)
from .enums import DataLayer

# layer -> (contract class, id field)
LAYER_CONTRACTS = {
    DataLayer.RAW_EVIDENCE.value: (Evidence, "evidence_id"),
    DataLayer.NORMALIZED_EVIDENCE.value: (Evidence, "evidence_id"),
    DataLayer.ASSESSMENT.value: (Assessment, "assessment_id"),
    DataLayer.DECISION.value: (Decision, "decision_id"),
    DataLayer.EXECUTION.value: (ExecutionIntent, "intent_id"),
    DataLayer.OUTCOME.value: (ExecutionResult, "result_id"),
    DataLayer.COHORT.value: (CohortRecord, "cohort_id"),
    DataLayer.POLICY.value: (PolicyRecord, "policy_id"),
}
# factors and mechanisms are attached evidence-side objects, kept in their own layers
AUX_CONTRACTS = {"factor": (Factor, "factor_id"), "mechanism": (Mechanism, "mechanism_id")}

GENESIS = "GENESIS"


class StoreError(RuntimeError):
    pass


def _digest(prev: str, payload: dict, ts: str) -> str:
    body = json.dumps({"prev": prev, "ts": ts, "payload": payload}, sort_keys=True,
                      ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:32]


class ArchStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "arch.db"

    # ------------------------------------------------------------------ write path
    def _path(self, layer: str) -> Path:
        return self.root / f"{layer}.jsonl"

    def append(self, layer: str, record) -> dict:
        """Validate against the layer contract, then append with a hash-chain link."""
        if layer in LAYER_CONTRACTS:
            cls, _ = LAYER_CONTRACTS[layer]
        elif layer in AUX_CONTRACTS:
            cls, _ = AUX_CONTRACTS[layer]
        else:
            raise StoreError(f"unknown layer '{layer}'; legal: {sorted(list(LAYER_CONTRACTS) + list(AUX_CONTRACTS))}")
        payload = record.to_dict() if hasattr(record, "to_dict") else dict(record)
        assert_no_forecast_fields(payload, layer)     # s7: no price/timing oracle, on ANY layer
        try:
            cls(**payload)                  # raises ContractError if the record violates the contract
        except TypeError as e:
            raise ContractError(f"{layer}: record does not match its contract — {e}") from None

        rows = self.load(layer)
        prev = rows[-1]["hash"] if rows else GENESIS
        ts = payload.get("created_at") or payload.get("decided_at") or payload.get("ts") or ""
        rec = {"ts": ts, "layer": layer, "payload": payload, "prev": prev,
               "hash": _digest(prev, payload, ts)}
        with self._path(layer).open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    # ------------------------------------------------------------------ read path
    def load(self, layer: str) -> list[dict]:
        p = self._path(layer)
        if not p.exists():
            return []
        out = []
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                out.append(json.loads(line))
        return out

    def payloads(self, layer: str) -> list[dict]:
        return [r["payload"] for r in self.load(layer)]

    def current(self, layer: str) -> list[dict]:
        """The CURRENT state: the latest record per id (the store is append-only, so an update is an
        append). History stays in `payloads()`; invariants and the audit trace read `current()`."""
        spec = LAYER_CONTRACTS.get(layer) or AUX_CONTRACTS.get(layer)
        if not spec:
            return self.payloads(layer)
        idf = spec[1]
        out: dict = {}
        for p in self.payloads(layer):
            key = p.get(idf)
            out[key] = p                     # later records overwrite earlier ones for the same id
        return list(out.values())

    def latest(self, layer: str, ident: str) -> dict | None:
        spec = LAYER_CONTRACTS.get(layer) or AUX_CONTRACTS.get(layer)
        idf = spec[1] if spec else "id"
        for p in self.current(layer):
            if p.get(idf) == ident:
                return p
        return None

    def by_id(self, layer: str, ident: str) -> dict | None:
        _, idf = LAYER_CONTRACTS.get(layer, (None, None)) or AUX_CONTRACTS.get(layer, (None, None))
        for p in self.payloads(layer):
            if p.get(idf) == ident:
                return p
        return None

    def verify_chain(self) -> list[str]:
        """Recompute every link. Any mismatch is a problem — the store is the audit record."""
        problems = []
        for layer in list(LAYER_CONTRACTS) + list(AUX_CONTRACTS):
            prev = GENESIS
            for i, r in enumerate(self.load(layer)):
                if r.get("prev") != prev:
                    problems.append(f"{layer}[{i}]: prev mismatch")
                if _digest(r.get("prev", ""), r.get("payload", {}), r.get("ts", "")) != r.get("hash"):
                    problems.append(f"{layer}[{i}]: hash mismatch (record altered)")
                prev = r.get("hash", "")
        return problems

    # ------------------------------------------------------------------ derived index
    def rebuild_index(self) -> Path:
        """Delete and rebuild the SQLite query index from the JSONL. Derived, never authoritative."""
        if self.db.exists():
            self.db.unlink()
        con = sqlite3.connect(self.db)
        try:
            for layer in list(LAYER_CONTRACTS) + list(AUX_CONTRACTS):
                rowset = self.load(layer)
                if not rowset:
                    continue
                cols = sorted({k for r in rowset for k in r["payload"]})
                coldefs = ", ".join(f'"{c}" TEXT' for c in cols)
                con.execute(f'CREATE TABLE "{layer}" (_seq INTEGER PRIMARY KEY, {coldefs})')
                for i, r in enumerate(rowset, 1):
                    vals = []
                    for c in cols:
                        v = r["payload"].get(c)
                        vals.append(json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
                    qs = ", ".join("?" * (len(cols) + 1))
                    con.execute(f'INSERT INTO "{layer}" (_seq, {", ".join(chr(34)+c+chr(34) for c in cols)}) VALUES ({qs})',
                                [i] + vals)
                con.execute(f'CREATE TABLE "_hashes_{layer}" (_seq INTEGER PRIMARY KEY, hash TEXT, prev TEXT)')
                for i, r in enumerate(rowset, 1):
                    con.execute(f'INSERT INTO "_hashes_{layer}" VALUES (?,?,?)', (i, r["hash"], r["prev"]))
            con.commit()
        finally:
            con.close()
        return self.db

    def query(self, sql: str, params: tuple = ()) -> list[tuple]:
        """Structured query over the derived index (rebuilds it first if absent)."""
        if not self.db.exists():
            self.rebuild_index()
        con = sqlite3.connect(self.db)
        try:
            return con.execute(sql, params).fetchall()
        finally:
            con.close()

    # ------------------------------------------------------------------ convenience
    def layer_counts(self) -> dict:
        return {layer: len(self.load(layer)) for layer in list(LAYER_CONTRACTS) + list(AUX_CONTRACTS)}
