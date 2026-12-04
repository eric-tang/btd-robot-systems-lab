"""Explanatory clips (amendment A6): the values they show match the intent entry (EVIDENCE.md, section 7) and posthoc/torque_terms.json."""
from video.clips import check_acceptance


def test_clip_values_match_the_intent_entry_and_the_posthoc_json():
    out = check_acceptance(write=False)   # asserts internally; renders nothing
    assert abs(out["sample"]["lag_at_resumption_ms"] - 4) < 1e-9
