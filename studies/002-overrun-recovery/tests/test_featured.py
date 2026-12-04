"""Featured animation (amendment A8): render-only geometry, one uniform angle mapping, values from the logs."""
import hashlib
import json
from pathlib import Path

import mujoco
import numpy as np

from experiment import MODEL, Params, load_model
from video.featured import K, Q0, build_model, check_acceptance, display_angle, load_runs, set_pose

STUDY = Path(__file__).resolve().parent.parent


def test_building_the_featured_model_leaves_physics_untouched_and_never_collides():
    before = load_model(Params())
    m = build_model()
    after = load_model(Params())
    assert after.ngeom == 0 and after.nbody == before.nbody
    assert np.array_equal(before.body_inertia, after.body_inertia) and np.array_equal(before.dof_damping, after.dof_damping)
    assert np.all(m.geom_contype == 0) and np.all(m.geom_conaffinity == 0)
    frozen = json.loads((STUDY / "results" / "config.json").read_text())["model_sha256"]
    assert hashlib.sha256(MODEL.read_bytes()).hexdigest() == frozen


def test_link_and_ghost_point_along_the_uniform_mapping_of_their_logged_angles():
    m = build_model()
    d = mujoco.MjData(m)
    q, qref, phi0 = 0.41, 0.4981, 1.2
    set_pose(m, d, display_angle(q, phi0), display_angle(qref, phi0))
    for body, theta in (("solid", q), ("ghost", qref)):
        x_axis = d.body(body).xmat.reshape(3, 3)[:, 0]
        assert np.isclose(np.arctan2(x_axis[1], x_axis[0]), phi0 + K * (theta - Q0), atol=1e-12)


def test_featured_values_match_the_intent_entry():
    out = check_acceptance(load_runs(), write=False)   # asserts internally
    assert out["mapping"] == {"K": 12.0, "Q0_rad": 0.5, "time_scale": 1000}
