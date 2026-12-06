#!/usr/bin/env python3
"""Stage B: synthesize the Stage-A Pareto set and estimate area, delay and power.

Run inside the IIC-OSIC-TOOLS environment:
  export SKY130_LIB=/tmp/sky130_tt.lib
  python3 scripts/stage_b_sweep.py

The script deliberately matches the established Stage-B flow: Yosys synth with
hierarchy retained (no -flatten), ABC mapped against the same Liberty file,
then OpenSTA on the mapped netlist. It writes raw logs for auditability.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from generator.hybrid import emit_hybrid, parse, name_of, verilog_name  # noqa: E402

DEFAULT_BASELINES = ["8R", "8C", "8B"]


def run(cmd: list[str], *, cwd: Path | None = None) -> str:
    p = subprocess.run(cmd, cwd=cwd, text=True, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT)
    if p.returncode:
        raise RuntimeError(f"Command failed ({p.returncode}): {' '.join(cmd)}\n{p.stdout[-5000:]}")
    return p.stdout


def read_configs(path: Path, include_baselines: bool) -> list[str]:
    configs: list[str] = []
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            value = row.get("config", "").strip()
            if value and value not in configs:
                configs.append(value)
    if include_baselines:
        configs.extend(c for c in DEFAULT_BASELINES if c not in configs)
    if not configs:
        raise ValueError(f"No configurations found in {path}")
    for cfg in configs:
        parsed = parse(cfg)
        if not parsed or sum(w for w, _ in parsed) != 8:
            raise ValueError(f"Invalid/non-8-bit config in sweep: {cfg}")
    return configs


def yosys_area(log: str) -> float:
    # Yosys versions differ slightly in the wording; use the final chip-area line.
    matches = re.findall(r"Chip area for top module .*?:\s*([0-9.eE+-]+)", log)
    if not matches:
        matches = re.findall(r"Chip area for module .*?:\s*([0-9.eE+-]+)", log)
    if not matches:
        raise ValueError("Could not parse Yosys chip area; inspect the saved Yosys log.")
    return float(matches[-1])


def sta_delay_ps(log: str) -> float:
    # OpenSTA reports path arrival in the Liberty time unit (Sky130 is ns).
    matches = re.findall(r"data arrival time\s+(-?[0-9.eE+-]+)", log, re.I)
    if not matches:
        raise ValueError("Could not parse OpenSTA data arrival time; inspect the saved STA log.")
    return float(matches[-1]) * 1000.0


def sta_power_uw(log: str) -> float:
    # report_power's Total row reports watts; convert to microwatts.
    rows = [line for line in log.splitlines()
            if re.match(r"^\s*Total\s+", line, re.I)]
    if not rows:
        raise ValueError("Could not find report_power Total row; inspect the saved STA log.")
    nums = re.findall(r"[-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?", rows[-1])
    if len(nums) < 4:
        raise ValueError(f"Could not parse report_power Total row: {rows[-1]}")
    return float(nums[3]) * 1e6


def write_sta_tcl(path: Path, netlist: Path, top: str, lib: Path,
                  period_ns: float, output_load: float, activity: float,
                  driver_cell: str) -> None:
    # A virtual clock provides the reference period for both timing and
    # set_power_activity. Zero I/O delays make the reported data arrival the
    # combinational input-to-output delay of the adder.
    tcl = f"""read_liberty {lib}
