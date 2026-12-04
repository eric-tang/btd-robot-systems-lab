"""Featured article animation, "The world didn't wait" (amendment A8). CONCEPTUAL ILLUSTRATION, NOT EVIDENCE.

One joint, then two. Angles are the formal logs (E1 sample-driven, E2 time-driven; bitwise identical before
the resumption tick) through ONE uniform mapping, used for every element in every frame:
    displayed angle = PHI0 + K * (logged angle - Q0)       K = 12, Q0 = 0.5 rad
Time is slowed 1000x (1 ms of simulation = 1 s of video) while anything moves; holds are marked "paused".
Render-only MuJoCo geometry (housing, shaft, solid link, ghost reference link, error arc): compiled from
model.xml plus display geoms, put through mj_forward only, never stepped. Simplified geometry, not a motor model.

Usage: python video/featured.py   (from the study directory; needs ffmpeg and a GPU EGL display)
"""
import json
import sys
from pathlib import Path

import mujoco
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from analysis import read_log  # noqa: E402
from experiment import MODEL, Params  # noqa: E402
from video.clips import Encoder  # noqa: E402
from video.mujoco_view import Renderer, add_band  # noqa: E402

P = Params()
OUT = HERE / "featured"
LOGS = HERE.parent / "results" / "logs"
K, Q0 = 12.0, 0.5
LINK, R_ARC, R_TAU = 0.12, 0.098, 0.034          # m (display only)
FPS, W, H, DPI = 30, 1280, 720, 100
PW, PH = 640, 560                                 # one panel, pixels; same scale before and after the split
FOVY = 0.225                                      # m, vertical extent of a panel (orthographic)
LOOK_Y = 0.056                                    # m, panel centre above the pivot
BLUE, ORANGE = (0.145, 0.490, 0.878), (0.957, 0.447, 0.188)
NEUTRAL = (0.30, 0.33, 0.37)
BG = (0.905, 0.925, 0.945)
TEXT, TEXT2 = "#1d2329", "#5b6570"
LABEL = "CONCEPTUAL ILLUSTRATION"
SUB = "angles ×12 · slowed ×1000 · simulated, not measured"
R_TICK, A_TICK = 5990, 6040                       # last update before the gap, resumption


# ---------- render-only model ----------
def build_model():
    spec = mujoco.MjSpec.from_file(str(MODEL))
    spec.stat.extent = 0.3
    spec.visual.map.znear = 0.01
    spec.visual.global_.offwidth, spec.visual.global_.offheight = 1024, 1024
    spec.visual.headlight.ambient = [0.80, 0.80, 0.80]     # near-flat light: rendered colours stay true
    spec.visual.headlight.diffuse = [0.20, 0.20, 0.20]
    spec.visual.headlight.specular = [0, 0, 0]
    spec.add_material(name="matte", specular=0, shininess=0, reflectance=0)
    spec.add_material(name="metal", specular=0.25, shininess=0.6, reflectance=0)
    nc = {"contype": 0, "conaffinity": 0}
    w = spec.worldbody
    w.add_geom(type=mujoco.mjtGeom.mjGEOM_PLANE, size=[0, 0, 0.01], rgba=[*BG, 1], material="matte", **nc)
    metal, dark = [0.50, 0.53, 0.57, 1], [0.30, 0.32, 0.35, 1]
    w.add_geom(type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[0.0275, 0.010, 0], pos=[0, 0, 0.010], rgba=dark,
               material="metal", **nc)
    w.add_geom(type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[0.0255, 0.0102, 0], pos=[0, 0, 0.010], rgba=metal,
               material="metal", **nc)
    for k in range(6):                                                  # bolt heads on the housing face
        a = k * np.pi / 3 + np.pi / 6
        w.add_geom(type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[0.0022, 0.0012, 0],
                   pos=[0.0205 * np.cos(a), 0.0205 * np.sin(a), 0.0212], rgba=dark, material="metal", **nc)
    w.add_geom(type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[0.0075, 0.012, 0], pos=[0, 0, 0.012], rgba=dark,
               material="metal", **nc)
    for name, z, alpha in (("ghost", 0.0255, 0.30), ("solid", 0.0300, 1.0)):
        b = w.add_body(name=name, pos=[0, 0, z])
        b.explicitinertial = True
        b.mass, b.inertia = 1.0, [0.01, 0.01, 0.01]
        b.add_joint(name=f"{name}_hinge", type=mujoco.mjtJoint.mjJNT_HINGE, axis=[0, 0, 1])
        b.add_geom(name=f"{name}_bar", type=mujoco.mjtGeom.mjGEOM_BOX, size=[LINK / 2, 0.0068, 0.0028],
                   pos=[LINK / 2, 0, 0], rgba=[*NEUTRAL, alpha], material="metal", **nc)
        b.add_geom(name=f"{name}_hub", type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[0.0115, 0.0030, 0],
                   rgba=[*NEUTRAL, alpha], material="metal", **nc)
        b.add_geom(name=f"{name}_end", type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[0.0068, 0.0028, 0],
                   pos=[LINK, 0, 0], rgba=[*NEUTRAL, alpha], material="metal", **nc)
    return spec.compile()


