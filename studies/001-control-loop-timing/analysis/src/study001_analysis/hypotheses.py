"""Verdicts for the hypotheses and instrument checks (protocol.md §2, and §5 "Verdict rules").

    verdicts = evaluate(per_run_results)

Each entry: {"verdict", "values", "rule"}. Hypotheses are "supported", "not supported" or
"inconclusive"; instrument checks "pass" or "fail" ("flag" for the O1 overhead note). Only
usable runs count. An across-run value is the median over usable runs of a per-run statistic.
These rules were fixed before the formal session; changing one after it is an amendment
(RESULTS.md, "Amendments after the freeze"), never a silent edit.
"""
import numpy as np

US = 1_000.0
T = 1_000_000.0
DEFAULT_CASES = ("e00", "e01", "e02", "e04d500", "e04d900", "e04d1500", "o1")
V3_READ_AVG = "OneJoint.stats/read_cycle/execution_time/average"  # µs


def _get(r, dotted):
    v = r
    for k in dotted.split("."):
        if not isinstance(v, dict) or k not in v:
            return None
        v = v[k]
    return v


class _Cases:
    def __init__(self, runs):
        self.by = {}
        for r in runs:
            if r.get("usable"):
                self.by.setdefault(r["config"].get("case"), []).append(r)

    def runs(self, case):
        return self.by.get(case, [])

    def values(self, case, dotted):
        return [v for v in (_get(r, dotted) for r in self.runs(case)) if v is not None]

    def median(self, case, dotted):
        v = [x for x in self.values(case, dotted) if not np.isnan(x)]
        return float(np.median(v)) if v else None


def _entry(verdict, values, rule):
    return {"verdict": verdict, "values": values, "rule": rule}


def _all_but_one(flags):
    return len(flags) > 0 and sum(not f for f in flags) <= 1


def _h1a(c):
    runs = [r for case in DEFAULT_CASES for r in c.runs(case)]
    policies = {r["run_id"]: r.get("loop_policy") for r in runs}
    warned = {r["run_id"]: r.get("fifo_warning_logged") for r in runs}
    if not runs:
        return _entry("inconclusive", {}, "no usable default-policy runs")
    ok = all(p == "SCHED_OTHER" for p in policies.values())
    return _entry("supported" if ok else "not supported",
                  {"other_policies": {k: v for k, v in policies.items() if v != "SCHED_OTHER"},
                   "runs_without_fifo_warning": [k for k, w in warned.items() if not w]},
                  "SCHED_OTHER in every default-policy run")


def _h1b(c):
    a, b = c.median("e01", "v2.wakeup_latency.p50"), c.median("e03a", "v2.wakeup_latency.p50")
    if a is None or b is None:
        return _entry("inconclusive", {}, "E01 or E03a missing")
    diff = (a - b) / US
    return _entry("supported" if 20 <= diff <= 60 else "not supported",
                  {"e01_median_us": a / US, "e03a_median_us": b / US, "difference_us": diff},
                  "median(E01) - median(E03a) wakeup latency in [20, 60] µs")


def _h1c(c):
    vals, diffs, shares = {}, [], []
    for case in ("e01", "e03a"):
        deep, shallow = c.median(case, "idle_split.deep.p50"), c.median(case, "idle_split.shallow.p50")
        ds, ss = c.median(case, "idle_split.deep_share"), c.median(case, "idle_split.shallow_share")
        if None in (deep, shallow, ds, ss):
            return _entry("inconclusive", vals, f"{case}: idle split missing")
        vals[case] = {"deep_us": deep / US, "shallow_us": shallow / US,
                      "difference_us": (deep - shallow) / US, "deep_share": ds, "shallow_share": ss}
        diffs.append((deep - shallow) / US)
        shares += [ds, ss]
    rule = ">= 50 µs in both: supported; < 20 µs in either: not supported; share < 1% or 20-50 µs: inconclusive"
    if min(shares) < 0.01:
        return _entry("inconclusive", vals, rule)
    if min(diffs) < 20:
        return _entry("not supported", vals, rule)
    return _entry("supported" if min(diffs) >= 50 else "inconclusive", vals, rule)


def _flagged(r):
    level = _get(r, "v3.diagnostics.cm_max_level")
    return level is not None and level >= 1


def _h2(c):
    e01, e02 = c.runs("e01"), c.runs("e02")
    if not e01 or not e02:
        return _entry("inconclusive", {}, "E01 or E02 missing")
    wl01, wl02 = c.median("e01", "v2.wakeup_latency.p50"), c.median("e02", "v2.wakeup_latency.p50")
    sd01, sd02 = c.median("e01", "v2.scheduling_delay.p99_9"), c.median("e02", "v2.scheduling_delay.p99_9")
    if None in (wl01, wl02, sd01, sd02):
        return _entry("inconclusive", {}, "V2 statistics missing")
    with_misses = [r for r in e02 if (_get(r, "counts.misses") or 0) >= 1]
    err = [_get(r, "v3.diagnostics.max_mean_error_hz") for r in e02]
    interval = [_get(r, "v1.start_interval.mean") for r in e02]
    values = {"wakeup_p50_us": {"e01": wl01 / US, "e02": wl02 / US},
              "sched_p99_9_us": {"e01": sd01 / US, "e02": sd02 / US}, "tail_ratio": sd02 / sd01 if sd01 else None,
              "runs_with_misses": len(with_misses), "runs": len(e02),
              "flagged_runs_with_misses": sum(_flagged(r) for r in with_misses),
              "max_mean_error_hz": err, "mean_start_interval_ns": interval}
    falsified = (wl02 >= wl01 or sd02 < 10 * sd01
                 or (with_misses and all(_flagged(r) for r in with_misses)))
    predicted = (wl02 < wl01 and sd02 >= 10 * sd01
                 and all(i is not None and abs(i - T) <= 0.01 * T for i in interval)
                 and _all_but_one([e is not None and e < 5 for e in err])
                 and len(with_misses) == len(e02))
    rule = ("not supported if E02 median not lower, tail < 10x, or every E02 run with misses flagged; "
            "supported if also mean start interval within 1% of T in every run, mean error < 5 Hz in all "
            "but at most one run, and a miss in every run")
    return _entry("not supported" if falsified else "supported" if predicted else "inconclusive", values, rule)


