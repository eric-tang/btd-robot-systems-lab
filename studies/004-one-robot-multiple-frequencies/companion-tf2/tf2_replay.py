"""Which transform did you ask for? Study 004's matched-A replay through a real ROS 2 tf2 buffer.

    python tf2_replay.py            # from companion-tf2/, in the ROS 2 environment (README)

Companion, not formal evidence. It replays formal run A offline: the frozen baseline trace, the
ideal bearings in frames.csv and the formal release rows. No node, no DDS, no live data.

At every phase-0 consumer release on matched-A the latest delivered frame is scored twice from one
tf2 buffer: once with the transform tf2 returns for "latest" (time 0), once with the transform at
the image's exposure time. The buffer holds only joint samples delivered by that release, each
stamped with its capture time, one tf edge per joint. Two further buffers show what is lost when
times are not kept per joint: one composite base-to-camera transform restamped "now" from the
newest samples, and one composite stamped at capture (interpolated as a whole by tf2).

Time. The formal clock counts 1/3 us units. Joint captures are whole milliseconds and convert to
whole nanoseconds exactly. Exposure k is at k * 33 1/3 ms, which is a whole number of nanoseconds
only when k is a multiple of 3; otherwise it is rounded to the nearest nanosecond (ties to even),
an error of at most 0.5 ns. All stamps carry a nonzero epoch, because tf2 reads time 0 as "latest".

Camera frame. `wrist_cam` keeps the formal (MuJoCo) convention: x right, y up, looking along -z.
It is not the ROS optical frame (z forward, y down). lookup_transform("base", "wrist_cam", t)
returns the camera pose in the base frame: its translation is the camera centre and its rotation
maps camera-frame bearings into the base frame.
"""
import csv
import gzip
import hashlib
import io
import json
import pathlib
import platform
import sys
from fractions import Fraction

import numpy as np
import tf2_ros
from geometry_msgs.msg import TransformStamped
from rclpy.duration import Duration
from rclpy.time import Time

HERE = pathlib.Path(__file__).resolve().parent
STUDY = HERE.parent
RUN_A = STUDY / "formal" / "results" / "run-A"
CHAIN_JSON = HERE / "inputs" / "chain.json"
OUT = HERE / "results"

EPOCH_NS = 1000 * 10**9          # nonzero epoch: tf2 treats time 0 as "the latest available"
NS_PER_MS = 10**6
U_PER_MS = 3000                  # formal clock: 1/3 us units
FRAME_U = 100_000                # 30 Hz exposure period in units
CAM_LATENCY_MS = 20
ROOT, CAM = "base", "wrist_cam"
SEGMENT = "matched-A"
DELIVERIES_MS = {"sync": (0, 0, 0), "mixed": (0, 5, 10)}   # shoulder, elbow, wrist delivery delay
AGREE_MM = 1e-6                  # declared before the first comparison run (README)


# ------------------------------------------------------------------ time
def ns_from_ms(ms):
    return EPOCH_NS + int(ms) * NS_PER_MS


def ns_from_units(u):
    """Formal clock units (1/3 us) -> tf2 nanoseconds, rounded to nearest, ties to even."""
    return EPOCH_NS + round(Fraction(int(u) * 1000, 3))


def exposure_units(frame):
    return int(frame) * FRAME_U


# ------------------------------------------------------------------ rotations (quaternions w, x, y, z)
def qmul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return np.array([aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw])


def qz(angle):
    return np.array([np.cos(angle / 2), 0.0, 0.0, np.sin(angle / 2)])


def qmat(q):
    w, x, y, z = np.asarray(q, float) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def tf_msg(parent, child, pos, quat_wxyz, ns):
    t = TransformStamped()
    t.header.frame_id, t.child_frame_id = parent, child
    t.header.stamp = Time(nanoseconds=int(ns)).to_msg()
    t.transform.translation.x, t.transform.translation.y, t.transform.translation.z = map(float, pos)
    w, x, y, z = map(float, quat_wxyz)
    t.transform.rotation.x, t.transform.rotation.y, t.transform.rotation.z, t.transform.rotation.w = x, y, z, w
    return t


def pose_of(t):
    tr, r = t.transform.translation, t.transform.rotation
    return np.array([tr.x, tr.y, tr.z]), qmat([r.w, r.x, r.y, r.z])


def stamp_ns(t):
    return Time.from_msg(t.header.stamp).nanoseconds


