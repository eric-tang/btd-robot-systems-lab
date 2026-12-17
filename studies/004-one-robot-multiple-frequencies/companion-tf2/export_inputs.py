"""Export the SO-101 camera chain for the tf2 companion (runs in the formal environment, with MuJoCo).

    ../.venv/bin/python export_inputs.py          # from companion-tf2/; writes inputs/chain.json

The companion itself runs in a ROS 2 environment without MuJoCo. It needs the fixed parts of the
base-to-wrist-camera chain, the nominal locks, the plane and, for scoring only, the mark. Every
joint on the chain is a hinge about its body's local z axis at the body origin (checked here), so
each edge is a constant translation and a rotation body_quat * Rz(q).

Fixtures: MuJoCo's camera pose at a few joint configurations (nominal locks), which the
companion's tests compare with the chain composed in numpy and through tf2.
"""
import json
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent)]

import scene  # noqa: E402

CHAIN = ["base", "shoulder", "upper_arm", "lower_arm", "wrist", "gripper", "camera_mount"]


def main():
    m = scene.build_model()
    kin = scene.Kinematics(m)
    edges = []
    for parent, child in zip(CHAIN[:-1], CHAIN[1:]):
        b = m.body(child).id
        assert m.body(m.body_parentid[b]).name == parent, (parent, child)
        joints = [j for j in range(m.njnt) if m.jnt_bodyid[j] == b]
        e = {"parent": parent, "child": child, "pos": m.body_pos[b].tolist(), "quat_wxyz": m.body_quat[b].tolist()}
        if joints:
            (j,) = joints
            assert m.jnt_type[j] == 3 and np.allclose(m.jnt_pos[j], 0) and np.allclose(m.jnt_axis[j], [0, 0, 1])
            name = m.joint(j).name
            e["joint"] = name
            if name in scene.LOCK:
                e["lock"] = scene.LOCK[name]
            else:
                e["active_index"] = scene.ACTIVE.index(name)
        edges.append(e)
    c = m.camera(scene.CAMERA).id
    assert m.body(m.cam_bodyid[c]).name == CHAIN[-1] and m.cam_mode[c] == 0
    cam = {"parent": CHAIN[-1], "child": "wrist_cam", "pos": m.cam_pos[c].tolist(), "quat_wxyz": m.cam_quat[c].tolist(),
           "convention": "MuJoCo camera: x right, y up, looking along -z (not the ROS optical frame)"}
    rng = np.random.default_rng(4)
    lo, hi = m.jnt_range[scene.ACTIVE_IDX].T
    fixtures = []
    for qa in [np.zeros(3), *(lo + (hi - lo) * rng.random(3) for _ in range(5))]:
        p, R = kin.camera(scene.full_q(qa))
        fixtures.append({"q_active": qa.tolist(), "cam_pos": p.tolist(), "cam_R": R.tolist()})
    out = {"label": "derived from the pinned Menagerie SO-101 (3abca2e) by export_inputs.py; synthetic study inputs",
           "active_joints": list(scene.ACTIVE), "edges": edges, "camera": cam,
           "plane": {"point": scene.PLANE_POINT.tolist(), "normal": scene.PLANE_NORMAL.tolist()},
           "mark_for_scoring_only": scene.MARK_POS.tolist(), "fixtures_mujoco_camera": fixtures}
    (HERE / "inputs").mkdir(exist_ok=True)
    (HERE / "inputs" / "chain.json").write_text(json.dumps(out, indent=1) + "\n")
    print("wrote inputs/chain.json")


if __name__ == "__main__":
    main()