read_verilog {netlist}
link_design {top}
create_clock -name virtual_clk -period {period_ns}
set_input_delay 0.0 -clock virtual_clk [all_inputs]
set_output_delay 0.0 -clock virtual_clk [all_outputs]
set_driving_cell -lib_cell {driver_cell} [all_inputs]
set_load {output_load} [all_outputs]
set_power_activity -input -activity {activity} -duty 0.5
report_checks -path_delay max -from [all_inputs] -to [all_outputs] -digits 6
report_power -digits 9
exit
"""
    path.write_text(tcl)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lib", default=os.environ.get("SKY130_LIB"))
    ap.add_argument("--pareto-csv", default=str(ROOT / "results/pareto_stage_a.csv"))
    ap.add_argument("--out", default=str(ROOT / "results/ppa_stage_b.csv"))
    ap.add_argument("--work", default=str(ROOT / "build/stage_b"))
    ap.add_argument("--yosys", default=os.environ.get("YOSYS", "yosys"))
    ap.add_argument("--sta", default=os.environ.get("STA", "sta"))
    ap.add_argument("--period-ns", type=float, default=10.0)
    ap.add_argument("--output-load", type=float, default=0.01)
    ap.add_argument("--activity", type=float, default=0.5)
    ap.add_argument("--driver-cell", default="buf_1")
    ap.add_argument("--no-baselines", action="store_true")
    args = ap.parse_args()

    if not args.lib or not Path(args.lib).is_file():
        ap.error("Set SKY130_LIB to the decompressed Sky130 TT Liberty file.")
    lib = Path(args.lib).resolve()
    for exe in (args.yosys, args.sta):
        if shutil.which(exe) is None:
            ap.error(f"Executable not found: {exe}")

    configs = read_configs(Path(args.pareto_csv), not args.no_baselines)
    work = Path(args.work).resolve()
    rtl_dir, net_dir, tcl_dir, log_dir = (work / x for x in
                                         ("rtl", "netlists", "tcl", "logs"))
    for d in (rtl_dir, net_dir, tcl_dir, log_dir):
        d.mkdir(parents=True, exist_ok=True)

    fields = ["config", "area_um2", "delay_ps", "power_uw", "edp_ps_uw",
              "status", "yosys_version", "sta_version"]
    rows: list[dict[str, str | float]] = []
    yosys_version = run([args.yosys, "-V"]).strip()
    sta_version = run([args.sta, "-version"]).strip()

    for i, cfg in enumerate(configs, 1):
        top = verilog_name(parse(cfg))
        rtl = rtl_dir / f"{top}.v"
        mapped = net_dir / f"{top}_mapped.v"
        tcl = tcl_dir / f"{top}.tcl"
        ylog = log_dir / f"{top}_yosys.log"
        slog = log_dir / f"{top}_sta.log"
        rtl.write_text(emit_hybrid(parse(cfg)))

        row: dict[str, str | float] = {
            "config": cfg, "area_um2": "", "delay_ps": "",
            "power_uw": "", "edp_ps_uw": "", "status": "FAIL",
            "yosys_version": yosys_version, "sta_version": sta_version,
        }
        try:
            # Do not add -flatten: this is the Stage-B hierarchy-retained flow.
            ys = (f"read_verilog {rtl}; hierarchy -check -top {top}; "
                  f"synth -top {top}; abc -liberty {lib}; "
                  f"opt_clean; stat -liberty {lib}; write_verilog -noattr {mapped}")
            yout = run([args.yosys, "-p", ys])
            ylog.write_text(yout)
            area = yosys_area(yout)

            write_sta_tcl(tcl, mapped, top, lib, args.period_ns,
                          args.output_load, args.activity, args.driver_cell)
            sout = run([args.sta, "-exit", str(tcl)])
            slog.write_text(sout)
            delay = sta_delay_ps(sout)
            power = sta_power_uw(sout)
            row.update(area_um2=area, delay_ps=delay, power_uw=power,
                       edp_ps_uw=delay * power, status="PASS")
        except Exception as exc:
            row["status"] = "FAIL"
            row["error"] = str(exc)
            print(f"[{i}/{len(configs)}] {cfg}: FAIL — {exc}", flush=True)
        else:
            print(f"[{i}/{len(configs)}] {cfg}: area={area:.4f} um^2, "
                  f"delay={delay:.2f} ps, power={power:.4f} uW", flush=True)
        rows.append(row)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # Keep an error column even when all runs pass for a stable schema.
    out_fields = fields + ["error"]
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=out_fields)
        writer.writeheader()
        writer.writerows(rows)

    passed = [r for r in rows if r["status"] == "PASS"]
    print(f"\nWrote {out}; {len(passed)}/{len(rows)} configurations passed.")
    if len(passed) != len(rows):
        print("Inspect build/stage_b/logs/* and the error column before using results.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
