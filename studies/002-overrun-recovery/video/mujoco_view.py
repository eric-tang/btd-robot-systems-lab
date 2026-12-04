"""MuJoCo view for the replay video. NOT EVIDENCE, and never used for simulation.

- render_model(): a render-only model compiled from model.xml plus display geometry. Four coaxial arms
  (plan, baseline, sample-driven, time-driven), each on its own hinge, so one frame can show all four
  logged angles. The physics model (model.xml, loaded by experiment.load_model) is not modified, and this
  model is only ever put through forward kinematics (mj_forward), never mj_step.
- Renderer: GPU offscreen rendering through an EGL context on the default display. MuJoCo's own EGL
  backend (MUJOCO_GL=egl) needs EGL device enumeration, which returns no devices on the rendering
  machine; the default display works, so the context is created here instead.
"""
import ctypes

import mujoco
import numpy as np

from experiment import MODEL

LINK = 0.1                                   # m, display length of each arm
ARMS = ("plan", "baseline", "sample", "time")
# name: (rgba, capsule radius, height of the arm above the floor). Stacked 1.5 mm apart on one shaft. Seen
# from the main camera's 72 degree tilt, the stacking shifts each arm by about 0.5 mm on screen; the
# magnifier looks straight down (orthographic), so it shows no such shift.
STYLE = {
    "baseline": ((0.61, 0.61, 0.61, 0.40), 0.0045, 0.0120),
    "sample": ((0.145, 0.49, 0.88, 1.0), 0.0020, 0.0135),
    "time": ((0.957, 0.447, 0.188, 1.0), 0.0020, 0.0150),
    "plan": ((0.25, 0.25, 0.25, 0.55), 0.0009, 0.0165),
}
GROUP_ARM, GROUP_SCENE, GROUP_TIP, GROUP_BACKDROP = 0, 1, 2, 3   # the magnifier shows only tips and backdrop


def render_model(style=None, tips=True):
    """style: {name: (rgba, radius, height[, geom group])}; default STYLE (four arms, group 0)."""
    style = STYLE if style is None else style
    spec = mujoco.MjSpec.from_file(str(MODEL))
    spec.stat.extent = 0.3
    spec.visual.map.znear = 0.01
    spec.visual.global_.offwidth, spec.visual.global_.offheight = 1024, 1024
    spec.visual.headlight.ambient = [0.45, 0.45, 0.45]
    spec.visual.headlight.diffuse = [0.35, 0.35, 0.35]
    spec.visual.rgba.haze = [1, 1, 1, 1]
    nocollide = {"contype": 0, "conaffinity": 0}
    w = spec.worldbody
    w.add_light(pos=[0.05, -0.05, 0.6], dir=[0, 0.05, -1], diffuse=[0.5, 0.5, 0.5], castshadow=True)
    w.add_geom(type=mujoco.mjtGeom.mjGEOM_PLANE, size=[0, 0, 0.01], rgba=[0.9, 0.9, 0.9, 1],
               group=GROUP_SCENE, **nocollide)
    w.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.3, 0.3, 0.0002], pos=[0, 0, 0.0003], rgba=[0.93, 0.93, 0.93, 1],
               group=GROUP_BACKDROP, **nocollide)
    w.add_geom(type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[0.012, 0.003, 0], pos=[0, 0, 0.003],
               rgba=[0.2, 0.2, 0.2, 1], group=GROUP_SCENE, **nocollide)
    w.add_geom(type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[0.0035, 0.0095, 0], pos=[0, 0, 0.0095],
               rgba=[0.35, 0.35, 0.35, 1], group=GROUP_SCENE, **nocollide)
    for a in (0.0, 1.0):  # scale ticks on the floor, beyond the arm tips, at the move's start and end angles
        c, s = np.cos(a), np.sin(a)
        w.add_geom(type=mujoco.mjtGeom.mjGEOM_CAPSULE, size=[0.0008, 0, 0], group=GROUP_SCENE,
                   fromto=[0.108 * c, 0.108 * s, 0.0005, 0.122 * c, 0.122 * s, 0.0005], rgba=[0.35, 0.35, 0.35, 1],
                   **nocollide)
    for name, st in style.items():
        rgba, r, z = st[:3]
        group = st[3] if len(st) > 3 else GROUP_ARM
        b = w.add_body(name=f"{name}_arm", pos=[0, 0, z])
        b.explicitinertial = True             # render-only body; inertia irrelevant but must be valid
        b.mass, b.inertia = 1.0, [0.01, 0.01, 0.01]
        b.add_joint(name=f"{name}_hinge", type=mujoco.mjtJoint.mjJNT_HINGE, axis=[0, 0, 1])
        b.add_geom(type=mujoco.mjtGeom.mjGEOM_CAPSULE, size=[r, 0, 0], fromto=[0, 0, 0, LINK, 0, 0], rgba=rgba,
                   group=group, **nocollide)
        b.add_site(name=f"{name}_tip", pos=[LINK, 0, 0], size=[1e-4, 0, 0], group=5)
        if tips and name != "plan":   # fine needle and dot for the magnifier
            fine = 1.6 if name == "baseline" else 1.0
            b.add_geom(type=mujoco.mjtGeom.mjGEOM_CAPSULE, size=[0.000035 * fine, 0, 0], group=GROUP_TIP,
                       fromto=[LINK - 0.004, 0, 0, LINK, 0, 0], rgba=rgba, **nocollide)
            b.add_geom(type=mujoco.mjtGeom.mjGEOM_SPHERE, size=[0.00008 * fine, 0, 0], pos=[LINK, 0, 0],
                       rgba=rgba, group=GROUP_TIP, **nocollide)
    return spec.compile()


