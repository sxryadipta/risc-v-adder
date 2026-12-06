#!/usr/bin/env python3
"""Stage A: area (hierarchy kept, Sky130 mapped) and logic depth (generic gates) for all 8-bit hybrid configs."""
import csv, os, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from generator.hybrid import enumerate_configs, emit_hybrid, name_of, verilog_name

LIB = os.environ.get("SKY130_LIB")
if not LIB or not Path(LIB).is_file():
    sys.exit("SKY130_LIB not set or file missing. Run: source ~/.bashrc")

N = 8
WORK = ROOT / "build" / "stage_a"
OUT = ROOT / "results" / "ppa_stage_a.csv"
WORK.mkdir(parents=True, exist_ok=True)
OUT.parent.mkdir(parents=True, exist_ok=True)

configs = enumerate_configs(N)
assert len(configs) == 235, f"expected 235 configs, got {len(configs)}"

AREA_RE = re.compile(r"Chip area for top module.*?:\s*([0-9.]+)")
DEPTH_RE = re.compile(r"length=(\d+)")

def yosys(script):
    p = subprocess.run(["yosys", "-p", script], capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr

def run_one(cfg):
    name, top = name_of(cfg), verilog_name(cfg)
    vfile = WORK / f"{top}.v"
    vfile.write_text(emit_hybrid(cfg))

    # Area: keep hierarchy so each segment is mapped as built; no flatten
    rc_a, log_a = yosys(f"read_verilog {vfile}; hierarchy -check -top {top}; synth -top {top}; "
                        f"abc -liberty {LIB}; opt_clean; stat -liberty {LIB}")
    # Depth: flatten to generic gates before mapping, then longest path
    rc_d, log_d = yosys(f"read_verilog {vfile}; hierarchy -check -top {top}; synth -flatten -top {top}; ltp")

    areas, depth = AREA_RE.findall(log_a), DEPTH_RE.findall(log_d)
    ok = rc_a == 0 and rc_d == 0 and bool(areas) and bool(depth)
    if not ok:
        (WORK / f"{top}.log").write_text(log_a + "\n----\n" + log_d)
    return {
        "config": name,
        "segments": len(cfg),
        "area_um2": areas[-1] if areas else "",
        "depth_cells": depth[-1] if depth else "",
        "status": "ok" if ok else "fail",
    }

rows = []
for i, cfg in enumerate(configs, 1):
    rows.append(run_one(cfg))
    if i % 25 == 0 or i == len(configs):
        print(f"[{i}/{len(configs)}] done", flush=True)

with open(OUT, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["config", "segments", "area_um2", "depth_cells", "status"])
    w.writeheader()
    w.writerows(rows)

ok_rows = [r for r in rows if r["status"] == "ok"]
print(f"\nWrote {OUT}")
print(f"ok: {len(ok_rows)} / {len(rows)}  failed: {len(rows) - len(ok_rows)}")
areas = sorted({r["area_um2"] for r in ok_rows})
depths = sorted({r["depth_cells"] for r in ok_rows})
print(f"distinct areas: {len(areas)}  distinct depths: {len(depths)}")
if ok_rows:
    best = min(ok_rows, key=lambda r: float(r["area_um2"]))
    print(f"smallest area: {best['config']} = {best['area_um2']} um^2")