# ------------------------------------------------------------------ the chain
class Chain:
    """Fixed parts of the base-to-wrist-camera chain (inputs/chain.json). Active joints are tf edges."""

    def __init__(self, path=CHAIN_JSON):
        self.d = json.loads(pathlib.Path(path).read_text())
        self.edges = self.d["edges"]
        self.cam = self.d["camera"]
        self.active = {e["active_index"]: e for e in self.edges if "active_index" in e}
        assert sorted(self.active) == [0, 1, 2]

    def edge_quat(self, e, q=None):
        angle = e.get("lock", 0.0) if "joint" in e and q is None else (q if q is not None else 0.0)
        return qmul(e["quat_wxyz"], qz(angle)) if "joint" in e else np.asarray(e["quat_wxyz"], float)

    def static_msgs(self):
        out = [tf_msg(e["parent"], e["child"], e["pos"], self.edge_quat(e), 0)
               for e in self.edges if "active_index" not in e]
        out.append(tf_msg(self.cam["parent"], self.cam["child"], self.cam["pos"], self.cam["quat_wxyz"], 0))
        return out

    def joint_msg(self, j, q, ns):
        e = self.active[j]
        return tf_msg(e["parent"], e["child"], e["pos"], self.edge_quat(e, q), ns)

    def fk(self, q_active):
        """Camera centre and rotation in the base frame, composed in numpy (no tf2)."""
        p, R = np.zeros(3), np.eye(3)
        for e in self.edges:
            q = q_active[e["active_index"]] if "active_index" in e else None
            p, R = p + R @ np.asarray(e["pos"]), R @ qmat(self.edge_quat(e, q))
        return p + R @ np.asarray(self.cam["pos"]), R @ qmat(self.cam["quat_wxyz"])


def new_buffer(chain):
    b = tf2_ros.Buffer(cache_time=Duration(seconds=60))
    for t in chain.static_msgs():
        b.set_transform_static(t, "study004")
    return b


def lookup(buf, ns=None, target=ROOT, source=CAM):
    """ns None asks tf2 for the latest transform (time 0). Returns (position, rotation, stamp ns)."""
    t = buf.lookup_transform(target, source, Time() if ns is None else Time(nanoseconds=int(ns)))
    p, R = pose_of(t)
    return p, R, stamp_ns(t)


class DeliveredJoints:
    """One tf2 buffer, one edge per active joint, fed only with samples delivered by the current
    consumption time. Sample k of a joint is captured at k ms and arrives at k + delay ms."""

    def __init__(self, chain, q_active, delays_ms):
        self.chain, self.q = chain, np.asarray(q_active, float)
        self.delays = tuple(int(d) for d in delays_ms)
        self.buf = new_buffer(chain)
        self.next = [0, 0, 0]

    def advance(self, t_ms):
        for j in range(3):
            while self.next[j] < len(self.q) and self.next[j] + self.delays[j] <= t_ms:
                k = self.next[j]
                self.buf.set_transform(self.chain.joint_msg(j, self.q[k, j], ns_from_ms(k)), "study004")
                self.next[j] += 1

    def newest_capture_ms(self):
        return [n - 1 for n in self.next]


class Composite:
    """One base-to-camera transform per millisecond, computed outside tf2 from joint values.
    restamp=True: the newest delivered sample of each joint, stamped at the tick ("now").
    restamp=False: the samples captured at that tick, stamped with their capture time."""

    def __init__(self, chain, q_active, delays_ms, restamp):
        self.chain, self.q, self.delays, self.restamp = chain, np.asarray(q_active, float), delays_ms, restamp
        self.buf = tf2_ros.Buffer(cache_time=Duration(seconds=60))
        self.next = 0

    def advance(self, t_ms):
        while self.next <= t_ms and self.next < len(self.q):
            k = self.next
            if self.restamp:
                if k >= max(self.delays):
                    qa = np.array([self.q[k - d, j] for j, d in enumerate(self.delays)])
                    self._put(qa, k)
            else:
                self._put(self.q[k], k)
            self.next += 1

    def _put(self, qa, k):
        p, R = self.chain.fk(qa)
        self.buf.set_transform(tf_msg(ROOT, CAM, p, mat_quat(R), ns_from_ms(k)), "study004")


