"""The timestamped observation buffer: time base, delivery order, selection rules."""
import numpy as np
import pytest

import obsbuf as ob


def history(ages_ms, n=200, signal=lambda t_ms: 0.01 * t_ms):
    """One joint sampled every tick from t = 0, arriving ages_ms later."""
    cap = np.arange(n) * ob.TICK
    q = signal(cap / ob.U_PER_MS)
    qd = np.full(n, 0.01e3)
    return ob.JointHistory(cap, q, qd, cap + ob.ms(ages_ms))


def test_time_base_is_exact_and_does_not_drift():
    assert ob.TICK == ob.ms(1) and ob.FRAME * 3 == ob.ms(100) and ob.VIS_PERIOD == ob.ms(100)
    assert ob.CAM_LATENCY == ob.ms(20)
    exp, _, _ = ob.frame_schedule(301)
    assert exp[300] == ob.ms(10_000)            # 300 frames are exactly 10 s, no accumulated error
    assert exp[1] * 30 == ob.ms(1000)


def test_ms_refuses_times_off_the_unit_grid():
    with pytest.raises(ValueError):
        ob.ms(0.1234567)


def test_arrival_at_the_tick_is_delivered_before_consumers_at_that_tick():
    h = history(5)
    cap, q, _ = h.latest(ob.ms(50))
    assert cap == ob.ms(45)                       # arrived exactly at 50 ms: delivered
    assert h.latest(ob.ms(4)) is None             # nothing has arrived yet


def test_no_future_arrival_is_used():
    h = history(5)
    t = ob.ms(50) - 1                             # one unit before the 45 ms sample arrives
    cap, _, _ = h.latest(t)
    assert cap == ob.ms(44)


def test_out_of_order_delivery_is_refused():
    cap = np.arange(3) * ob.TICK
    with pytest.raises(ValueError):
        ob.JointHistory(cap, np.zeros(3), np.zeros(3), np.array([5, 4, 6]) * ob.TICK)


def test_interpolation_uses_only_delivered_brackets():
    h = history(10)
    t = ob.ms(100)                                # delivered captures: 0 .. 90 ms
    tau = ob.ms(80) + ob.FRAME % ob.TICK          # 80.333 ms, between delivered samples
    q, qd = h.at(tau, t)
    assert q == pytest.approx(0.01 * 80 + 0.01 / 3, abs=1e-15)
    assert h.at(ob.ms(90) + 1, t) is None         # upper bracket (91 ms) not yet delivered
    q, _ = h.at(ob.ms(90), t)                     # an exact delivered sample needs no bracket
    assert q == 0.01 * 90


def test_latest_common_time_with_skewed_ages():
    hs = [history(0), history(5), history(10)]
    t = ob.ms(100)
    tc = ob.common_time(hs, t)
    assert tc == ob.ms(90)
    q, qd, ok = ob.select_at(hs, tc, t)
    assert ok.all() and np.allclose(q, 0.9)


def test_latest_selection_reports_each_capture_time():
    hs = [history(0), history(5), history(10)]
    q, qd, cap = ob.select_latest(hs, ob.ms(100))
    assert list(cap) == [ob.ms(100), ob.ms(95), ob.ms(90)]
    assert np.allclose(q, [1.0, 0.95, 0.9])


def test_missing_brackets_are_counted_not_filled():
    hs = [history(0), history(5), history(30)]
    q, _, ok = ob.select_at(hs, ob.ms(75) + 1, ob.ms(100))
    assert list(ok) == [True, True, False] and np.isnan(q[2])


def test_frame_delivery_and_latest_frame_at_a_release():
    exp, arr, tick = ob.frame_schedule(40)
    assert arr[1] == exp[1] + ob.ms(20)
    assert tick[1] == ob.ms(54)                   # 53.333 ms arrival, first tick at or after it
    assert ob.latest_frame(arr, ob.ms(1000)) == 29          # exposed at 966.667 ms
    assert ob.latest_frame(arr, ob.ms(20) - 1) == -1
    rel = ob.releases(ob.ms(1000), ob.ms(1300), phase=ob.ms(50))
    assert list(rel) == [ob.ms(1050), ob.ms(1150), ob.ms(1250)]