def display_angle(theta, phi0):
    return phi0 + K * (np.asarray(theta) - Q0)


def set_pose(m, d, phi_link, phi_ghost):
    d.qpos[m.jnt_qposadr[m.joint("solid_hinge").id]] = phi_link
    d.qpos[m.jnt_qposadr[m.joint("ghost_hinge").id]] = phi_ghost
    mujoco.mj_forward(m, d)


def set_color(m, rgb):
    for name, alpha in (("ghost", 0.30), ("solid", 1.0)):
        for part in ("bar", "hub", "end"):
            m.geom_rgba[m.geom(f"{name}_{part}").id] = (*rgb, alpha)


def arc_points(a0, a1, r, z, n):
    a = np.linspace(a0, a1, n)
    return np.stack([r * np.cos(a), r * np.sin(a), np.full(n, z)], 1)


def add_polyline(scn, pts, width, rgba):
    for p0, p1 in zip(pts[:-1], pts[1:]):
        add_band(scn, p0, p1, width, rgba)


R_BEFORE = R_ARC + 0.017


def scene_extras(phi_link, phi_ghost, torque=None, rgb=NEUTRAL, before=None):
    """Error arc between link and ghost (with end ticks); optional thin 'before' arc (the angle error at the
    last update before the interruption, anchored to the link); optional curved torque arrow."""
    def extra(scn):
        z = 0.034
        if before is not None:
            col = (0.45, 0.48, 0.52, 1.0)   # opaque: translucent geoms at equal depth blend in unstable order
            add_polyline(scn, arc_points(phi_link, phi_link + before, R_BEFORE, z, int(np.degrees(before) / 2) + 2),
                         0.0008, col)
            for a in (phi_link, phi_link + before):
                c, s_ = np.cos(a), np.sin(a)
                add_band(scn, [(R_BEFORE - 0.003) * c, (R_BEFORE - 0.003) * s_, z],
                         [(R_BEFORE + 0.003) * c, (R_BEFORE + 0.003) * s_, z], 0.0008, col)
        n = max(3, int(abs(phi_ghost - phi_link) / np.radians(2)) + 2)
        add_polyline(scn, arc_points(phi_link, phi_ghost, R_ARC, z, n), 0.0016, (0.12, 0.14, 0.17, 1.0))
        for a in (phi_link, phi_ghost):
            c, s = np.cos(a), np.sin(a)
            add_band(scn, [(R_ARC - 0.005) * c, (R_ARC - 0.005) * s, z], [(R_ARC + 0.005) * c, (R_ARC + 0.005) * s, z],
                     0.0011, (0.12, 0.14, 0.17, 1.0))
        if torque is not None:
            tau, alpha = torque
            span = np.radians(150) * abs(tau) / 0.051               # +51 mN*m spans 150 degrees
            mid = np.radians(-90)
            a0, a1 = (mid - span / 2, mid + span / 2) if tau > 0 else (mid + span / 2, mid - span / 2)
            col = (*(np.array(BG) + (np.array(rgb) - np.array(BG)) * alpha), 1.0)   # fade by colour, stay opaque
            add_polyline(scn, arc_points(a0, a1, R_TAU, 0.036, max(3, int(np.degrees(span) / 4) + 2)), 0.0024, col)
            tip = np.array([R_TAU * np.cos(a1), R_TAU * np.sin(a1), 0.036])
            tangent = np.sign(a1 - a0) * np.array([-np.sin(a1), np.cos(a1), 0])
            radial = np.array([np.cos(a1), np.sin(a1), 0])
            for side in (1, -1):
                add_band(scn, tip, tip - 0.009 * tangent + side * 0.0055 * radial, 0.0024, col)
    return extra