def _h3(c):
    a, b = c.median("e03a", "v2.release_lag.p99_9"), c.median("e03b", "v2.release_lag.p99_9")
    if a is None or b is None:
        return _entry("inconclusive", {}, "E03a or E03b missing")
    return _entry("supported" if b <= 2 * a else "not supported",
                  {"e03a_p99_9_us": a / US, "e03b_p99_9_us": b / US, "ratio": b / a},
                  "E03b p99.9 release lag <= 2x E03a's")


def _h4(c):
    r500, r900, r1500, e01 = c.runs("e04d500"), c.runs("e04d900"), c.runs("e04d1500"), c.runs("e01")
    if not (r500 and r900 and r1500 and e01):
        return _entry("inconclusive", {}, "an E04 case or E01 missing")

    def misses(r):
        return _get(r, "counts.misses") or 0

    def cycles(r):
        return _get(r, "counts.v2_sleeps") or 0

    def settles(r):
        i = _get(r, "v1.start_interval.mean")
        return i is not None and abs(i - 2 * T) <= 0.02 * T

    p900 = all(misses(r) >= 1 and (_get(r, "counts.dropped_releases") or 0) >= 1
               and misses(r) < 0.01 * cycles(r)
               and (_get(r, "v3.diagnostics.max_mean_error_hz") or float("inf")) < 5 for r in r900)
    p1500 = all(misses(r) == cycles(r) - (_get(r, "counts.miss_unknown") or 0)
                and abs((_get(r, "counts.dropped_releases") or 0) - cycles(r)) <= 0.01 * cycles(r)
                and settles(r) and _get(r, "v3.diagnostics.cm_max_level") == 2 for r in r1500)
    baseline = max(misses(r) for r in e01)
    p500 = all(misses(r) <= baseline for r in r500)
    flagged900 = [r["run_id"] for r in r900 if misses(r) >= 1 and _flagged(r)]
    unsettled = [r["run_id"] for r in r1500 if not settles(r)]
    values = {"900_predicted": p900, "1500_predicted": p1500, "500_predicted": p500,
              "e01_max_misses": baseline, "900_flagged_runs": flagged900, "1500_not_at_500hz": unsettled}
    rule = ("not supported if any 900 µs run with misses is flagged or any 1500 µs run is not at 500 Hz; "
            "supported if the 900, 1500 and 500 µs predictions all hold")
    if flagged900 or unsettled:
        return _entry("not supported", values, rule)
    return _entry("supported" if p900 and p1500 and p500 else "inconclusive", values, rule)


def _checks(c, runs):
    out = {}
    e00 = c.runs("e00")
    reads = {r["run_id"]: (_get(r, "v1.read.p50") or float("nan")) / US for r in e00}
    out["E00_read_v1"] = _entry("pass" if e00 and all(abs(v - 300) <= 10 for v in reads.values()) else "fail",
                                {"read_p50_us": reads}, "V1 read p50 within 10 µs of 300 µs in every E00 run")
    v3 = {r["run_id"]: (_get(r, "v3.snapshot") or {}).get(V3_READ_AVG) for r in e00}  # name has dots
    out["E00_read_v3"] = _entry(
        "pass" if e00 and all(v is not None and abs(v - 300) <= 10 for v in v3.values()) else "fail",
        {"v3_read_average_us": v3}, "V3 read execution-time average within 10 µs of 300 µs")
    agree = {r["run_id"]: _get(r, "agreement.cpu_agreement") for r in runs
             if r.get("usable") and _get(r, "agreement.cpu_agreement") is not None}
    out["cpu_agreement"] = _entry("pass" if agree and min(agree.values()) >= 0.999 else "fail",
                                  {"lowest": min(agree.values()) if agree else None},
                                  "V1/V2 CPU agreement >= 99.9% in every traced run")
    rel = {}
    for key in ("v1.interval_deviation.p99", "v1.execution.p99",
                "v1.interval_deviation.p99_9", "v1.execution.p99_9"):
        a, b = c.median("e01", key), c.median("o1", key)
        rel[key] = abs(a - b) / b if a is not None and b else None
    p99 = [v for k, v in rel.items() if k.endswith(".p99")]
    if None in p99:
        out["O1_overhead"] = _entry("fail", rel, "E01 or O1 missing")
    else:
        out["O1_overhead"] = _entry("flag" if max(p99) > 0.10 else "pass", rel,
                                    "|E01 - O1| / O1 of across-run p99 <= 10%, else flag every V2 result")
    return out


def evaluate(runs):
    c = _Cases(runs)
    out = {"H1a": _h1a(c), "H1b": _h1b(c), "H1c": _h1c(c), "H2": _h2(c), "H3": _h3(c), "H4": _h4(c)}
    out.update(_checks(c, runs))
    return out
