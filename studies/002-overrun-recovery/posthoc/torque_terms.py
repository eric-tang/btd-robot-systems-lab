"""POST-HOC (protocol amendment A5, added after the formal run). Not a frozen metric.

Splits the commanded torque into the PD's two terms, read from the formal per-tick logs:
    tau = P + D,   P = Kp * (q_ref - q)   (the "lead" of the reference over the arm),   D = -Kd * qdot
at the last update before the gap (k = a-1) and at resumption (k = a+N). It explains question B's mechanism:
the torque is a small difference of two large terms, so a small change in the lead moves it a lot.

Usage: python posthoc/torque_terms.py   (from the study directory; writes posthoc/torque_terms.json)
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from analysis import read_log  # noqa: E402
from experiment import Gap, Params  # noqa: E402

RUNS = ("B0-time", "E1-sample", "E2-time")


def split(run, p):
    lead = run["qref"] - run["q"]
    return {"lead": lead, "P": p.kp * lead, "D": -p.kd * run["qd"]}


def summary(logs, p=Params(), gap=Gap(600, 4)):
    spp = p.steps_per_period
    ticks = {"last_before_gap": (gap.first - 1) * spp, "resumption": (gap.first + gap.count) * spp}
    out = {"label": "POST-HOC (amendment A5): derived from results/logs after the formal run; not a frozen metric",
           "units": {"lead": "rad", "P": "N*m", "D": "N*m", "tau": "N*m"}, "ticks": ticks, "runs": {}}
    for name in RUNS:
        run = read_log(Path(logs) / f"{name}.csv.gz")
        s = split(run, p)
        rows = {k: {"t_s": i * p.physics_dt, "lead": float(s["lead"][i]), "P": float(s["P"][i]),
                    "D": float(s["D"][i]), "tau": float(run["tau"][i])} for k, i in ticks.items()}
        a, b = rows["last_before_gap"], rows["resumption"]
        out["runs"][name] = {**rows, "lead_change": b["lead"] - a["lead"], "P_change": b["P"] - a["P"],
                             "D_change": b["D"] - a["D"], "tau_change": b["tau"] - a["tau"]}
    return out


def main():
    out = summary(HERE.parent / "results" / "logs")
    (HERE / "torque_terms.json").write_text(json.dumps(out, indent=1) + "\n")
    for name, r in out["runs"].items():
        print(f"{name:10s} lead {r['last_before_gap']['lead'] * 1e3:6.2f} -> {r['resumption']['lead'] * 1e3:6.2f} mrad"
              f"  P {r['P_change'] * 1e3:+6.1f}  D {r['D_change'] * 1e3:+5.1f}  tau {r['tau_change'] * 1e3:+6.1f} mN*m")


if __name__ == "__main__":
    main()
