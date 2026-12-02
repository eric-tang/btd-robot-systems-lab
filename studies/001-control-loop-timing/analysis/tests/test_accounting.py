"""Cycle accounting (amendment A1): cycles that ran without a kernel sleep. Synthetic data only."""
import numpy as np
import pytest

from study001_analysis.accounting import account, derived, table

T = 1_000_000


def build(slots, extra=(), armed_extra=(), late=(), unjoined=()):
    """A synthetic run. `slots`: grid index of each sleep. `extra`: grid index of a cycle that ran
    without sleeping (inserted after the sleep before it). `armed_extra`: like extra, but a timer
    was armed before it. `late`: grid indices whose cycle completes after its deadline (1.2 ms after the slot), or a
    dict slot -> completion offset in ns.
    `unjoined`: positions (in `slots`) of sleeps whose cycle is not joined.

    Returns the arguments of `account`: n, rec_index, read_enter, write_exit, arm, r0.
    """
    r0 = 10 * T
    cycles = sorted([(s, "sleep") for s in slots] + [(s, "extra") for s in extra]
                    + [(s, "armed") for s in armed_extra])
    read_enter, write_exit, arm, rec_index = [], [], [], {}
    for i, (s, kind) in enumerate(cycles):
        start = r0 + s * T + 50_000
        if kind in ("sleep", "armed"):
            arm.append(start - 300_000)
        read_enter.append(start)
        offset = late.get(s, 400_000) if isinstance(late, dict) else (1_200_000 if s in late else 400_000)
        write_exit.append(r0 + s * T + offset)
        if kind == "sleep":
            rec_index[s] = i
    n = np.array(slots)
    idx = np.array([-1 if k in unjoined else rec_index[s] for k, s in enumerate(slots)])
    return n, idx, np.array(read_enter), np.array(write_exit), np.array(sorted(arm)), r0


def test_no_extra_cycles_means_drops_are_skips():
    a = account(*build([0, 1, 2, 4, 5]), period=T)
    assert a["span_releases"] == 6 and a["sleeps"] == 5 and a["dropped_frozen"] == 1
    assert a["sleepless"] == 0 and a["skipped_inferred"] == 1 and a["executed"] == 5


def test_a_sleepless_cycle_in_a_gap_of_two_has_a_unique_release_and_known_outcome():
    a = account(*build([0, 1, 3, 4], extra=[2]), period=T)
    assert a["dropped_frozen"] == 1
    assert a["sleepless"] == 1 and a["skipped_inferred"] == 0 and a["executed"] == 5
    assert a["sleepless_known"] == 1 and a["sleepless_missed"] == 0


def test_a_late_sleepless_cycle_is_a_miss():
    a = account(*build([0, 1, 3, 4], extra=[2], late=[2]), period=T)
    assert a["sleepless_known"] == 1 and a["sleepless_missed"] == 1


def test_consecutive_sleepless_cycles_each_get_their_slot():
    a = account(*build([0, 3, 4], extra=[1, 2], late=[2]), period=T)
    assert a["sleepless"] == 2 and a["sleepless_known"] == 2 and a["sleepless_missed"] == 1
    assert a["skipped_inferred"] == 0


def test_with_a_skip_nearby_an_early_finish_meets_every_candidate_deadline():
    # Gap of 3 around one extra cycle: its release is slot 2 or 3, its deadline t(3) or t(4).
    # It finished at t(2) + 0.4 ms, before either: met, whatever its release was.
    a = account(*build([0, 1, 4], extra=[2]), period=T)
    assert a["sleepless"] == 1 and a["sleepless_known"] == 1 and a["sleepless_missed"] == 0
    assert a["skipped_inferred"] == 1 and a["dropped_frozen"] == 2


def test_a_finish_between_the_candidate_deadlines_stays_unknown():
    a = account(*build([0, 1, 4], extra=[2], late={2: 1_200_000}), period=T)
    assert a["sleepless"] == 1 and a["sleepless_known"] == 0


