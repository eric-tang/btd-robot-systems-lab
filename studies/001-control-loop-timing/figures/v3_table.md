V3 (ros2_control's statistics, read cycle) next to the measurement; median over usable runs. V3 accumulates from node start, warmup included; the measurement covers the window only. Measured rate mean = mean of the per-cycle rate 1/interval between consecutive starts, the same statistic ros2_control reports; measured cycles per second = 1 / mean interval, the rate the loop actually ran at. Misses are n/a for untraced runs (no kernel trace, so no deadline outcome). Runs flagged = runs where the controller manager's diagnostics reached WARN or above.

| Case | Runs | V3 rate mean (Hz) | Measured rate mean (Hz) | Measured cycles per second (Hz) | V3 rate min (Hz) | Measured rate min (Hz) | V3 rate max (Hz) | Measured rate max (Hz) | V3 read mean (µs) | Measured read mean (µs) | V3 read max (µs) | Measured read max (µs) | Misses (median) | Runs with misses | Runs flagged by diagnostics |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| e00 | 5 | 1000.0 | 1000.0 | 1000.0 | 651.6 | 650.8 | 1295.5 | 1295.9 | 300.3 | 300.2 | 440.3 | 409.3 | 0 | 2 | 0 |
| e01 | 5 | 1000.0 | 1000.0 | 1000.0 | 712.8 | 712.4 | 1483.3 | 1484.9 | 0.7 | 0.6 | 53.6 | 14.6 | 0 | 0 | 2 |
| e02 | 3 | 1011.9 | 1012.1 | 973.2 | 98.8 | 98.8 | 11953.0 | 11989.1 | 1.5 | 1.4 | 675.8 | 261.0 | 9369 | 3 | 3 |
| e03a | 5 | 1000.0 | 1000.0 | 999.9 | 216.4 | 216.4 | 2324.3 | 2324.3 | 1.0 | 0.8 | 56.5 | 9.7 | 24 | 5 | 5 |
| e03b | 5 | 1000.0 | 1000.0 | 1000.0 | 912.5 | 909.2 | 1093.1 | 1093.0 | 1.8 | 1.6 | 85.6 | 30.3 | 0 | 2 | 2 |
| e04d500 | 5 | 1000.0 | 1000.0 | 1000.0 | 496.6 | 496.5 | 1173.7 | 1175.0 | 500.3 | 500.2 | 1007.2 | 958.1 | 4 | 3 | 3 |
| e04d900 | 5 | 999.8 | 999.8 | 999.6 | 329.6 | 329.4 | 1045.0 | 1045.0 | 900.2 | 900.2 | 2187.8 | 2187.4 | 167 | 5 | 5 |
| e04d1500 | 5 | 500.0 | 500.0 | 500.0 | 330.1 | 329.9 | 537.5 | 537.9 | 1500.6 | 1500.4 | 2013.8 | 2013.7 | 299999 | 5 | 5 |
| o1 | 5 | 1000.0 | 1000.0 | 1000.0 | 836.9 | 891.3 | 1235.8 | 1132.5 | 1.1 | 0.9 | 60.0 | 14.2 | n/a | n/a | 2 |
