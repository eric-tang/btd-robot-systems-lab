"""EXPLORATORY (not unit-tested): Executed cycles (V1) without a kernel sleep (V2) before them: count and check that no timer was armed
between the previous read() entry and this one.

    PYTHONPATH=analysis/src python sleepless.py <raw run dir>...
"""
import gzip, sys, numpy as np
from pathlib import Path
from study001_analysis.records import load_probe_records
from study001_analysis.trace import parse_trace_report, join_cycles
for d in map(Path, sys.argv[1:]):
    info = dict(l.split('=', 1) for l in (d/'probe-info.txt').read_text().splitlines() if '=' in l)
    rec = load_probe_records(d/'probe-records.bin'); re_ = rec['read_enter_ns']
    with gzip.open(d/'trace-report.txt.gz', 'rt') as f:
        tr = parse_trace_report(f, int(info['loop_tid']))
    cyc = join_cycles(tr, re_)
    joined = np.isin(re_, cyc.read_enter[~np.isnan(cyc.read_enter)].astype(np.int64))
    arm = np.sort(tr.sleep_arm)
    span = (re_ > arm[0]) & (re_ < arm[-1])
    un = np.where(span & ~joined)[0]
    no_arm = [i for i in un if np.searchsorted(arm, re_[i]) == np.searchsorted(arm, re_[i-1])]
    gaps = [(re_[i] - rec['write_exit_ns'][i-1]) / 1e3 for i in un]
    print(f"{d.name}: unjoined in span {len(un)}, of which no timer armed since previous read {len(no_arm)}; "
          f"gap after previous write {min(gaps):.0f}-{max(gaps):.0f} us", flush=True)
