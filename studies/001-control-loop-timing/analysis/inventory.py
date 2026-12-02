"""Inventory of the formal raw data, for the data index (data/README.md).

    python inventory.py <lab-data>/study001/runs <session dir> --out ../data/inventory.csv

One row per run directory: case, repeat, traced, file count, total bytes, and the SHA-256 of the
run's own SHA256SUMS file (which lists the SHA-256 of every file in it). It verifies each run's
SHA256SUMS before listing it, and checks that the directory holds no file the list leaves out.
Also prints the inventory fingerprint: the SHA-256 of all SHA256SUMS files concatenated in run-name
order (data/README.md). Standard library only; writes no paths, host names or user names.
"""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path


def sha256(path, bufsize=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(bufsize):
            h.update(chunk)
    return h.hexdigest()


def check_run(d):
    listed = {}
    for line in (d / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        listed[name.lstrip("*")] = digest
    for name, digest in listed.items():
        if sha256(d / name) != digest:
            raise SystemExit(f"{d.name}: checksum mismatch for {name}")
    present = {str(p.relative_to(d)) for p in d.rglob("*") if p.is_file()} - {"SHA256SUMS"}
    if present - set(listed):
        raise SystemExit(f"{d.name}: files not in SHA256SUMS: {sorted(present - set(listed))}")
    return listed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", type=Path)
    ap.add_argument("session", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    complete = {}
    for line in (a.session / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        complete[r.get("run_id")] = r.get("status")
    rows, fingerprint = [], hashlib.sha256()
    for d in sorted(p for p in a.runs.iterdir() if (p / "SHA256SUMS").exists()):
        listed = check_run(d)
        run = json.loads((d / "run.json").read_text())
        cfg = run.get("config", {})
        files = [d / n for n in listed] + [d / "SHA256SUMS"]
        fingerprint.update((d / "SHA256SUMS").read_bytes())
        rows.append({"run_id": d.name, "case": cfg.get("case"), "repeat": cfg.get("repeat"),
                     "traced": bool(cfg.get("trace")), "session_status": complete.get(d.name, "not listed"),
                     "files": len(files), "bytes": sum(f.stat().st_size for f in files),
                     "sha256_of_SHA256SUMS": sha256(d / "SHA256SUMS")})
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} runs verified, {sum(r['bytes'] for r in rows):,} bytes; "
          f"inventory fingerprint {fingerprint.hexdigest()}")
    bad = [r["run_id"] for r in rows if r["session_status"] != "complete"]
    if bad:
        print("not complete in the session record:", bad, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
