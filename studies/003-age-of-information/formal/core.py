"""Study 003 formal core: frozen inputs, reference, delivery pipelines, receiver, estimators.

Implements PROTOCOL.md v1.0 sections 2, 3 and 5. Integer ticks of 100 us; receiver every 10 ticks.
Independent of the pilot's implementation, which is not published.

Public version: the frozen inputs are read from the files in this repository (Study 002's published
results) instead of with `git show` at REVISION in the development repository, which is not public. The
same blob ids and SHA-256 digests are checked, so the bytes are those the formal run used. This is the
only code difference from the frozen core.
"""
import gzip
import hashlib
import io
import json
import subprocess
from dataclasses import dataclass

import numpy as np

TICK = 1e-4
RX = 10
W = (1000, 11000)
NOMINAL = 80
METHODS = ("raw", "nominal", "timestamp")
ORDERS = ("spec", "rx_first", "start_first")

REVISION = "9d167e9439f137a10fa7a4b425e1123ce0ace9d0"
RECORDING = "studies/002-overrun-recovery/results/logs/B0-time.csv.gz"
RECORDING_BLOB = "3750240570640add055b462922881082074f1c8e"
RECORDING_SHA256 = "d3006e37856cd12ff2c24190077c0de9c5b4d7d751a10c1e81d3c59abb49363c"
CONFIG = "studies/002-overrun-recovery/results/config.json"
CONFIG_BLOB = "44d733e6611150cdfbf4b2f3eb5ca9fb6df3a1b2"
CONFIG_SHA256 = "f39b25916d7681464ea70a66c136dc32f879f203ea505f8d50b9205f3eae2286"


# ------------------------------------------------------------------ frozen inputs

def _verified_bytes(repo, path, blob, sha256):
    # The file as published, checked against its blob id and SHA-256 at REVISION.
    with open(f"{repo}/{path}", "rb") as f:
        raw = f.read()
    got_blob = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
    got_sha = hashlib.sha256(raw).hexdigest()
    if got_blob != blob or got_sha != sha256:
        raise ValueError(f"{path}@{REVISION}: blob {got_blob} sha256 {got_sha}; expected {blob} {sha256}")
    return raw


def load_recording(repo, blob=RECORDING_BLOB, sha256=RECORDING_SHA256):
    text = gzip.decompress(_verified_bytes(repo, RECORDING, blob, sha256)).decode()
    head = text.split("\n", 1)[0].split(",")
    data = np.loadtxt(io.StringIO(text), delimiter=",", skiprows=1)
    rec = {k: data[:, j] for j, k in enumerate(head)}
    if not np.array_equal(rec["tick"], np.arange(len(data))):
        raise ValueError("recording ticks are not 0..n-1")
    rec["n"] = len(data)
    return rec


def load_config(repo, blob=CONFIG_BLOB, sha256=CONFIG_SHA256):
    return json.loads(_verified_bytes(repo, CONFIG, blob, sha256))["params"]


def reference(k, cfg):
    """q_ref at release k: quintic plan at k*T, T = physics_dt * steps_per_period."""
    T = cfg["physics_dt"] * cfg["steps_per_period"]
    q0, q1, t0, tm = cfg["q0"], cfg["q1"], cfg["t_start"], cfg["t_move"]
    out = np.empty(len(k))
    for j, kk in enumerate(k):
        s = (kk * T - t0) / tm
        out[j] = q0 if s <= 0 else q1 if s >= 1 else q0 + (q1 - q0) * s**3 * (10 - 15 * s + 6 * s**2)
    return out


def shadow_terms(qref, qh, qdh, q, qd, kp, kd):
    tau_fresh = kp * (qref - q) - kd * qd
    tau = kp * (qref - qh) - kd * qdh
    return {"tau_fresh": tau_fresh, "tau": tau, "err": tau - tau_fresh,
            "eP": -kp * (qh - q), "eD": -kd * (qdh - qd)}


