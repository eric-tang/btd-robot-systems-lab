"""Timestamped observations on one virtual clock.

Time base. Integer units of 1/3 microsecond: 1 ms = 3000 units, so the 1 kHz tick, the 30 Hz
frame period (100000), the 20 ms camera latency and the 10 Hz consumer period are all exact.
Frame k is exposed at exactly k * FRAME (+ phase); nothing accumulates.

Four times per observation:
  capture      when the sample or exposure was taken;
  represented  the moment of the robot's motion the value describes (= capture here: samples
               are instantaneous, exposure is instantaneous at its capture time);
  arrival      capture + delivery delay (joint age, camera latency);
  consumption  the tick at which a consumer reads it.
Delivery: an observation is delivered at the first tick t with arrival <= t, so one arriving
exactly at a tick is usable by consumers at that tick.

Same-time order at tick t: (1) the physics state at t is sampled; (2) every observation with
arrival <= t is delivered; (3) the controller consumes; (4) the visual consumer consumes, if
t is one of its releases; (5) the command is applied over [t, t + 1 ms).

Selection never reads an observation whose arrival is later than the consumption time;
deliveries are in capture order (refused otherwise).
"""
from fractions import Fraction

import numpy as np

U_PER_MS = 3000
TICK = U_PER_MS                    # 1 kHz sampling, control and physics step
FRAME = 100_000                    # 30 Hz camera
CAM_LATENCY = 20 * U_PER_MS        # 20 ms camera delivery
VIS_PERIOD = 100 * U_PER_MS        # 10 Hz visual consumer


def ms(x):
    """Milliseconds -> integer units; refuses values that are not on the unit grid."""
    u = Fraction(x).limit_denominator(10**9) * U_PER_MS
    if u.denominator != 1 or abs(float(u) - x * U_PER_MS) > 1e-6:
        raise ValueError(f"{x} ms is not a whole number of 1/3 us units")
    return int(u)


def to_ms(u):
    return np.asarray(u) / U_PER_MS


def tick_at_or_after(u):
    return -(-np.asarray(u) // TICK) * TICK


class JointHistory:
    """Samples of one joint: capture times, position, velocity, arrival times."""

    def __init__(self, capture, q, qd, arrival):
        self.capture = np.asarray(capture, np.int64)
        self.q = np.asarray(q, float)
        self.qd = np.asarray(qd, float)
        self.arrival = np.asarray(arrival, np.int64)
        if np.any(np.diff(self.capture) <= 0):
            raise ValueError("captures must increase")
        if np.any(np.diff(self.arrival) < 0):
            raise ValueError("out-of-order delivery is not modelled")
        if np.any(self.arrival < self.capture):
            raise ValueError("arrival before capture")

    def delivered(self, t):
        """Number of samples delivered by consumption time t (a prefix, deliveries are in order)."""
        return int(np.searchsorted(self.arrival, t, side="right"))

    def latest(self, t):
        n = self.delivered(t)
        if n == 0:
            return None
        return self.capture[n - 1], self.q[n - 1], self.qd[n - 1]

    def at(self, tau, t):
        """Value at represented time tau from samples delivered by t: exact sample or linear
        interpolation between delivered brackets. None if a bracket is missing."""
        n = self.delivered(t)
        cap = self.capture[:n]
        i = int(np.searchsorted(cap, tau, side="left"))
        if i < n and cap[i] == tau:
            return self.q[i], self.qd[i]
        if i == 0 or i >= n:
            return None
        c0, c1 = cap[i - 1], cap[i]
        w = (tau - c0) / (c1 - c0)
        return (self.q[i - 1] + w * (self.q[i] - self.q[i - 1]),
                self.qd[i - 1] + w * (self.qd[i] - self.qd[i - 1]))


def select_latest(hists, t):
    """Latest delivered sample of each joint: values and each one's capture time."""
    out = [h.latest(t) for h in hists]
    if any(o is None for o in out):
        raise LookupError("a joint has no delivered sample")
    cap = np.array([o[0] for o in out], np.int64)
    return np.array([o[1] for o in out]), np.array([o[2] for o in out]), cap


def common_time(hists, t):
    """Latest represented time supported by every joint's delivered history."""
    return min(h.latest(t)[0] for h in hists)


def select_at(hists, tau, t):
    """Each joint at represented time tau, from delivered brackets only. Missing -> NaN, ok False."""
    q = np.full(len(hists), np.nan)
    qd = np.full(len(hists), np.nan)
    ok = np.zeros(len(hists), bool)
    for j, h in enumerate(hists):
        v = h.at(tau, t)
        if v is not None:
            q[j], qd[j] = v
            ok[j] = True
    return q, qd, ok


def frame_schedule(n, phase=0, period=FRAME, latency=CAM_LATENCY):
    """Exposure, arrival and delivery tick of frames 0..n-1."""
    exp = phase + np.arange(n, dtype=np.int64) * period
    arr = exp + latency
    return exp, arr, tick_at_or_after(arr)


def latest_frame(arrival, t):
    """Index of the latest frame delivered by t, or -1."""
    return int(np.searchsorted(arrival, t, side="right")) - 1


def releases(start, end, period=VIS_PERIOD, phase=0):
    """Consumer releases in [start, end): phase + k * period."""
    k0 = -(-(start - phase) // period)
    return phase + np.arange(k0, (end - phase - 1) // period + 1, dtype=np.int64) * period
