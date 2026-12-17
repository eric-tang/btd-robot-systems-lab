"""The reference motion: one fixed sequence of segments on the 1 kHz grid.

Every segment starts and ends at HOME. Excursions are minimum-jerk out and back. Joint-space
segments move the active joints directly. Camera-space segments solve a planar inverse
kinematics problem at every tick for the camera centre (x, z) and its depression angle
(pitch below horizontal); the arm's three active joints span exactly these three planar
coordinates because shoulder_pan is locked and the wrist-roll lock puts the optical axis in
the arm's plane.
"""
import numpy as np

import scene

WARMUP_MS = 1000
OUT_MS, BACK_MS, HOLD_MS = 600, 600, 300

# HOME: camera centre at x 0.25 m, z 0.20 m, looking straight at the mark (0.206 m away,
# 76 degrees elevation). Chosen in feasibility for >= 0.19 rad joint-range margin over every segment.
HOME_SEED = np.array([-0.91, 0.73, 0.93])
HOME_CAM_XZ = np.array([0.25, 0.20])


def minjerk(s):
    s = np.clip(s, 0.0, 1.0)
    return s**3 * (10 - 15 * s + 6 * s * s)


def cam_coords(kin, qa):
    """Active joints -> camera centre x, z and depression angle of the optical axis."""
    p, R = kin.camera(scene.full_q(qa))
    look = -R[:, 2]
    return np.array([p[0], p[2], np.arctan2(-look[2], look[0])])


def ik(kin, target, seed, tol=1e-13, iters=50):
    """Newton's method with a central-difference Jacobian; raises if it does not converge."""
    q = np.array(seed, float)
    for _ in range(iters):
        r = cam_coords(kin, q) - target
        r[2] = (r[2] + np.pi) % (2 * np.pi) - np.pi
        if np.max(np.abs(r)) < tol:
            lo, hi = kin.m.jnt_range[scene.ACTIVE_IDX].T
            if np.any(q < lo) or np.any(q > hi):
                raise RuntimeError(f"IK solution outside the joint ranges: {q}")
            return q
        J = np.empty((3, 3))
        h = 1e-7
        for j in range(3):
            dq = np.zeros(3)
            dq[j] = h
            J[:, j] = (cam_coords(kin, q + dq) - cam_coords(kin, q - dq)) / (2 * h)
        J[2] = (J[2] + np.pi) % (2 * np.pi) - np.pi
        q = q - np.linalg.solve(J, r)
    raise RuntimeError(f"IK did not converge: residual {r}")


def looking_at(xz, point=scene.MARK_POS):
    """Camera coordinates at centre xz with the optical axis through the point (in the plane)."""
    dx, dz = point[0] - xz[0], point[2] - xz[1]
    return np.array([xz[0], xz[1], np.arctan2(-dz, dx)])


def home(kin):
    return ik(kin, looking_at(HOME_CAM_XZ), HOME_SEED)


# Segments: (name, kind, parameters). Joint deltas are (shoulder, elbow, wrist) in rad.
SEGMENTS = [
    ("rest", "rest", {"ms": 500}),
    ("single-elbow", "joint", {"delta": (0.0, 0.25, 0.0)}),
    ("shoulder-dominant", "joint", {"delta": (0.25, 0.08, -0.08)}),
    ("wrist-dominant", "joint", {"delta": (0.04, -0.04, 0.35)}),
    # Orbit about the mark at fixed range: the camera rises from 76 to 88 degrees elevation
    # (lowering it is infeasible: the shoulder reaches its range limit).
    ("target-centred", "orbit", {"delta_elev": np.radians(12.0)}),
    # The same straight camera-centre path, two fixed orientations.
    ("matched-A", "translate", {"delta_xz": (-0.05, 0.0), "pitch_offset": 0.0}),
    ("reorient-to-B", "reorient", {"pitch_offset": np.radians(10.0), "ms": 400}),
    ("matched-B", "translate", {"delta_xz": (-0.05, 0.0), "pitch_offset": np.radians(10.0)}),
    ("reorient-home", "reorient", {"pitch_offset": 0.0, "from_offset": np.radians(10.0), "ms": 400}),
]
SCORED = ("rest", "single-elbow", "shoulder-dominant", "wrist-dominant", "target-centred",
          "matched-A", "matched-B")


def build_reference(kin):
    """q_ref for every tick (k ms), and the segment table [(name, start_ms, end_ms)]."""
    qh = home(kin)
    ch = cam_coords(kin, qh)
    rows = [np.tile(qh, (WARMUP_MS, 1))]
    table = [("warmup", 0, WARMUP_MS)]
    t = WARMUP_MS
    seed = qh.copy()

    def excursion():
        s_out = minjerk(np.arange(OUT_MS) / OUT_MS)
        s_back = 1 - minjerk(np.arange(BACK_MS) / BACK_MS)
        return np.concatenate([s_out, s_back, np.zeros(HOLD_MS)])

    for name, kind, p in SEGMENTS:
        if kind == "rest":
            seg = np.tile(qh, (p["ms"], 1))
        elif kind == "joint":
            seg = qh + excursion()[:, None] * np.array(p["delta"])
        else:
            if kind == "orbit":
                v = ch[:2] - scene.MARK_POS[[0, 2]]
                r0, e0 = np.hypot(*v), np.arctan2(v[1], -v[0])
                targets = []
                for s in excursion():
                    e = e0 + s * p["delta_elev"]
                    xz = scene.MARK_POS[[0, 2]] + r0 * np.array([-np.cos(e), np.sin(e)])
                    targets.append(looking_at(xz))
            elif kind == "translate":
                targets = [np.array([*(ch[:2] + s * np.array(p["delta_xz"])), ch[2] + p["pitch_offset"]])
                           for s in excursion()]
            elif kind == "reorient":
                a, b = p.get("from_offset", 0.0), p["pitch_offset"]
                n = p["ms"]
                s = np.concatenate([minjerk(np.arange(n) / n), np.ones(200)])
                targets = [np.array([ch[0], ch[1], ch[2] + a + si * (b - a)]) for si in s]
            seg = []
            for tg in targets:
                seed = ik(kin, tg, seed)
                seg.append(seed.copy())
            seg = np.array(seg)
        rows.append(seg)
        table.append((name, t, t + len(seg)))
        t += len(seg)
    rows.append(np.tile(qh, (300, 1)))
    table.append(("end", t, t + 300))
    return np.concatenate(rows), table
