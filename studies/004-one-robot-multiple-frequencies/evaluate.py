"""Scoring: tool pose errors, joint-space distance to a trajectory, the camera-ray estimate of
the mark, exposure-time truth, and segment statistics. Pure functions over arrays."""
import numpy as np

import scene


def rot_angle(Ra, Rb):
    """Angle of the rotation between two orientation matrices (rad)."""
    c = (np.trace(Ra.T @ Rb) - 1) / 2
    return float(np.arccos(np.clip(c, -1.0, 1.0)))


def tool_errors(kin, q_est6, q_true6):
    """Tool-point position error (m, vector) and orientation error angle (rad)."""
    pe, Re = kin.tool(q_est6)
    pt, Rt = kin.tool(q_true6)
    return pe - pt, rot_angle(Re, Rt)


def hermite(t, t0, t1, q0, q1, v0, v1):
    """Cubic Hermite between two samples (times in s, velocities in rad/s)."""
    h = t1 - t0
    s = (t - t0) / h
    h00, h10 = 2 * s**3 - 3 * s**2 + 1, s**3 - 2 * s**2 + s
    h01, h11 = -2 * s**3 + 3 * s**2, s**3 - s**2
    return h00 * q0 + h10 * h * v0 + h01 * q1 + h11 * h * v1


def state_at(times_ms, q, qd, t_ms, method="hermite"):
    """Simulator truth at an arbitrary time from the 1 kHz state trace.

    Exposure truth is defined as the cubic Hermite interpolant of the recorded joint positions
    and velocities between the bracketing physics steps; 'linear' is kept to bound it."""
    k = int(np.floor(t_ms - times_ms[0]))
    if t_ms == times_ms[k]:
        return q[k].copy()
    if method == "linear":
        w = t_ms - times_ms[k]
        return q[k] + w * (q[k + 1] - q[k])
    return hermite(t_ms * 1e-3, times_ms[k] * 1e-3, times_ms[k + 1] * 1e-3, q[k], q[k + 1], qd[k], qd[k + 1])


def mark_estimate(kin, q_est6, b):
    """Intersect the ray along the ideal bearing b (camera frame) from the ESTIMATED camera pose
    with the known table plane. The mark's coordinates are not an input."""
    p, R = kin.camera(q_est6)
    return scene.intersect_plane(p, R, b)


def min_distance_to_path(points, path, chunk=256):
    """Minimum Euclidean joint-space distance (rad) from each point to the piecewise-linear path
    through the trace samples, and the fractional sample index of the nearest point."""
    a, b = path[:-1], path[1:]
    ab = b - a
    ab2 = np.maximum((ab * ab).sum(1), 1e-300)
    dist = np.empty(len(points))
    where = np.empty(len(points))
    for i in range(0, len(points), chunk):
        p = points[i:i + chunk, None, :]
        s = np.clip(((p - a) * ab).sum(2) / ab2, 0.0, 1.0)
        d2 = (((a + s[..., None] * ab) - p) ** 2).sum(2)
        j = d2.argmin(1)
        dist[i:i + chunk] = np.sqrt(d2[np.arange(len(j)), j])
        where[i:i + chunk] = j + s[np.arange(len(j)), j]
    return dist, where


def stats(x):
    """rms, p95 and peak of a nonnegative error magnitude."""
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if x.size == 0:
        return {"n": 0, "rms": None, "p95": None, "peak": None}
    return {"n": int(x.size), "rms": float(np.sqrt((x * x).mean())),
            "p95": float(np.percentile(x, 95)), "peak": float(x.max())}


def bias_and_motion(err_xy):
    """Planar error vectors (n, 2): the stable bias (norm of the mean) and the apparent motion
    (rms deviation from the mean, and the largest extent of the estimate's path)."""
    e = np.asarray(err_xy, float)
    e = e[np.all(np.isfinite(e), 1)]
    if len(e) == 0:
        return {"bias": None, "motion_rms": None, "extent": None}
    mu = e.mean(0)
    dev = e - mu
    span = np.sqrt(((e[:, None, :] - e[None, :, :]) ** 2).sum(2)).max() if len(e) < 2000 else None
    return {"bias": float(np.hypot(*mu)), "motion_rms": float(np.sqrt((dev * dev).sum(1).mean())),
            "extent": None if span is None else float(span)}