# ---------- data and acceptance ----------
def load_runs():
    return {k: read_log(LOGS / f"{n}.csv.gz") for k, n in (("sample", "E1-sample"), ("time", "E2-time"))}


def check_acceptance(runs, write=True):
    s, t = runs["sample"], runs["time"]
    for key in ("q", "qd", "qref", "tau"):
        assert np.array_equal(s[key][:A_TICK], t[key][:A_TICK]), key   # one joint before the split is both runs
    lead = {k: (r["qref"] - r["q"]) * 1e3 for k, r in runs.items()}
    out = {"label": f"{LABEL}: values read from results/logs; asserted against the NOTES A8 intent entry",
           "mapping": {"K": K, "Q0_rad": Q0, "time_scale": 1000},
           "lead_mrad": {"599ms": lead["time"][R_TICK], "just_before_604ms": lead["time"][A_TICK - 1],
                         "604ms_sample": lead["sample"][A_TICK], "604ms_time": lead["time"][A_TICK]},
           "net_torque_mNm": {"599ms": t["tau"][R_TICK] * 1e3, "604ms_sample": s["tau"][A_TICK] * 1e3,
                              "604ms_time": t["tau"][A_TICK] * 1e3},
           "joint_turn_during_gap_mrad": (s["q"][A_TICK] - s["q"][R_TICK]) * 1e3}
    L, T = out["lead_mrad"], out["net_torque_mNm"]
    for got, want, tol in ((L["599ms"], 87.47, 0.01), (L["just_before_604ms"], 78.43, 0.01),
                           (L["604ms_sample"], 80.12, 0.01), (L["604ms_time"], 87.62, 0.01),
                           (T["599ms"], 51.0, 0.1), (T["604ms_sample"], -17.9, 0.1), (T["604ms_time"], 49.6, 0.1)):
        assert abs(got - want) <= tol, (got, want)
    assert round(T["599ms"]) == 51 and round(T["604ms_sample"]) == -18 and round(T["604ms_time"]) == 50
    out["displayed_deg"] = {k: float(np.degrees(K * v / 1e3)) for k, v in L.items()}
    if write:
        OUT.mkdir(exist_ok=True)
        (OUT / "acceptance.json").write_text(json.dumps(out, indent=1) + "\n")
    return out


# ---------- timeline ----------
# (start_s, end_s, kind, args): kind "play" maps video time linearly to ticks; "hold" shows one tick
TIMELINE = [
    (0.0, 3.5, "play", (5965, 6000)),
    (3.5, 7.5, "play", (6000, 6039)),
    (7.5, 8.7, "hold", 6039),
    (8.7, 9.5, "split", 6039),
    (9.5, 13.5, "hold", 6040),
    (13.5, 18.0, "torque", 6040),
]
DURATION = TIMELINE[-1][1]
CAPTIONS = [  # (start_s, end_s, text): one short line at a time
    (0.0, 3.5, "The reference (ghost) leads the joint."),
    (3.5, 8.7, "Updates stop. The reference freezes. The joint keeps turning."),
    (8.7, 9.5, "Updates resume, from the same state."),
    (9.5, 13.5, "Two ways to resume: different gaps to the reference."),
    (13.5, 18.0, "Net commanded torque, before → after resuming."),
]


