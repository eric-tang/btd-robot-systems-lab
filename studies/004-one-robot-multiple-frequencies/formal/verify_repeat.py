"""Compare two formal runs byte for byte (Study 004 PROTOCOL.md v1.0 section 10, step 4; adapted from Study 003).

    python verify_repeat.py results/run-A results/run-B [--report results/repeat-verification.json]

Numerical outputs (every file listed in SHA256SUMS) must be byte-identical and match their
checksums. provenance.json is run metadata: its differing fields are listed, not failed, except
that both runs must name the same commit, protocol and inputs. Exit 0 only if everything required
matches.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

SAME_REQUIRED = ("commit", "protocol_sha256", "predictions_sha256", "config_sha256", "inputs", "tree_clean_at_start")


def sums(d):
    out = {}
    for line in (d / "SHA256SUMS").read_text().splitlines():
        h, name = line.split("  ", 1)
        out[name] = h
    return out


def verify(a, b):
    a, b = Path(a), Path(b)
    sa, sb = sums(a), sums(b)
    rep = {"run_a": a.name, "run_b": b.name, "files_a": len(sa), "files_b": len(sb),
           "same_file_set": sorted(sa) == sorted(sb), "mismatched_bytes": [], "bad_checksum": [],
           "unlisted_files": []}
    for d, s in ((a, sa), (b, sb)):
        listed = set(s) | {"SHA256SUMS", "provenance.json"}
        rep["unlisted_files"] += [f"{d.name}/{p.relative_to(d)}" for p in d.rglob("*")
                                  if p.is_file() and str(p.relative_to(d)) not in listed]
        for name, h in s.items():
            if hashlib.sha256((d / name).read_bytes()).hexdigest() != h:
                rep["bad_checksum"].append(f"{d.name}/{name}")
    for name in sorted(set(sa) & set(sb)):
        if (a / name).read_bytes() != (b / name).read_bytes():
            rep["mismatched_bytes"].append(name)
    pa = json.loads((a / "provenance.json").read_text())
    pb = json.loads((b / "provenance.json").read_text())
    rep["metadata_differences"] = sorted(k for k in set(pa) | set(pb) if pa.get(k) != pb.get(k))
    rep["metadata_required_same"] = {k: pa.get(k) == pb.get(k) for k in SAME_REQUIRED}
    rep["byte_identical_numerical_outputs"] = (rep["same_file_set"] and not rep["mismatched_bytes"]
                                               and not rep["bad_checksum"] and not rep["unlisted_files"])
    rep["passed"] = rep["byte_identical_numerical_outputs"] and all(rep["metadata_required_same"].values())
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--report")
    args = ap.parse_args()
    rep = verify(args.a, args.b)
    text = json.dumps(rep, indent=1) + "\n"
    if args.report:
        Path(args.report).write_text(text)
    print(text, end="")
    sys.exit(0 if rep["passed"] else 1)
