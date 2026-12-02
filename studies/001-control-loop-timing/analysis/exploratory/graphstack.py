"""EXPLORATORY, not unit-tested: kworker call stack on the loop CPU at each stall's wakeup and switch-in.

Usage: python exploratory/graphstack.py <run dir traced with s001-trace-g> <stalls.json from study001_analysis.stalls>
Output summarized in EVIDENCE.md, section 1 ("The traced chain")."""
import gzip, json, re, sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[1] / 'src'))
from study001_analysis.stalls import parse_line
run, stalls_json = sys.argv[1], sys.argv[2]
st = list(json.load(open(stalls_json))['runs'].values())[0]['stalls']
eps = [(s['t'], s['t'] + s['wait_us'] / 1e6, s['cpu']) for s in st]
ENTRY = re.compile(r'\|\s*(\S+)\(\) \{$')
LEAF = re.compile(r'([\d.]+) us\s+\|\s*(\S+)\(\);$')
EXIT = re.compile(r'([\d.]+) us\s+\|\s*\}')
stack = {}   # cpu -> list of [name, start]
snap = {}    # episode idx -> dict
last_leaf = {}
want = {i: e for i, e in enumerate(eps)}
with gzip.open(run + '/trace-report.txt.gz', 'rt', errors='replace') as f:
    for line in f:
        if 'funcgraph' not in line and 'sched_switch' not in line and 'sched_wakeup' not in line:
            continue
        e = parse_line(line)
        if e is None:
            continue
        for i, (tw, ts, cpu) in want.items():
            if e.cpu == cpu:
                d = snap.setdefault(i, {})
                if 'at_wakeup' not in d and e.ts >= tw:
                    d['at_wakeup'] = [n for n, _ in stack.get(cpu, [])]
                    d['leaf_before_wakeup'] = last_leaf.get(cpu)
                if 'at_switch' not in d and e.ts >= ts - 1e-7:
                    d['at_switch'] = [(n, round((ts - t0) * 1e6)) for n, t0 in stack.get(cpu, [])]
                    d['leaf_before_switch'] = last_leaf.get(cpu)
        s = stack.setdefault(e.cpu, [])
        if e.event == 'funcgraph_entry':
            m = ENTRY.search(e.rest)
            if m:
                s.append([m.group(1), e.ts])
            else:
                m = LEAF.search(e.rest)
                if m:
                    last_leaf[e.cpu] = (m.group(2), float(m.group(1)), round(e.ts, 6))
        elif e.event == 'funcgraph_exit':
            if s:
                n, t0 = s.pop()
                m = EXIT.search(e.rest)
                last_leaf[e.cpu] = (n + ' (exit)', float(m.group(1)) if m else None, round(e.ts, 6))
for i, (tw, ts, cpu) in want.items():
    d = snap.get(i, {})
    print(f'--- episode wait {round((ts-tw)*1e6)} us on cpu {cpu} at {tw:.6f}')
    print('  stack at wakeup :', ' > '.join(d.get('at_wakeup', [])))
    print('  leaf before wake:', d.get('leaf_before_wakeup'))
    print('  stack at switch (fn, us open):', ' > '.join(f'{n}[{u}]' for n, u in d.get('at_switch', [])))
    print('  leaf before switch:', d.get('leaf_before_switch'))
