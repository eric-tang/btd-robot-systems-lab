"""Post-hoc torque split (protocol amendment A5): P + D must be exactly the logged torque."""
from pathlib import Path

import numpy as np
import pytest

from analysis import read_log
from experiment import Params
from posthoc.torque_terms import split, summary

LOGS = Path(__file__).resolve().parent.parent / "results" / "logs"
P = Params()


@pytest.mark.parametrize("name", ["B0-time", "B0-sample", "E1-sample", "E2-time"])
def test_p_plus_d_is_exactly_the_logged_torque_at_every_executed_update(name):
    run = read_log(LOGS / f"{name}.csv.gz")
    s = split(run, P)
    ex = run["executed"]
    assert np.array_equal(s["P"][ex] + s["D"][ex], run["tau"][ex])


def test_summary_reports_the_last_update_before_the_gap_and_the_resumption():
    out = summary(LOGS, P)
    assert out["ticks"] == {"last_before_gap": 5990, "resumption": 6040}
    e1 = out["runs"]["E1-sample"]
    assert e1["resumption"]["tau"] - e1["last_before_gap"]["tau"] == pytest.approx(e1["tau_change"])
    assert e1["resumption"]["lead"] < e1["last_before_gap"]["lead"]
