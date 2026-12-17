"""The SO-101 scene: the upstream Menagerie model, unchanged on disk, with local changes made here.

Local changes (all in build_model, nothing else):
  1. physics step 1 ms (upstream 5 ms);
  2. a table: a plane at z = 0 that the arm can collide with;
  3. one stationary mark on the table plane (visual only, no collision);
  4. a light and a fixed overview camera for the one rendered view.
The arm, its joints, actuators, gains, ranges and the wrist camera are as published.

Joints: shoulder_lift, elbow_flex and wrist_flex are active. shoulder_pan, wrist_roll and the
gripper are locked: their position actuators hold the LOCK values for the whole run (the
inner servo of each is unchanged). The wrist-roll lock turns the wrist camera's optical axis
into the arm's vertical plane, so the planar motion keeps the mark in view.
"""
import pathlib

import mujoco
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
MODEL_XML = HERE / "third_party" / "robotstudio_so101" / "so101.xml"

TIMESTEP = 0.001
ACTIVE = ("shoulder_lift", "elbow_flex", "wrist_flex")
# The wrist-roll value puts the wrist camera's optical axis in the x-z plane at every
# active-joint configuration (root found in feasibility, |look_y| < 1e-7).
LOCK = {"shoulder_pan": 0.0, "wrist_roll": -1.5323062, "gripper": 0.0}
JOINT_ORDER = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper")
ACTIVE_IDX = np.array([JOINT_ORDER.index(n) for n in ACTIVE])
LOCKED_IDX = np.array([JOINT_ORDER.index(n) for n in LOCK])
MARK_POS = np.array([0.30, 0.0, 0.0])        # on the table plane z = 0
PLANE_POINT = np.array([0.0, 0.0, 0.0])      # the known plane (the estimator knows this, not the mark)
PLANE_NORMAL = np.array([0.0, 0.0, 1.0])
# Ideal pinhole for the wrist camera: the model's fovy (61 degrees) and a 4:3 image.
IMAGE_W, IMAGE_H = 640, 480
TOOL_SITE = "gripperframe"
CAMERA = "wrist_cam"


def build_model():
    spec = mujoco.MjSpec.from_file(str(MODEL_XML))
    spec.option.timestep = TIMESTEP
    wb = spec.worldbody
    wb.add_light(pos=[0.2, 0.0, 1.5], dir=[0, 0, -1], diffuse=[0.7, 0.7, 0.7])
    wb.add_geom(name="table", type=mujoco.mjtGeom.mjGEOM_PLANE, size=[1, 1, 0.01],
                rgba=[0.75, 0.75, 0.72, 1])
    wb.add_geom(name="mark", type=mujoco.mjtGeom.mjGEOM_CYLINDER, size=[0.006, 0.0005, 0],
                pos=MARK_POS.tolist(), rgba=[0.85, 0.1, 0.1, 1], contype=0, conaffinity=0)
    wb.add_camera(name="overview", pos=[0.17, -0.80, 0.40], xyaxes=[1, 0, 0, 0, 0.45, 0.89])
    model = spec.compile()
    assert tuple(model.joint(i).name for i in range(model.njnt)) == JOINT_ORDER
    assert tuple(model.actuator(i).name for i in range(model.nu)) == JOINT_ORDER
    return model


def full_q(q_active):
    """Active joint values (..., 3) -> all six joints, locked joints at their LOCK values."""
    q_active = np.asarray(q_active, float)
    q = np.empty(q_active.shape[:-1] + (6,))
    q[..., ACTIVE_IDX] = q_active
    for name, v in LOCK.items():
        q[..., JOINT_ORDER.index(name)] = v
    return q


class Kinematics:
    """Forward kinematics with MuJoCo on a private MjData (no dynamics, no contact)."""

    def __init__(self, model):
        self.m = model
        self.d = mujoco.MjData(model)
        self.site = model.site(TOOL_SITE).id
        self.cam = model.camera(CAMERA).id

    def _set(self, q6):
        self.d.qpos[:] = q6
        mujoco.mj_kinematics(self.m, self.d)
        mujoco.mj_comPos(self.m, self.d)
        mujoco.mj_camlight(self.m, self.d)   # camera poses are not set by mj_kinematics

    def tool(self, q6):
        self._set(q6)
        return self.d.site_xpos[self.site].copy(), self.d.site_xmat[self.site].reshape(3, 3).copy()

    def camera(self, q6):
        """Camera centre and rotation (columns: camera x, y, z; it looks along -z)."""
        self._set(q6)
        return self.d.cam_xpos[self.cam].copy(), self.d.cam_xmat[self.cam].reshape(3, 3).copy()


def bearing(cam_pos, cam_R, point):
    """Unit direction to a world point, in the camera frame (x right, y up, looking along -z)."""
    v = cam_R.T @ (np.asarray(point) - cam_pos)
    return v / np.linalg.norm(v)


def in_fov(b, fovy_deg):
    """The bearing projects inside the 4:3 image."""
    if b[2] >= 0:
        return False
    ty = np.tan(np.radians(fovy_deg) / 2)
    tx = ty * IMAGE_W / IMAGE_H
    return abs(b[0] / -b[2]) <= tx and abs(b[1] / -b[2]) <= ty


def pixel(b, fovy_deg):
    """Ideal pixel coordinates of a bearing (diagnostic only)."""
    f = (IMAGE_H / 2) / np.tan(np.radians(fovy_deg) / 2)
    return IMAGE_W / 2 + f * b[0] / -b[2], IMAGE_H / 2 - f * b[1] / -b[2]


def intersect_plane(cam_pos, cam_R, b, point=PLANE_POINT, normal=PLANE_NORMAL):
    """Intersect the ray from the camera centre along bearing b with the known plane."""
    ray = cam_R @ b
    denom = ray @ normal
    if abs(denom) < 1e-12:
        return None
    s = ((point - cam_pos) @ normal) / denom
    return None if s <= 0 else cam_pos + s * ray


def occluded(model, data, cam_pos, point, exclude_body=-1):
    """True if any geom other than the mark lies on the segment from the camera to the point.

    Uses mj_ray on the given data's current kinematics (groups 0-3: visual and collision)."""
    vec = np.asarray(point) - cam_pos
    dist = np.linalg.norm(vec)
    geomid = np.zeros(1, np.int32)
    groups = np.array([1, 1, 1, 1, 0, 0], np.uint8)
    mark = model.geom("mark").id
    table = model.geom("table").id
    # Start a little in front of the lens so the camera's own housing does not count.
    start = cam_pos + vec / dist * 1e-3
    hit = mujoco.mj_ray(model, data, start, vec / dist, groups, 1, exclude_body, geomid)
    if hit < 0:
        return False
    return geomid[0] not in (mark, table) and hit < dist - 2e-3
