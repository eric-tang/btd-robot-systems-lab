# study001_analysis

Metrics for Study 001, as defined in `../protocol.md` §1 and §5: release-grid reconstruction, release lag and its split, start intervals, misses, dropped releases, stage durations, per-run and across-run summaries, CCDF data.

Conventions: times are float64 nanoseconds from an arbitrary run origin; NaN marks missing data. Percentiles are observed values (empirical inverse CDF). Every test input is synthetic.

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[test]'
.venv/bin/python -m pytest -q tests ../harness/tests
```
