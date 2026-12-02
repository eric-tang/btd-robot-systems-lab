"""Tests for the conversion part of export_diagnostics.py; ROS message objects are stood in for."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import export_diagnostics as ed  # noqa: E402


def status(level, name="controller_manager: Controller Manager Activity", message="ok", values=()):
    return NS(level=level, name=name, message=message, values=[NS(key=k, value=v) for k, v in values])


def array(sec, nanosec, *statuses):
    return NS(header=NS(stamp=NS(sec=sec, nanosec=nanosec)), status=list(statuses))


def test_status_level_from_bytes_as_rclpy_returns_it():
    assert ed.status_dict(status(b"\x02"))["level"] == 2


def test_status_level_from_int():
    assert ed.status_dict(status(1))["level"] == 1


def test_status_keeps_name_message_and_key_values():
    d = ed.status_dict(status(b"\x00", name="n", message="m",
                              values=[("update_rate", "1000"), ("periodicity.average", "1000.01")]))
    assert d == {"name": "n", "level": 0, "message": "m",
                 "values": {"update_rate": "1000", "periodicity.average": "1000.01"}}


def test_record_carries_receive_time_and_header_stamp_in_ns():
    rec = ed.record(1_795_761_794_000_000_123, array(1_795_761_793, 430_786_134, status(b"\x00")))
    assert rec["recv_real_ns"] == 1_795_761_794_000_000_123
    assert rec["stamp_real_ns"] == 1_795_761_793_430_786_134
    assert len(rec["status"]) == 1
    json.dumps(rec)  # serialisable