def mat_quat(R):
    """Rotation matrix -> quaternion (w, x, y, z), w >= 0."""
    t = np.trace(R)
    if t > 0:
        s = 2 * np.sqrt(1 + t)
        q = [s / 4, (R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s]
    else:
        i = int(np.argmax(np.diag(R)))
        j, k = (i + 1) % 3, (i + 2) % 3
        s = 2 * np.sqrt(1 + R[i, i] - R[j, j] - R[k, k])
        q = [0.0, 0.0, 0.0, 0.0]
        q[0] = (R[k, j] - R[j, k]) / s
        q[1 + i], q[1 + j], q[1 + k] = s / 4, (R[j, i] + R[i, j]) / s, (R[k, i] + R[i, k]) / s
    q = np.array(q)
    return q if q[0] >= 0 else -q


# ------------------------------------------------------------------ scoring (as formal core.mark_estimate)
def intersect_plane(p, R, b, point, normal):
    ray = R @ b
    s = ((np.asarray(point) - p) @ normal) / (ray @ normal)
    return p + s * ray


# ------------------------------------------------------------------ inputs from run A
def verified(path):
    sums = dict(reversed(line.split("  ", 1)) for line in (RUN_A / "SHA256SUMS").read_text().splitlines())
    h = hashlib.sha256(path.read_bytes()).hexdigest()
    if sums.get(path.name) != h:
        raise RuntimeError(f"{path.name} does not match run-A/SHA256SUMS")
    return h


def load_inputs():
    tr = RUN_A / "baseline_trace.npy.gz"
    hashes = {p.name: verified(p) for p in (tr, RUN_A / "frames.csv", RUN_A / "releases_primary.csv")}
    with gzip.open(tr, "rb") as g:
        arr = np.load(io.BytesIO(g.read()))
    q_active = arr[:, [1, 2, 3]]          # trace columns 0..5: shoulder_pan, shoulder_lift, elbow_flex, wrist_flex, ...
    frames = list(csv.DictReader((RUN_A / "frames.csv").open()))
    rel = list(csv.DictReader((RUN_A / "releases_primary.csv").open()))
    return q_active, frames, rel, hashes


def formal_rows(rel, delivery, method):
    rows = [r for r in rel if r["segment"] == SEGMENT and r["delivery"] == delivery and r["method"] == method]
    return {int(float(r["t_ms"])): np.array([float(r["B_x_mm"]), float(r["B_y_mm"])]) for r in rows}


def latest_frame(frames, t_ms):
    """Index of the latest frame delivered by t (delivery at the first tick at or after arrival)."""
    ok = [int(f["frame"]) for f in frames if float(f["delivery_tick_ms"]) <= t_ms]
    return ok[-1]


# ------------------------------------------------------------------ the replay
def replay(chain=None):
    chain = chain or Chain()
    q, frames, rel, hashes = load_inputs()
    point, normal = np.array(chain.d["plane"]["point"]), np.array(chain.d["plane"]["normal"])
    mark = np.array(chain.d["mark_for_scoring_only"])
    bearing = {int(f["frame"]): np.array([float(f["bearing_x"]), float(f["bearing_y"]), float(f["bearing_z"])])
               for f in frames}
    releases = sorted(formal_rows(rel, "sync", "latest"))
    assert len(releases) == 15, len(releases)

    sources = {
        ("sync", "per-joint"): DeliveredJoints(chain, q, DELIVERIES_MS["sync"]),
        ("mixed", "per-joint"): DeliveredJoints(chain, q, DELIVERIES_MS["mixed"]),
        ("mixed", "composite restamped now"): Composite(chain, q, DELIVERIES_MS["mixed"], restamp=True),
        ("sync", "composite at capture"): Composite(chain, q, DELIVERIES_MS["sync"], restamp=False),
    }
    plan = [  # (delivery, buffer, query, formal row compared, thresholded)
        ("sync", "per-joint", "latest", ("sync", "latest"), True),
        ("sync", "per-joint", "exposure", ("sync", "exposure"), True),
        ("mixed", "per-joint", "latest", ("mixed", "common"), True),
        ("mixed", "per-joint", "exposure", ("mixed", "exposure"), True),
        ("mixed", "composite restamped now", "latest", ("mixed", "latest"), True),
        ("mixed", "composite restamped now", "exposure", ("mixed", "exposure"), False),
        ("sync", "composite at capture", "exposure", ("sync", "exposure"), False),
    ]
    rec = {i: {"tf2_mm": [], "formal_mm": [], "delta_mm": [], "stamp_lag_ms": [], "failures": []} for i in range(len(plan))}
    for t in releases:
        k = latest_frame(frames, t)
        exp_u = exposure_units(k)
        assert exp_u + CAM_LATENCY_MS * U_PER_MS <= t * U_PER_MS
        for src in sources.values():
            src.advance(t)
        for i, (dl, bufname, query, frow, _) in enumerate(plan):
            src = sources[(dl, bufname)]
            try:
                p, R, st = lookup(src.buf, None if query == "latest" else ns_from_units(exp_u))
            except tf2_ros.TransformException as ex:
                rec[i]["failures"].append({"t_ms": t, "error": type(ex).__name__})
                continue
            err = (intersect_plane(p, R, bearing[k], point, normal) - mark)[:2] * 1000
            ref = formal_rows(rel, *frow)[t]
            rec[i]["tf2_mm"].append(err.tolist())
            rec[i]["formal_mm"].append(ref.tolist())
            rec[i]["delta_mm"].append(float(np.linalg.norm(err - ref)))
            rec[i]["stamp_lag_ms"].append((t * NS_PER_MS - (st - EPOCH_NS)) / NS_PER_MS)

    rows = []
    for i, (dl, bufname, query, frow, thr) in enumerate(plan):
        r = rec[i]
        tf = np.linalg.norm(np.array(r["tf2_mm"]), axis=1) if r["tf2_mm"] else np.array([])
        fm = np.linalg.norm(np.array(r["formal_mm"]), axis=1) if r["formal_mm"] else np.array([])
        rows.append({
            "delivery": dl, "buffer": bufname, "query": query, "formal_row": f"{frow[0]} {frow[1]}",
            "releases": len(releases), "scored": len(tf), "lookup_failures": len(r["failures"]),
            "failures": r["failures"],
            "stamp_lag_ms": sorted(set(round(x, 6) for x in r["stamp_lag_ms"])),
            "tf2_rms_mm": float(np.sqrt(np.mean(tf ** 2))) if len(tf) else None,
            "formal_rms_mm": float(np.sqrt(np.mean(fm ** 2))) if len(fm) else None,
            "max_delta_mm": max(r["delta_mm"]) if r["delta_mm"] else None,
            "thresholded": thr,
            "agrees": (len(tf) == len(releases) and max(r["delta_mm"]) <= AGREE_MM) if thr else None,
        })
    return {"label": "companion replay of formal run A (synthetic; simulated SO-101, ideal bearings); not formal evidence",
            "segment": SEGMENT, "phase_ms": 0, "releases_ms": releases, "epoch_ns": EPOCH_NS,
            "agreement_threshold_mm": AGREE_MM, "inputs_sha256": hashes,
            "chain_sha256": hashlib.sha256(CHAIN_JSON.read_bytes()).hexdigest(),
            "environment": environment(), "rows": rows,
            "passed": all(r["agrees"] for r in rows if r["thresholded"])}


def environment():
    meta = pathlib.Path(sys.prefix) / "conda-meta"
    pk = {}
    for name in ("ros2-tf2", "ros-jazzy-tf2-py", "ros-jazzy-tf2-ros-py", "ros-jazzy-rclpy", "ros-jazzy-geometry-msgs"):
        for f in sorted(meta.glob(f"{name}-[0-9]*.json")):
            d = json.loads(f.read_text())
            pk[name] = f'{d["version"]} {d["build"]} ({d["channel"].rsplit("/", 1)[-1]})'
    return {"ros_distro": "jazzy", "python": platform.python_version(), "numpy": np.__version__,
            "machine": platform.machine(), "packages": pk}


def table(res):
    lines = ["| Delivery | tf2 buffer | Query | Formal row | tf2 RMS (mm) | Formal RMS (mm) | Max per-release diff (mm) | Lookup failures | Stamp lag (ms) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        lag = ", ".join(f"{x:g}" for x in r["stamp_lag_ms"])
        lines.append(f'| {r["delivery"]} | {r["buffer"]} | {r["query"]} | {r["formal_row"]} | {r["tf2_rms_mm"]:.4f} | '
                     f'{r["formal_rms_mm"]:.4f} | {r["max_delta_mm"]:.2e} | {r["lookup_failures"]} | {lag} |')
    return "\n".join(lines) + "\n"


def main():
    res = replay()
    OUT.mkdir(exist_ok=True)
    (OUT / "comparison.json").write_text(json.dumps(res, indent=1) + "\n")
    (OUT / "comparison.md").write_text(table(res))
    print(table(res))
    print("passed" if res["passed"] else "FAILED")
    sys.exit(0 if res["passed"] else 1)


if __name__ == "__main__":
    main()