def set_angles(m, d, angles):
    for name, q in angles.items():
        d.qpos[m.jnt_qposadr[m.joint(f"{name}_hinge").id]] = q
    mujoco.mj_forward(m, d)


def arm_tip(m, d, name):
    return d.site(f"{name}_tip").xpos.copy()


class Renderer:
    """Offscreen GPU renderer on an EGL context bound to the default display."""

    def __init__(self, m):
        from OpenGL import EGL
        self.m = m
        disp = EGL.eglGetDisplay(EGL.EGL_DEFAULT_DISPLAY)
        if not EGL.eglInitialize(disp, None, None):
            raise RuntimeError("EGL: cannot initialize the default display")
        attrs = (EGL.EGLint * 13)(EGL.EGL_SURFACE_TYPE, EGL.EGL_PBUFFER_BIT, EGL.EGL_RED_SIZE, 8, EGL.EGL_GREEN_SIZE,
                                  8, EGL.EGL_BLUE_SIZE, 8, EGL.EGL_DEPTH_SIZE, 24, EGL.EGL_RENDERABLE_TYPE,
                                  EGL.EGL_OPENGL_BIT, EGL.EGL_NONE)
        cfg, n = EGL.EGLConfig(), EGL.EGLint()
        if not (EGL.eglChooseConfig(disp, attrs, ctypes.byref(cfg), 1, ctypes.byref(n)) and n.value):
            raise RuntimeError("EGL: no suitable config")
        EGL.eglBindAPI(EGL.EGL_OPENGL_API)
        ctx = EGL.eglCreateContext(disp, cfg, EGL.EGL_NO_CONTEXT, None)
        if not EGL.eglMakeCurrent(disp, EGL.EGL_NO_SURFACE, EGL.EGL_NO_SURFACE, ctx):
            raise RuntimeError("EGL: cannot make the context current")
        from OpenGL import GL
        self.gl_renderer = GL.glGetString(GL.GL_RENDERER).decode()
        self.con = mujoco.MjrContext(m, mujoco.mjtFontScale.mjFONTSCALE_100)
        mujoco.mjr_setBuffer(mujoco.mjtFramebuffer.mjFB_OFFSCREEN, self.con)
        self.scn = mujoco.MjvScene(m, 200)

    def render(self, d, cam, groups, w, h, fovy=None, shadows=True, extra=None):
        """RGB image (h, w, 3), top row first. groups: geom groups to show.
        fovy: field-of-view override; for an orthographic camera it is the vertical extent in metres."""
        opt = mujoco.MjvOption()
        opt.geomgroup[:] = [1 if g in groups else 0 for g in range(6)]
        opt.sitegroup[:] = 0
        old = self.m.vis.global_.fovy, self.m.vis.global_.orthographic
        self.m.vis.global_.orthographic = cam.orthographic
        if fovy is not None:
            self.m.vis.global_.fovy = fovy
        mujoco.mjv_updateScene(self.m, d, opt, None, cam, mujoco.mjtCatBit.mjCAT_ALL, self.scn)
        self.scn.flags[mujoco.mjtRndFlag.mjRND_SHADOW] = int(shadows)  # shadow-map texels show at high zoom
        if extra is not None:   # callable(scene): appends display-only geoms, e.g. a band between two points
            extra(self.scn)
        vp = mujoco.MjrRect(0, 0, w, h)
        mujoco.mjr_render(vp, self.scn, self.con)
        self.m.vis.global_.fovy, self.m.vis.global_.orthographic = old
        rgb = np.empty((h, w, 3), np.uint8)
        mujoco.mjr_readPixels(rgb, None, vp, self.con)
        return np.flipud(rgb)


def main_camera():
    cam = mujoco.MjvCamera()
    cam.lookat[:] = (0.052, 0.042, 0.012)
    cam.distance, cam.azimuth, cam.elevation = 0.20, 90.0, -72.0
    return cam


def tip_camera(xy, width_m):
    """Orthographic top-down view centred on xy; width_m is the field of view (vertical extent)."""
    cam = mujoco.MjvCamera()
    cam.orthographic = 1
    cam.lookat[:] = (xy[0], xy[1], 0.015)
    cam.distance, cam.azimuth, cam.elevation = 0.1, 90.0, -89.99
    return cam, width_m


def add_band(scn, p0, p1, width, rgba):
    """Display-only connector (capsule) between two points, appended to the scene."""
    if scn.ngeom >= scn.maxgeom:
        raise RuntimeError("scene full")
    g = scn.geoms[scn.ngeom]
    mujoco.mjv_initGeom(g, mujoco.mjtGeom.mjGEOM_CAPSULE, np.zeros(3), np.zeros(3), np.zeros(9),
                        np.asarray(rgba, np.float32))
    mujoco.mjv_connector(g, mujoco.mjtGeom.mjGEOM_CAPSULE, width, np.asarray(p0, float), np.asarray(p1, float))
    scn.ngeom += 1


def follow_camera(q_center, radius, up_angle):
    """Orthographic top-down camera centred at angle q_center and radius; screen-up points along up_angle."""
    cam = mujoco.MjvCamera()
    cam.orthographic = 1
    cam.lookat[:] = (radius * np.cos(q_center), radius * np.sin(q_center), 0.015)
    cam.distance, cam.azimuth, cam.elevation = 0.1, float(np.degrees(up_angle)), -89.99
    return cam