def state_at(ts):
    for a, b, kind, arg in TIMELINE:
        if a <= ts < b or (b == DURATION and ts >= b):
            if kind == "play":
                i0, i1 = arg
                return kind, int(min(i1, i0 + (ts - a) / (b - a) * (i1 - i0))), (ts - a) / (b - a)
            return kind, arg, (ts - a) / (b - a)
    raise ValueError(ts)


# ---------- frames ----------
class Scene:
    def __init__(self, runs):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        self.plt, self.runs = plt, runs
        self.m = build_model()
        self.d = mujoco.MjData(self.m)
        self.rend = Renderer(self.m)
        s = runs["sample"]
        mid = 0.5 * (s["qref"][R_TICK] + s["q"][R_TICK])
        self.phi0 = np.pi / 2 - K * (mid - Q0)                       # the pair is centred on "up" at 599 ms
        self.before = K * (s["qref"][R_TICK] - s["q"][R_TICK])        # displayed angle error at 599 ms
        self.cam = mujoco.MjvCamera()
        self.cam.orthographic = 1
        self.cam.lookat[:] = (0, LOOK_Y, 0.02)
        self.cam.distance, self.cam.azimuth, self.cam.elevation = 0.3, 90.0, -89.99
        self.scale = PH / FOVY                                       # pixels per metre
        bg = self.panel("sample", 5965)[5, 5] / 255
        self.bg = tuple(float(c) for c in bg)
        fig = plt.figure(figsize=(W / DPI, H / DPI), dpi=DPI, facecolor=self.bg)
        self.fig = fig
        self.ax = fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, W)
        self.ax.set_ylim(H, 0)
        self.ax.axis("off")
        self.imgs = [self.ax.imshow(np.zeros((PH, PW, 3), np.uint8), extent=(0, PW, PH + 80, 80), zorder=1)
                     for _ in range(3)]
        fig.text(0.022, 0.955, LABEL, fontsize=24, color=TEXT, weight="bold", va="top")
        fig.text(0.022, 0.893, SUB, fontsize=18, color=TEXT2, va="top")
        self.paused = fig.text(0.978, 0.955, "", fontsize=19, color=TEXT2, va="top", ha="right")
        self.caption = fig.text(0.5, 0.045, "", fontsize=26, color=TEXT, ha="center", va="center")
        self.titles = [self.ax.text(0, 0, "", fontsize=26, color=TEXT, weight="bold", ha="center", va="center",
                                    zorder=3) for _ in range(2)]
        self.subs = [self.ax.text(0, 0, "", fontsize=20, color=TEXT2, ha="center", va="center", zorder=3)
                     for _ in range(2)]
        self.tags = [self.ax.text(0, 0, "", fontsize=20, color=TEXT, ha="center", va="center", zorder=3)
                     for _ in range(2)]
        self.befores = [self.ax.text(0, 0, "", fontsize=17, color=TEXT2, ha="right", va="center", zorder=3)
                        for _ in range(2)]
        self.arc_tag = self.ax.text(0, 0, "", fontsize=20, color=TEXT, ha="center", va="bottom", zorder=3)
        self.torque_txt = [self.ax.text(0, 0, "", fontsize=22, color=TEXT, ha="center", va="center", zorder=3)
                           for _ in range(2)]

    def angles(self, key, tick):
        r = self.runs[key]
        return display_angle(r["q"][tick], self.phi0), display_angle(r["qref"][tick], self.phi0)

    def panel(self, key, tick, color=NEUTRAL, torque=None):
        pl, pg = self.angles(key, tick)
        set_color(self.m, color)
        set_pose(self.m, self.d, pl, pg)
        before = self.before if tick >= 6000 else None                 # shown from the first missed update on
        return self.rend.render(self.d, self.cam, {0}, PW, PH, fovy=FOVY, shadows=False,
                                extra=scene_extras(pl, pg, torque, color, before))

    def before_label(self, k, x0, key, tick):
        pl, _ = self.angles(key, tick)
        a = pl + self.before + np.radians(4)
        self.befores[k].set_position(self.to_px(x0, ((R_BEFORE + 0.004) * np.cos(a), (R_BEFORE + 0.004) * np.sin(a))))
        self.befores[k].set_text("before")

    def to_px(self, x0, xy):
        """World (x, y) on the display plane -> figure pixels, for a panel whose left edge is at x0."""
        return x0 + PW / 2 + xy[0] * self.scale, 80 + PH / 2 - (xy[1] - LOOK_Y) * self.scale

    def draw(self, ts):
        kind, tick, frac = state_at(ts)
        for t_ in (*self.titles, *self.subs, *self.tags, *self.torque_txt, *self.befores, self.arc_tag):
            t_.set_text("")
            t_.set_alpha(1.0)
        self.paused.set_text("paused" if kind in ("hold", "split", "torque") else "")
        self.caption.set_text(next(c for a, b, c in CAPTIONS if a <= ts < b or (b == DURATION and ts >= b)))
        self.imgs[2].set_visible(False)
        for im in self.imgs:
            im.set_alpha(1.0)
        if kind in ("play", "hold") and tick < A_TICK:                 # one joint, centred
            img = self.panel("sample", tick)
            self.imgs[0].set_data(img)
            self.imgs[0].set_extent((320, 320 + PW, 80 + PH, 80))
            self.imgs[1].set_visible(False)
            pl, pg = self.angles("sample", tick)
            for tag, a, txt in ((self.tags[0], pl, "joint"), (self.tags[1], pg, "reference")):
                tag.set_position(self.to_px(320, (0.152 * np.cos(a), 0.152 * np.sin(a))))
                tag.set_text(txt)
            if tick < 6000:
                am = 0.5 * (pl + pg)
                self.arc_tag.set_position(self.to_px(320, ((R_ARC + 0.004) * np.cos(am), (R_ARC + 0.004) * np.sin(am))))
                self.arc_tag.set_text("angle error")
            else:
                self.before_label(0, 320, "sample", tick)
            return
        if kind == "split":                       # the one joint fades out; two identical copies fade in
            out_, in_ = max(0.0, 1 - frac / 0.4), min(1.0, max(0.0, (frac - 0.45) / 0.4))   # out, then in
            e = in_
            img = self.panel("sample", tick)
            for k, x, a in ((2, 320, out_), (0, 0, in_), (1, 640, in_)):
                self.imgs[k].set_data(img)
                self.imgs[k].set_extent((x, x + PW, 80 + PH, 80))
                self.imgs[k].set_visible(True)
                self.imgs[k].set_alpha(a)
            for k, x in ((0, 0), (1, 640)):
                self.before_label(k, x, "sample", tick)
                self.befores[k].set_alpha(e)
            return
        show_tau = kind == "torque"
        alpha = min(1.0, frac * 4.5 / 0.6) if show_tau else 0.0         # torque fades in over 0.6 s
        for k, (key, rgb, title, sub) in enumerate((("sample", BLUE, "sample-driven", "one ordinary step"),
                                                   ("time", ORANGE, "time-driven", "jumps to the present"))):
            x0 = 640 * k
            tau = self.runs[key]["tau"][tick]
            img = self.panel(key, tick, rgb, (tau, alpha) if show_tau else None)
            self.imgs[k].set_data(img)
            self.imgs[k].set_extent((x0, x0 + PW, 80 + PH, 80))
            self.imgs[k].set_visible(True)
            self.titles[k].set_position((x0 + PW / 2, 132))
            self.titles[k].set_text(title)
            self.subs[k].set_position((x0 + PW / 2, 168))
            self.subs[k].set_text(sub)
            self.before_label(k, x0, key, tick)
            if show_tau:
                before = self.runs[key]["tau"][R_TICK] * 1e3
                self.torque_txt[k].set_position((x0 + PW / 2, 620))
                self.torque_txt[k].set_text(f"net torque {round(before):+d} → {round(tau * 1e3):+d} mN·m"
                                            .replace("-", "−"))
                self.torque_txt[k].set_alpha(alpha)


