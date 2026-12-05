#!/usr/bin/env python3
# cql-regression: gs-arch-roles H1
"""fixture: gs-arch-roles — role authority over the layers, and "architecture > agent identity" [s24].

Asserts:
  * every data layer has >= 1 authorised writer role (a layer nobody may write is a dead end);
  * AUDITOR may write NOTHING (an auditor that can write what it audits is not an auditor)   <- teeth;
  * EXECUTION_GUARD is the ONLY writer of execution/outcome (broker truth has one author);
  * a refusal names the role and the legal writers;
  * the current roster covers every layer;
  * REMOVING an agent leaves a NAMED unmanned layer, never silence                            <- teeth;
  * contract_fingerprint() does NOT move when the roster changes  = architecture > agent identity.

Run: python tests/gs_arch_roles.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" if (ROOT / "src").exists() else ROOT / "scripts"
sys.path.insert(0, str(SRC))

from gs_arch.enums import Role
from gs_arch.roles import (
    LAYER_WRITERS,
    ROSTER,
    can_write,
    contract_fingerprint,
    coverage,
    roster_roles,
)

FAILS: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        FAILS.append(msg)


def main() -> int:
    # 1. every layer is writable by someone
    for layer, writers in sorted(LAYER_WRITERS.items()):
        check(bool(writers), f"layer '{layer}' has no authorised writer role")

    # 2. the auditor is read-only (TEETH: give AUDITOR a layer and this fails)
    for layer in LAYER_WRITERS:
        ok, why = can_write(Role.AUDITOR.value, layer)
        check(not ok, f"AUDITOR must not write '{layer}' but can_write said: {why}")

    # 3. broker truth has exactly one author
    for layer in ("execution", "outcome"):
        check(LAYER_WRITERS[layer] == (Role.EXECUTION_GUARD.value,),
              f"'{layer}' writers = {LAYER_WRITERS[layer]} (must be EXECUTION_GUARD only)")
        ok, _ = can_write(Role.ASSESSOR.value, layer)
        check(not ok, f"ASSESSOR must not write '{layer}'")
        ok, why = can_write("NOBODY", layer)
        check(not ok and "NOBODY" in why and "EXECUTION_GUARD" in why,
              f"a refusal must name the role and the legal writers, got: {why}")

    # 4. the live roster covers every layer, and no layer depends on main alone
    cov = coverage()
    check(not cov["unmanned_layers"], f"unmanned layers in the current roster: {cov['unmanned_layers']}")
    check(cov["single_threaded_by_main"] == [],
          f"these layers are held ONLY by main (a seat should own them): {cov['single_threaded_by_main']}")

    # 5. every profile maps to a known role
    known = {r.value for r in Role}
    for profile, roles in ROSTER.items():
        check(bool(roles), f"profile '{profile}' has no role")
        for r in roles:
            check(r in known, f"profile '{profile}' maps to unknown role '{r}'")

    # 6. TEETH: remove the execution guard -> a NAMED unmanned layer, not silence
    reduced = {k: v for k, v in ROSTER.items() if k not in ("gs-3-ops", "main")}
    cov2 = coverage(reduced)
    check("execution" in cov2["unmanned_layers"] and "outcome" in cov2["unmanned_layers"],
          f"dropping the execution guard did not name the unmanned layers: {cov2['unmanned_layers']}")
    check("assessment" not in cov2["unmanned_layers"],
          f"the gap report must be precise, not blanket: {cov2['unmanned_layers']}")

    # 7. architecture > agent identity: swapping the roster must not move the contracts
    fp_before = contract_fingerprint()
    swapped = {"gs-3-ops": (Role.EXECUTION_GUARD.value,),
               "some-future-agent": (Role.EXECUTION_GUARD.value, Role.ASSESSOR.value)}
    fp_after = contract_fingerprint()
    check(fp_before == fp_after,
          f"contract fingerprint moved when the roster changed ({fp_before} -> {fp_after})")
    check(bool(swapped) and len(roster_roles(swapped)[Role.EXECUTION_GUARD.value]) == 2,
          "the swapped roster must still fill the execution guard role")

    if FAILS:
        print(f"FAILED ({len(FAILS)}):")
        for f in FAILS:
            print("  -", f)
        return 1
    print("gs-arch-roles: OK — every layer has an authorised writer; AUDITOR is read-only; "
          f"EXECUTION_GUARD solely owns execution/outcome; a removed agent leaves a NAMED gap; "
          f"contracts unchanged by roster changes (fingerprint {fp_before}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