def fresh_replay(rec, cfg):
    tick = np.arange(rec["n"] // RX) * RX
    qref = reference(tick // RX, cfg)
    tau = cfg["kp"] * (qref - rec["q"][tick]) - cfg["kd"] * rec["qd"][tick]
    return {"tick": tick, "qref": qref, "tau": tau}


# ------------------------------------------------------------------ sources and conditions

@dataclass(frozen=True)
class Transport:
    period: int
    delays: tuple


@dataclass(frozen=True)
class Stage:
    period: int
    service: int
    policy: str


@dataclass(frozen=True)
class Condition:
    act: str
    source: object
    methods: tuple


CONFIGS = {
    "I-1k-d0":           Condition("I", Transport(10, (0,)), ("raw",)),
    "I-1k-d4":           Condition("I", Transport(10, (40,)), ("raw",)),
    "II-100-fifo-s80":   Condition("II", Stage(100, 80, "fifo"), ("raw",)),
    "II-200-fifo-s80":   Condition("II", Stage(50, 80, "fifo"), ("raw",)),
    "II-200-latest-s80": Condition("II", Stage(50, 80, "latest"), ("raw",)),
    "II-100-fifo-s79":   Condition("II", Stage(100, 79, "fifo"), ("raw",)),
    "II-200-latest-s79": Condition("II", Stage(50, 79, "latest"), ("raw",)),
    "III-100-d8":        Condition("III", Transport(100, (80,)), METHODS),
    "III-100-alt5-11":   Condition("III", Transport(100, (50, 110)), METHODS),
    "III-100-d11":       Condition("III", Transport(100, (110,)), METHODS),
}
ALT_REVERSED = Condition("III", Transport(100, (110, 50)), METHODS)   # sensitivity only
OFFSETS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 20, 25)                       # ticks (0.1 ms)


# ------------------------------------------------------------------ simulation

class Run:
    def __init__(self, source, offset, horizon, order, obs, rx):
        self.source, self.offset, self.horizon, self.order = source, offset, horizon, order
        self.obs, self.rx = obs, rx

    def rx_age(self):
        h = self.rx["held"]
        return np.where(h >= 0, self.rx["tick"] - self.obs["capture"][np.maximum(h, 0)], -1)


def simulate(source, offset, horizon, order="spec"):
    """Event loop on integer ticks. Same-instant order per PROTOCOL.md section 3."""
    if order not in ORDERS:
        raise ValueError(order)
    stage = isinstance(source, Stage)
    if stage and source.policy not in ("fifo", "latest"):
        raise ValueError(source.policy)
    caps = np.arange(offset % source.period, horizon, source.period, dtype=np.int64)
    m = len(caps)
    obs = {"capture": caps, "start": np.full(m, -1, np.int64), "arrival": np.full(m, -1, np.int64),
           "first_consumed": np.full(m, -1, np.int64), "discard_tick": np.full(m, -1, np.int64)}
    n_rx = -(-horizon // RX)
    rx = {"tick": np.arange(n_rx, dtype=np.int64) * RX, "held": np.full(n_rx, -1, np.int64),
          "waiting": np.zeros(n_rx, np.int64), "in_flight": np.zeros(n_rx, np.int64)}

    transit = {}            # transport: arrival tick -> [ids]
    n_transit = 0
    waiting = []            # stage: ids waiting (fifo: oldest first; latest: at most one)
    busy = None             # stage: (id, finish tick)
    held = -1
    nxt = 0

    def deliver(i, t):
        nonlocal held
        obs["arrival"][i] = t
        held = i

    for t in range(horizon):
        def receive():
            k = t // RX
            rx["held"][k] = held
            rx["waiting"][k] = len(waiting)
            rx["in_flight"][k] = (busy is not None) if stage else n_transit
            if held >= 0 and obs["first_consumed"][held] < 0:
                obs["first_consumed"][held] = t

        def start():
            nonlocal busy
            if stage and busy is None and waiting:
                i = waiting.pop(0)
                obs["start"][i] = t
                busy = (i, t + source.service)

        def capture():
            nonlocal nxt, n_transit
            while nxt < m and caps[nxt] == t:
                i, nxt = nxt, nxt + 1
                if stage:
                    if source.policy == "latest" and waiting:
                        j = waiting.pop()
                        obs["discard_tick"][j] = t
                    waiting.append(i)
                else:
                    d = source.delays[i % len(source.delays)]
                    if d == 0:
                        deliver(i, t)
                    else:
                        transit.setdefault(t + d, []).append(i)
                        n_transit += 1

        is_rx = t % RX == 0
        if order == "rx_first" and is_rx:
            receive()
        # (1) complete and deliver
        if stage:
            if busy is not None and busy[1] == t:
                deliver(busy[0], t)
                busy = None
        else:
            for i in transit.pop(t, []):
                deliver(i, t)
                n_transit -= 1
        # (2) capture, (3) start
        if order == "start_first":
            start()
            capture()
            start()          # idle-server rule
        else:
            capture()
            start()
        # (4) receiver
        if order != "rx_first" and is_rx:
            receive()
    return Run(source, offset, horizon, order, obs, rx)


# ------------------------------------------------------------------ estimators

def estimate(run, rec, method, nominal=NOMINAL):
    if method not in METHODS:
        raise ValueError(method)
    h_id = run.rx["held"]
    ok = h_id >= 0
    i = np.maximum(h_id, 0)
    c = run.obs["capture"][i]
    t = run.rx["tick"]
    if method == "raw":
        hz = np.zeros(len(t), np.int64)
    elif method == "nominal":
        hz = nominal + (t - run.obs["arrival"][i])
    else:
        hz = t - c
    q = rec["q"][c] + rec["qd"][c] * (hz * TICK)
    return {"q": np.where(ok, q, np.nan), "qd": np.where(ok, rec["qd"][c], np.nan),
            "horizon": np.where(ok, hz, -1)}