def render_all():
    runs = load_runs()
    acc = check_acceptance(runs)
    OUT.mkdir(exist_ok=True)
    sc = Scene(runs)
    enc = Encoder(OUT / "world-didnt-wait.mp4")
    n = int(round(DURATION * FPS))
    keys = {"1-reference-leads": 2.0, "2-reference-frozen": 8.0, "3-resumed": 11.5, "4-net-torque": 17.0}
    stills = {}
    for f in range(n):
        ts = f / FPS
        sc.draw(ts)
        enc.emit(sc.fig)
        for name, kt in keys.items():
            if f == int(round(kt * FPS)):
                sc.fig.canvas.draw()
                stills[name] = np.asarray(sc.fig.canvas.buffer_rgba())[..., :3].copy()
    enc.close()
    from PIL import Image
    for name, arr in stills.items():
        Image.fromarray(arr).save(OUT / f"keyframe-{name}.png", optimize=False)
    Image.fromarray(stills["4-net-torque"]).save(OUT / "world-didnt-wait.poster.png", optimize=False)
    grid = np.full((2 * H + 20, 2 * W + 20, 3), 255, np.uint8)       # static alternative: 2x2 key frames
    for k, name in enumerate(keys):
        r, c = divmod(k, 2)
        grid[r * (H + 20):r * (H + 20) + H, c * (W + 20):c * (W + 20) + W] = stills[name]
    Image.fromarray(grid).save(OUT / "world-didnt-wait.static.png", optimize=False)
    write_text_alternatives(acc)
    sc.plt.close(sc.fig)


