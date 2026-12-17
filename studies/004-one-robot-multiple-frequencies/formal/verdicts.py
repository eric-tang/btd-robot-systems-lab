"""Frozen verdict rules (PROTOCOL.md v1.0 section 9).

Rankings: a pair of conditions is a prediction only if the plan model separates them by at
least NEAR_TIE (relative to the smaller value); near ties are reported, never tested.
Magnitudes: the plan model is an approximation; a relative deviation above FLAG is flagged,
never a pass/fail criterion. Values below an absolute floor are not compared relatively.
"""
from itertools import combinations

NEAR_TIE = 0.02
FLAG = 0.10


def decided_pairs(plan, near_tie=NEAR_TIE):
    """Ordered pairs (smaller, larger) that the plan separates by >= near_tie."""
    out = []
    for a, b in combinations(plan, 2):
        lo, hi = (a, b) if plan[a] <= plan[b] else (b, a)
        if plan[hi] - plan[lo] >= near_tie * plan[lo] and plan[hi] > plan[lo]:
            out.append((lo, hi))
    return sorted(out)


def ranking_verdict(plan, result, near_tie=NEAR_TIE):
    pairs = decided_pairs(plan, near_tie)
    failed = [(lo, hi) for lo, hi in pairs if not result[lo] < result[hi]]
    near = [tuple(sorted(p)) for p in combinations(plan, 2) if tuple(sorted(p, key=plan.get)) not in pairs]
    return {"plan": plan, "result": result, "tested_pairs": pairs, "near_ties_untested": sorted(near),
            "failed": failed, "holds": not failed}


def deviation(plan, result, floor=0.0, flag=FLAG):
    if plan is None or result is None or max(abs(plan), abs(result)) < floor or plan == 0:
        return {"plan": plan, "result": result, "relative": None, "flag": False}
    rel = (result - plan) / plan
    return {"plan": plan, "result": result, "relative": rel, "flag": abs(rel) > flag}
