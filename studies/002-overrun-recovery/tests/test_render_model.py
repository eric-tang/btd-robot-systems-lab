"""The render-only model used by the MuJoCo video view: it must draw the logged angles and leave physics alone."""
import hashlib
import json
from pathlib import Path

import mujoco
import numpy as np
import pytest

from experiment import MODEL, Params, load_model
from video.mujoco_view import ARMS, LINK, arm_tip, render_model, set_angles

STUDY = Path(__file__).resolve().parent.parent


def test_building_the_render_model_leaves_the_physics_model_untouched():
    before = load_model(Params())
    render_model()
    after = load_model(Params())
    assert after.ngeom == 0 and after.nbody == before.nbody == 2
    for f in ("body_mass", "body_inertia", "dof_damping", "actuator_gear", "opt.timestep"):
        a, b = (eval(f"m.{f}", {"m": m}) for m in (before, after))
        assert np.array_equal(a, b), f
    frozen = json.loads((STUDY / "results" / "config.json").read_text())["model_sha256"]
    assert hashlib.sha256(MODEL.read_bytes()).hexdigest() == frozen


def test_render_geometry_never_collides_and_arms_share_one_vertical_axis():
    m = render_model()
    assert np.all(m.geom_contype == 0) and np.all(m.geom_conaffinity == 0)
    for name in ARMS:
        j = m.joint(f"{name}_hinge")
        assert m.jnt_type[j.id] == mujoco.mjtJoint.mjJNT_HINGE
        assert np.allclose(m.jnt_axis[j.id], [0, 0, 1])
        assert np.allclose(m.body_pos[m.jnt_bodyid[j.id]][:2], 0)


@pytest.mark.parametrize("angles", [(0.0, 0.3, 0.6, 1.0), (0.5, 0.5 - 7.37e-3, 0.5, 0.5 + 1e-6)])
def test_each_arm_tip_is_where_its_logged_angle_puts_it(angles):
    m = render_model()
    d = mujoco.MjData(m)
    set_angles(m, d, dict(zip(ARMS, angles)))
    for name, q in zip(ARMS, angles):
        x, y = arm_tip(m, d, name)[:2]
        assert x == pytest.approx(LINK * np.cos(q), abs=1e-12)
        assert y == pytest.approx(LINK * np.sin(q), abs=1e-12)