def write_text_alternatives(acc):
    def ts(x):
        return f"00:{x:06.3f}"
    lines = ["WEBVTT", ""]
    for n, (a, b, text) in enumerate(CAPTIONS, 1):
        lines += [str(n), f"{ts(a)} --> {ts(b)}", text, f"{LABEL}: {SUB}.", ""]
    (OUT / "world-didnt-wait.vtt").write_text("\n".join(lines))
    T = {k: f"{round(v):+d}".replace("-", "−") for k, v in acc["net_torque_mNm"].items()}
    (OUT / "world-didnt-wait.txt").write_text(
        f"{LABEL} ({SUB}).\n\n"
        "A joint turns counter-clockwise, seen from above. A translucent ghost link, the controller's reference, "
        "leads it; an arc marks the angle between them. Then four control updates are missed: the ghost stops, "
        "but the joint keeps turning on the last torque, so the arc shrinks; a thin outer arc, labeled before, keeps "
        "the angle the joint had at the last update before the interruption. At resumption the scene splits into "
        "two identical copies. Sample-driven (blue) advances its ghost by one ordinary step, leaving a shorter arc "
        "than before the interruption. Time-driven (orange) jumps its ghost to the present, restoring the arc. "
        f"The net commanded torque goes from {T['599ms']} to {T['604ms_sample']} mN·m for "
        f"sample-driven, reversing direction, and from {T['599ms']} to {T['604ms_time']} mN·m "
        "for time-driven.\n")


if __name__ == "__main__":
    render_all()