def test_a_finish_after_the_latest_candidate_deadline_is_a_known_miss():
    # Two extra cycles in a gap of 5: the first one's release is slot 1, 2 or 3, so its deadline
    # is at most t(4). It finished at t(1) + 3.2 ms = t(4.2): missed for any release.
    # (Not physically consistent with the next read; the function does not need it to be.)
    a = account(*build([0, 5], extra=[1, 2], late={1: 3_200_000}), period=T)
    assert a["sleepless"] == 2 and a["sleepless_known"] == 2 and a["sleepless_missed"] == 1


def test_more_extra_cycles_than_grid_slots_is_reported_as_a_conflict():
    a = account(*build([0, 2], extra=[1, 1.5]), period=T)
    assert a["slot_conflicts"] == 2 and a["sleepless_known"] == 0


def test_an_extra_cycle_with_a_timer_armed_before_it_is_not_sleepless():
    a = account(*build([0, 1, 3], armed_extra=[2]), period=T)
    assert a["sleepless"] == 0 and a["extra_with_timer"] == 1
    assert a["executed"] == 4 and a["skipped_inferred"] == 0


def test_the_cycle_of_an_unjoined_sleep_is_not_counted_as_sleepless():
    a = account(*build([0, 1, 2, 3], unjoined=[2]), period=T)
    assert a["sleepless"] == 0 and a["extra_with_timer"] == 0 and a["executed"] == 4


def test_a_sleepless_cycle_next_to_an_unjoined_sleep_is_counted_but_unknown():
    a = account(*build([0, 1, 2, 4], extra=[3], unjoined=[2]), period=T)
    assert a["sleepless"] == 1 and a["sleepless_known"] == 0


def test_cycles_outside_the_first_and_last_joined_sleep_are_not_counted():
    n, idx, re_, we, arm, r0 = build([1, 2, 3], extra=[0, 4])
    # The extra cycles sit before the first and after the last sleep: boundary, not in the span.
    a = account(n, idx, re_, we, arm, r0, period=T)
    assert a["sleepless"] == 0


def test_identity_executed_plus_skipped_is_the_span():
    a = account(*build([0, 2, 3, 6, 7], extra=[1, 4]), period=T)
    assert a["executed"] + a["skipped_inferred"] == a["span_releases"]


def test_records_out_of_order_are_refused():
    n, idx, re_, we, arm, r0 = build([0, 1, 2])
    with pytest.raises(ValueError):
        account(n, idx, re_[::-1].copy(), we, arm, r0, period=T)


def _row(run_id, sleepless, **kw):
    r = {"run_id": run_id, "grid_ok": True, "misses_frozen": 10, "unknown_frozen": 1,
         "span_releases": 1000, "sleeps": 990, "dropped_frozen": 10, "sleepless": sleepless,
         "extra_with_timer": 0, "executed": 990 + sleepless, "skipped_inferred": 10 - sleepless,
         "sleepless_known": 0, "sleepless_missed": 0, "slot_conflicts": 0, **kw}
    return {**r, **derived(r)}


def test_derived_adds_unresolved_sleepless_cycles_to_the_unknowns():
    r = _row("x", 3, sleepless_known=1)
    assert r["outcomes_known_a1"] == 990 and r["unknown_a1"] == 3
    assert r["miss_fraction_known_a1"] == 10 / 990
    assert r["miss_fraction_if_unknown_missed_a1"] == 13 / 993


def test_table_lists_only_runs_with_sleepless_cycles():
    md = table([_row("e02-r2-x", 18), _row("e01-r1-x", 0)])
    assert "e02-r2-x" in md and "e01-r1-x" not in md
    assert md.startswith("| Run |")


def test_table_marks_runs_whose_grid_failed_as_unusable():
    md = table([_row("e02-r1-x", 76, grid_ok=False), _row("e02-r2-x", 18)])
    head, _, r1, r2 = md.strip().splitlines()
    col = head.split(" | ").index("Usable")
    assert r1.split(" | ")[col] == "no" and r2.split(" | ")[col] == "yes"
