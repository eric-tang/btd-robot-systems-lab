"""Fetch the upstream SO-101 model from MuJoCo Menagerie at a pinned revision.

    python fetch_model.py            # fetch (if needed) and verify
    python fetch_model.py --verify   # verify only

The model directory is copied unchanged into third_party/robotstudio_so101/ (gitignored)
and every file is checked against model.sha256. Local scene changes are made in scene.py
with MjSpec, never by editing these files.
"""
import argparse
import hashlib
import pathlib
import shutil
import subprocess
import sys
import tempfile

REPO = "https://github.com/google-deepmind/mujoco_menagerie.git"
# Last commit touching robotstudio_so101/ (2026-09-28, "Fix SO101 wrist_roll joint range upper
# limit (#324)"). Its tree id for the directory is TREE; the directory is unchanged at the
# Menagerie HEAD of 2026-12-13 (c78175e).
REVISION = "3abca2e302625cec9429c49806121ea2855cef81"
TREE = "8b739c94709abfe11b8e99b07fd74ec0bbad5d97"
SUBDIR = "robotstudio_so101"
HERE = pathlib.Path(__file__).resolve().parent
DEST = HERE / "third_party" / SUBDIR
SUMS = HERE / "model.sha256"


def verify(dest=DEST, sums=SUMS):
    problems = []
    listed = set()
    for line in sums.read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        listed.add(name)
        path = dest / name
        if not path.is_file():
            problems.append(f"missing: {name}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            problems.append(f"checksum differs: {name}")
    extra = {p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()} - listed
    problems += [f"unexpected file: {n}" for n in sorted(extra)]
    return problems


def fetch():
    with tempfile.TemporaryDirectory() as tmp:
        run = lambda *a: subprocess.run(a, cwd=tmp, check=True, capture_output=True, text=True).stdout
        run("git", "init", "-q")
        run("git", "remote", "add", "origin", REPO)
        run("git", "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", REVISION)
        tree = run("git", "rev-parse", f"{REVISION}:{SUBDIR}").strip()
        if tree != TREE:
            sys.exit(f"tree id {tree} != pinned {TREE}")
        run("git", "sparse-checkout", "set", "--no-cone", f"/{SUBDIR}/")
        run("git", "checkout", "-q", REVISION)
        if DEST.exists():
            shutil.rmtree(DEST)
        shutil.copytree(pathlib.Path(tmp) / SUBDIR, DEST)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    if not args.verify and verify():
        fetch()
    bad = verify()
    if bad:
        sys.exit("\n".join(bad))
    print(f"OK: {SUBDIR} at {REVISION[:7]} (tree {TREE[:7]}), {len(SUMS.read_text().splitlines())} files verified")
