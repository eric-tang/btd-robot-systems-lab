# Study 001 — How the study was run

This is a record of how we ran the study, on one laptop, written so that you can run it too. It is not a supported procedure for other setups, and it does not promise you will see what we saw.

The study's rigor rests on its method, its own data and its analysis. This repository includes the method, the analysis code, the derived per-run summaries and one sanitized exploratory trace excerpt; the raw captures stay private. Regenerating the analysis from the recorded data was verified before release; from what is published, you can check the summaries, tables and figures and rerun the analysis code on the excerpt, but you cannot regenerate every result. Your machine will differ, and the differences may matter more than anything here. The idle real-time stalls depend on this laptop's GPU, display state, firmware and kernel. On another computer they may not appear at all, or something else may appear instead. That is a result too: if you run it, treat it as your own study and report your conditions with your numbers ("Reporting your results").

Two things can be rerun:
1. **The procedure:** the same experiment on your own machine, giving your own numbers. Expect them to differ (RESULTS.md, "Limits").
2. **The analysis:** the published verdicts, tables and figures, regenerated from the recorded data. This gives byte-identical output.

> **Status, 2026-11-29**
> - **Analysis from the recorded data:** verified. The pinned revision regenerated all 91 outputs byte-for-byte, from a clean checkout on the control station. Tables and figures regenerate byte-identically.
> - **Procedure:** an account of the tested setup, written from the code and from the setup that produced the formal session. A fresh-machine acquisition test was **not performed**. It is not a supported cross-platform tool, and matching results are not promised.
> - **Recorded raw data:** private, and not published. This repository includes the per-run summaries, the analysis code, a checksummed inventory of the raw data, and one sanitized trace excerpt of a stall (`data/excerpts/`).

## What you need
- **Test machine:** an x86-64 computer running Ubuntu 24.04 (noble), with a user account you can log into over SSH.
  - The study's machine ran kernel `7.0.0-44-generic` (HWE) with `PREEMPT_DYNAMIC` in "lazy" mode, HZ=1000.
  - Another kernel works, but it is a different condition.
- **Control station:** any machine with this repository, `git`, `ssh`, `rsync` and Python 3.10 or later.
  - Code is edited and committed here; the test machine only receives a synced copy.
  - One machine can play both roles, but then your own session runs on the machine being measured.
- **Disk:** a formal session writes about 7.5 GB on the test machine. A traced run is about 230 MB.
- **Time:**
  - the formal matrix takes about 9.5 hours (45 runs of 30 s + 10 min, 60 s gaps);
  - the smoke run below takes about 5 minutes;
  - the analysis of a full session takes about 50 minutes on an ARM control station.

