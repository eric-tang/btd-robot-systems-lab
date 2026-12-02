#!/usr/bin/env python3
"""Export the /diagnostics bag of one run as JSON lines (view V3, protocol.md §4).

Runs on the test machine after the run, with ROS sourced (needs rosbag2_py). The bag stays as
the raw record; this file only makes it readable without ROS.

    python3 export_diagnostics.py <run dir>/v3-bag <run dir>/v3-diagnostics.jsonl

One line per DiagnosticArray: the bag's receive time and the header stamp (both wall clock, ns),
and every status with its level (0 OK, 1 WARN, 2 ERROR, 3 STALE), name, message and key-values.
"""
import json
import sys


def status_dict(s):
    level = s.level[0] if isinstance(s.level, (bytes, bytearray)) else int(s.level)
    return {"name": s.name, "level": level, "message": s.message,
            "values": {kv.key: kv.value for kv in s.values}}


def record(recv_real_ns, msg):
    stamp = msg.header.stamp
    return {"recv_real_ns": int(recv_real_ns), "stamp_real_ns": stamp.sec * 1_000_000_000 + stamp.nanosec,
            "status": [status_dict(s) for s in msg.status]}


def main(argv=None):
    bag, out = (sys.argv[1:] if argv is None else argv)
    import rosbag2_py
    from diagnostic_msgs.msg import DiagnosticArray
    from rclpy.serialization import deserialize_message

    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=bag, storage_id="mcap"),
                rosbag2_py.ConverterOptions("cdr", "cdr"))
    n = 0
    with open(out, "w") as f:
        while reader.has_next():
            topic, data, t = reader.read_next()
            if topic == "/diagnostics":
                f.write(json.dumps(record(t, deserialize_message(data, DiagnosticArray))) + "\n")
                n += 1
    print(f"{n} diagnostics messages -> {out}")
    return 0 if n else 1


if __name__ == "__main__":
    sys.exit(main())
