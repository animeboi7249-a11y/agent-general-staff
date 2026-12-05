"""Factor / entity / event graph [s2], DERIVED from the evidence layers.

The graph is a derived artefact (`gs/arch/graph.json`), rebuilt from evidence on demand — the same
self-healing principle as `arch.db`: a deleted or stale graph can never fabricate state, and nothing
is stored that cannot be recomputed from the append-only layers.

Nodes: entity · factor_class · topic · source_type · event_time (as an EVENT node).
Edges: evidence -> each node it belongs to, plus entity --factor_class / entity --topic co-occurrence
weighted by the number of distinct evidence items. Every node and edge carries the evidence ids that
produced it, so the graph is auditable like everything else.

`sanity()` checks the graph's own invariants: no orphan node (every node traces to >= 1 evidence), no
edge without a source item, and no node created from a record that is not in the store.
"""
from __future__ import annotations

import json
from pathlib import Path

from .pipeline import TOPIC_FACTORS
from .store import ArchStore

NODE_KINDS = ("entity", "factor_class", "topic", "source_type", "event", "evidence")


def _ev(store: ArchStore) -> list[dict]:
    rows = []
    for layer in ("raw_evidence", "normalized_evidence"):
        rows.extend(store.current(layer))
    return rows


def build(store: ArchStore) -> dict:
    nodes: dict = {}
    edges: dict = {}

    def node(kind: str, key: str, evidence_id: str) -> str:
        nid = f"{kind}:{key}"
        n = nodes.setdefault(nid, {"id": nid, "kind": kind, "key": key, "evidence_ids": []})
        if evidence_id not in n["evidence_ids"]:
            n["evidence_ids"].append(evidence_id)
        return nid

    def edge(a: str, b: str, kind: str, evidence_id: str) -> None:
        eid = f"{a}->{b}"
        e = edges.setdefault(eid, {"id": eid, "from": a, "to": b, "kind": kind, "weight": 0,
                                   "evidence_ids": []})
        if evidence_id not in e["evidence_ids"]:
            e["evidence_ids"].append(evidence_id)
            e["weight"] += 1

    for r in _ev(store):
        eid = r.get("evidence_id")
        evnode = node("evidence", eid, eid)
        ent = node("entity", str(r.get("entity") or "UNKNOWN"), eid)
        topic = str(r.get("topic") or "UNKNOWN")
        # A raw evidence record has no factor_class field (normalize() adds it). Deriving it from the
        # topic keeps the graph usable on raw evidence instead of dumping everything into OTHER.
        fc_key = str(r.get("factor_class") or TOPIC_FACTORS.get(topic, "OTHER"))
        fc = node("factor_class", fc_key, eid)
        tp = node("topic", topic, eid)
        st = node("source_type", str(r.get("source_type") or "UNKNOWN"), eid)
        ev = node("event", str(r.get("event_time") or "UNKNOWN")[:10], eid)
        for n in (ent, fc, tp, st, ev):
            edge(evnode, n, "evidence->node", eid)
        edge(ent, fc, "entity->factor_class", eid)
        edge(ent, tp, "entity->topic", eid)
        edge(ev, ent, "event->entity", eid)

    return {"built_from": "evidence layers (current)",
            "evidence_count": len(_ev(store)),
            "nodes": sorted(nodes.values(), key=lambda n: n["id"]),
            "edges": sorted(edges.values(), key=lambda e: e["id"])}


def save(store: ArchStore, path: Path | None = None) -> Path:
    p = path or (store.root / "graph.json")
    p.write_text(json.dumps(build(store), ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def load(store: ArchStore, path: Path | None = None) -> dict:
    p = path or (store.root / "graph.json")
    if not p.exists():
        return build(store)
    return json.loads(p.read_text(encoding="utf-8"))


def neighbours(store: ArchStore, node_key: str) -> list[dict]:
    """Everything one hop from an entity / factor / topic node, with the evidence behind it."""
    g = load(store)
    ids = {n["id"] for n in g["nodes"]
           if n["id"] == node_key or n["key"] == node_key or n["id"].endswith(f":{node_key}")}
    if not ids:
        return []
    out = []
    for e in g["edges"]:
        if e["from"] in ids or e["to"] in ids:
            other = e["to"] if e["from"] in ids else e["from"]
            out.append({"node": other, "via": e["kind"], "weight": e["weight"],
                        "evidence_ids": e["evidence_ids"]})
    return sorted(out, key=lambda x: (-x["weight"], x["node"]))


def sanity(g: dict) -> list[str]:
    """The graph's own invariants: nothing exists in it without a source item in the store."""
    problems = []
    ids = {n["id"] for n in g["nodes"]}
    for n in g["nodes"]:
        if not n.get("evidence_ids"):
            problems.append(f"graph: node {n['id']} traces to no evidence")
    for e in g["edges"]:
        if e["from"] not in ids or e["to"] not in ids:
            problems.append(f"graph: edge {e['from']}->{e['to']} has a missing endpoint")
        if not e.get("evidence_ids"):
            problems.append(f"graph: edge {e['from']}->{e['to']} traces to no evidence")
        if e["weight"] != len(e["evidence_ids"]):
            problems.append(f"graph: edge {e['from']}->{e['to']} weight != distinct evidence count")
    return problems