**Versions used for the formal session** (every run's manifest records them):

| Component | Version |
|---|---|
| Ubuntu | 24.04.5 LTS |
| Kernel | 7.0.0-44-generic (HWE), packages held during the session |
| ROS 2 | Jazzy, Debian packages from packages.ros.org |
| ros2_control | 4.50.0 |
| g++ | 13.3.0 |
| stress-ng | 0.17.06 |
| trace-cmd | the Ubuntu 24.04 package |
| Analysis | Python 3.10.12, numpy 2.2.6, matplotlib 3.10.9 |

ROS packages are not pinned by apt, so a later install gets later versions. Compare yours with `ros_packages` in the study's manifests, and record them with your results.

## 1. Connect the two machines
On the control station:
```bash
cp harness/lab.env.example harness/lab.env   # gitignored: host and paths stay out of Git
# edit LAB_HOST, LAB_REMOTE_DIR, LAB_DATA_DIR
harness/sync.sh --dry-run
harness/sync.sh                              # copies the tree and records REVISION on the test machine
```

## 2. Install ROS 2 and the tools (test machine, once)
```bash
harness/remote.sh 'bash harness/setup-jazzy.sh'   # asks for sudo on the test machine
harness/remote.sh 'colcon build --symlink-install'
```
- `setup-jazzy.sh` follows the official ROS 2 Jazzy install guide. It installs `ros-jazzy-ros-base`, `ros2-control`, `ros2-controllers`, `build-essential`, `cmake`, `trace-cmd`, `stress-ng` and `tmux`.
- It writes a package list to `$LAB_DATA_DIR/setup/`.
- It changes no kernel, scheduler, power or real-time-priority settings.

## 3. System changes that need root (test machine)
These are the only privileged changes. Each step below says how to undo it; the rollback section collects them. Review each before applying it.

**a. Kernel-trace wrapper.** Needed for every traced case, which is everything except O1.
- **What it is:** `studies/001-control-loop-timing/harness/s001-trace` runs exactly one fixed `trace-cmd record` command. The command traces the loop thread's scheduler and timer events, plus idle-state events, into `/var/lib/s001-trace/`.
- **Why a wrapper:** plain `trace-cmd` must never be allowed through sudo, because it can run any command as root.

```bash
sudo install -o root -g root -m 0755 studies/001-control-loop-timing/harness/s001-trace /usr/local/sbin/s001-trace
sudo install -d -o root -g root -m 0755 /var/lib/s001-trace
echo "<user> ALL=(root) NOPASSWD: /usr/local/sbin/s001-trace" | sudo tee /etc/sudoers.d/s001-trace
sudo chmod 0440 /etc/sudoers.d/s001-trace && sudo visudo -c
```
Replace `<user>` with the test machine's login name.

**Check before relying on it:**
- `sudo -n /usr/local/sbin/s001-trace version` runs without a password.
- `sudo -n true` and `sudo -n trace-cmd` still ask for one.
- The printed sha256 matches the repository copy. Every run records it.

**Security review of the wrapper, 2026-11-29** (code read, not penetration-tested):
- **Arguments:**
  - the run name must match `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`, so no path separators;
  - the thread id must be digits naming a live `/proc` entry;
  - the duration must be 1–1800 s;
  - the output path is fixed, and an existing file is never overwritten;
  - `PATH` is reset, and the binaries are called by absolute path.
- **Abort:** `abort` sends SIGINT only to `sleep` processes whose parent is `trace-cmd`.
- **Remaining exposure:**
  - The allowed user can fill `/var` with traces of up to 30 minutes each.
  - The traces, readable by everyone (umask 022), record scheduling and idle activity of the whole machine.
  - Acceptable on a dedicated test machine; not on a shared one.
- **Not for study runs:** the exploratory wrappers `s001-trace-x` (system-wide events) and `s001-trace-g` (function graph) are broader. They were used only for the exploratory runs and need their own sudoers lines. Don't install them to reproduce the formal matrix.

**b. Real-time priority for the FIFO cases (E03a, E03b).**
```bash
echo "<user> - rtprio 50" | sudo tee /etc/security/limits.d/90-s001-rtprio.conf
```
- Log in again, then check that `ulimit -r` prints 50.
- The default-policy cases lower the node's limit to 0 themselves, so they cannot silently become FIFO runs.

**c. Pausing automatic updates and kernel upgrades for the session** (protocol §3):
```bash
sudo systemctl stop  apt-daily.timer apt-daily-upgrade.timer update-notifier-download.timer fwupd-refresh.timer
sudo systemctl disable apt-daily.timer apt-daily-upgrade.timer update-notifier-download.timer fwupd-refresh.timer
sudo snap refresh --hold
sudo apt-mark hold linux-generic linux-image-generic linux-headers-generic \
  linux-generic-hwe-24.04 linux-image-generic-hwe-24.04 linux-headers-generic-hwe-24.04
```
- Before every run, the preflight checks that the updater timers are inactive, snap refreshes are held and no package manager is running.
- The timer names are those on the study's machine. List yours with `systemctl list-timers`.

## 4. Session state
- The formal runs were taken with the desktop logged out, the display off, and the machine on AC power with the lid in a fixed position. Runs were started over SSH.
- The preflight refuses to start if a desktop or local console session is logged in.
- The GDM login screen may keep running. It did in the study, and it appears in the results.
- Nothing interactive may run on the test machine during a run: no editor server and no remote development session.

## 5. Smoke run (about 5 minutes)
A development session runs three configurations, each once, with a 5 s warmup and a 20 s window. The output is development data, labelled as such in every analysis output and figure.
```bash
studies/001-control-loop-timing/harness/start-session.sh --dev --configs e01,e03a,o1 --repeats 1 \
    --warmup-s 5 --duration-s 20 --gap-s 5
harness/remote.sh 'tail -3 $LAB_DATA_DIR/session.out'    # progress; then disconnect
```
**Expected:**
- 3 run directories under `$LAB_DATA_DIR/runs/dev-…`, each with `run.json` showing status `complete` and a `SHA256SUMS` that verifies (`sha256sum -c SHA256SUMS`);
- `probe-info.txt` showing `SCHED_OTHER` for E01 and O1, and `SCHED_FIFO` priority 50 for E03a;
- `trace.dat` for E01 and E03a only.

Copy the runs to the control station, check them, and analyse them as in section 7. Expect about 20,000 cycles per run. Expect E01's median wakeup latency near the timer slack (50 µs plus a few µs), and E03a's a few µs.

## 6. The formal matrix
```bash
git status --short          # must be empty: a formal session refuses a -dirty REVISION
harness/sync.sh
studies/001-control-loop-timing/harness/start-session.sh
```
- **Defaults:** 9 configurations × 5 repeats in a blocked shuffle, with a recorded seed, a 30 s warmup, a 600 s window and 60 s gaps (protocol §4).
- **Failures:** a failed preflight stops the session. A failed run is recorded and the session continues. Two failed runs in a row stop it.
- **Resume:** `start-session.sh --resume <session id>`, on the same commit.

## 7. Analysis
On the control station, after copying `$LAB_DATA_DIR/runs/` and `$LAB_DATA_DIR/sessions/` from the test machine. Verify every run's `SHA256SUMS` after the copy.
```bash
cd studies/001-control-loop-timing/analysis
python3 -m venv .venv && .venv/bin/pip install -e '.[test]'
.venv/bin/python -m pytest -q tests ../harness/tests                        # 310 tests on 2026-11-30 (171 analysis, 139 harness)
.venv/bin/python -I inventory.py <data>/runs <data>/sessions/<id> --out ../data/inventory.csv
.venv/bin/python -m study001_analysis.analyze --session <data>/sessions/<id> --out <analysis dir>
.venv/bin/python -m study001_analysis.report  <analysis dir> --out ../data --check ../RESULTS.md
.venv/bin/python -m study001_analysis.figures <analysis dir> --out ../figures
.venv/bin/python -I crosscheck.py <data>/runs --out ../data/crosscheck.json   # separate recomputation
.venv/bin/python -m study001_analysis.accounting <data>/runs <analysis dir> --out ../data --jobs 6   # amendment A1, ~8 min
.venv/bin/python -m study001_analysis.accounting - - --out /tmp/acc --from-json ../data/accounting.json --check ../RESULTS.md
```
**Expected:**
- `analyze` prints one line per run (`usable`, or the reason it is not).
- It writes `summary.json` with the verdicts, plus `runs/*.json` and `runs/*.npz`.
- `report --check` exits 0 only if RESULTS.md quotes the current tables. On your own data it will differ; that is the point of the check.
- `accounting` stops on the first run whose re-derived frozen counts differ from `runs/*.json`. Its `--check` works like `report --check`, for the table in "Cycle accounting".
- Unless every run is formal, every output is labelled "synthetic or development".

**Reproducing the study's exact outputs** needs the recorded raw data, which is not published, and the pinned analysis revision. This is how it was verified:
```bash
git worktree add <dir> 19139408d73c1f86db0d065cf2937a628a71cb89
PYTHONPATH=<dir>/studies/001-control-loop-timing/analysis/src .venv/bin/python -m study001_analysis.analyze \
    --session <data>/sessions/s20261127T091713 --out <out>
sha256sum <out>/summary.json   # 3a99fa33061faa6d3624a205c7c3bd6cd124f1230a77f7775bed4d34501ca3b1
```

## Known failure modes
- **The session refuses to start:** the preflight found a desktop session, a running package manager, an active updater timer, an unheld snap refresh, battery power, or a changed `REVISION`. `session.log` names which.
- **A FIFO case stops with a policy mismatch:** the rtprio limit is not active in the session. Log in again and check `ulimit -r`.
- **No `trace.dat` in a traced run:** the wrapper is not installed, or its sudoers rule is missing. Run `sudo -n /usr/local/sbin/s001-trace version`.
- **A run is "unusable: release grid reconstruction failed":** under heavy load, two timer expiries mapped to one grid point. This is reported by design (protocol §1), as in E02 r1 and r5. Don't patch it.
- **A ROS 2 daemon left running between runs:** fixed in the harness (`--no-daemon`). If you see one, the measurement is not clean.

## Rollback (test machine)
```bash
sudo rm /etc/sudoers.d/s001-trace /usr/local/sbin/s001-trace
sudo rm -r /var/lib/s001-trace                   # after copying any traces you need
sudo rm /etc/security/limits.d/90-s001-rtprio.conf
sudo apt-mark unhold linux-generic linux-image-generic linux-headers-generic \
  linux-generic-hwe-24.04 linux-image-generic-hwe-24.04 linux-headers-generic-hwe-24.04
sudo systemctl enable --now apt-daily.timer apt-daily-upgrade.timer update-notifier-download.timer fwupd-refresh.timer
sudo snap refresh --unhold
```

## Reporting your results
Report your conditions next to your numbers:
- machine and CPU topology, kernel and preemption mode;
- desktop session and display state, cables, power state;
- ROS package versions.

The manifests record most of these. A result without its conditions can't be compared.
