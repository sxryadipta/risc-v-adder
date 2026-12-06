#!/usr/bin/env python3
"""Processor-level PPA comparison: baseline vs hybrid 3B-3C-2B vs pure 8C ALUs.

Run in the same IIC-OSIC-TOOLS environment as Stage B:
  export SKY130_LIB=/tmp/sky130_tt.lib
  python3 scripts/processor_ppa.py

The baseline is derived mechanically from the hybrid core so both designs use
identical PicoRV32 RTL, parameters, ports, synthesis settings and constraints.
Only the ADD/SUB implementation differs: inferred baseline, four 8-bit 3B-3C-2B tiles, or four 8-bit CLA (8C) tiles.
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
DEFAULT_DRIVER = "sky130_fd_sc_hd__buf_1"


def run(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
    if proc.returncode:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {' '.join(cmd)}\n"
            f"{proc.stdout[-7000:]}")
    return proc.stdout


def make_baseline(hybrid_source: str) -> str:
    """Derive the inferred-operator baseline and retain an observable ALU result."""
    source = hybrid_source
    module_decl = "module picorv32_hybrid #("
    if source.count(module_decl) != 1:
        raise ValueError("Could not identify picorv32_hybrid module declaration.")
    source = source.replace(module_decl, "module picorv32_baseline #(", 1)

    declaration = "\treg [31:0] alu_add_sub;"
    if source.count(declaration) != 1:
        raise ValueError("Could not identify the ALU result register declaration.")
    marker_line = "\n\t(* keep = \"true\" *) wire [31:0] baseline_alu_result = instr_sub ? reg_op1 - reg_op2 : reg_op1 + reg_op2;"
    source = source.replace(declaration, declaration + marker_line, 1)

    hybrid_instance = """// Project integration: 32-bit add/sub datapath built from four 8-bit
// 3B-3C-2B hybrid adder tiles. Subtraction uses B XOR 1 and carry-in 1.
(* keep = "true" *) wire [31:0] hybrid_alu_result;
riscv_hybrid_alu_adder u_hybrid_alu_adder (
    .a(reg_op1),
    .b(reg_op2),
    .sub(instr_sub),
    .result(hybrid_alu_result)
);"""
    if source.count(hybrid_instance) != 1:
        raise ValueError("Could not remove the exact hybrid adder instance for baseline.")
    source = source.replace(hybrid_instance, "", 1)

    registered = "alu_add_sub <= hybrid_alu_result;"
    combinational = "alu_add_sub = hybrid_alu_result;"
    if source.count(registered) != 1 or source.count(combinational) != 1:
        raise ValueError("Could not locate both hybrid ALU result assignments.")
    source = source.replace(registered, "alu_add_sub <= baseline_alu_result;", 1)
    source = source.replace(combinational, "alu_add_sub = baseline_alu_result;", 1)

    if "hybrid_alu_result" in source or "riscv_hybrid_alu_adder" in source:
        raise ValueError("Hybrid adder references remain in generated baseline.")
    return source

def parse_area(log: str) -> float:
    matches = re.findall(
        r"Chip area for (?:top module|module) .*?:\s*([0-9.eE+-]+)", log)
    if not matches:
        raise ValueError("Could not parse mapped cell area from Yosys stat output.")
    return float(matches[-1])


def parse_delay_ps(log: str) -> float:
    matches = re.findall(
        r"^\s*(-?[0-9]+(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?)"
        r"\s+data arrival time\s*$", log, re.I | re.M)
    if not matches:
        raise ValueError("Could not parse OpenSTA data arrival time; inspect STA log.")
    return float(matches[0]) * 1000.0


def parse_power_uw(log: str) -> float:
    rows = [line for line in log.splitlines()
            if re.match(r"^\s*Total\s+", line, re.I)]
    if not rows:
        raise ValueError("Could not find report_power Total row.")
    values = re.findall(r"[-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?",
                        rows[-1])
    if len(values) < 4:
        raise ValueError(f"Could not parse report_power row: {rows[-1]}")
    return float(values[3]) * 1e6


def extract_critical_paths(log: str) -> str:
    match = re.search(
        r"=== CRITICAL_PATHS_BEGIN ===\s*(.*?)\s*=== CRITICAL_PATHS_END ===",
        log, re.S)
    if not match:
        return "ERROR: OpenSTA critical-path report markers were not found.\n"
    return match.group(1).strip() + "\n"


def first_path_text(report: str) -> str:
    starts = list(re.finditer(r"(?m)^Startpoint:", report))
    if not starts:
        return report
    if len(starts) > 1:
        return report[starts[0].start():starts[1].start()]
    return report[starts[0].start():]


def write_path_summary(log_dir: Path, designs: list[tuple[str, str]]) -> None:
    rows = []
    for label, marker in designs:
        report_path = log_dir / f"{label}_critical_paths.rpt"
        report = report_path.read_text() if report_path.exists() else ""
        critical = first_path_text(report)
        start_line = next((line for line in critical.splitlines() if line.startswith("Startpoint:")), "")
        start = start_line.partition(":")[2].strip() if start_line else ""
        end_line = next((line for line in critical.splitlines() if line.startswith("Endpoint:")), "")
        end = end_line.partition(":")[2].strip() if end_line else ""
        slack = re.search(
            r"(?i)slack\s*\((?:VIOLATED|MET)\)\s*(-?[0-9]+(?:\.[0-9]+)?)",
            critical)
        marker_seen = marker in report if marker else False
        rows.append({
            "design": label,
            "startpoint": start,
            "endpoint": end,
            "slack_ns": slack.group(1) if slack else "",
            "adder_output_marker": marker,
            "marker_visible_on_critical_path": (
                "YES" if marker_seen else "NOT VISIBLE — inconclusive"),
        })

    out = log_dir / "critical_path_summary.csv"
    fields = ["design", "startpoint", "endpoint", "slack_ns",
              "adder_output_marker", "marker_visible_on_critical_path"]
    with out.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {out}")


def write_sta_tcl(path: Path, netlist: Path, top: str, lib: Path,
                  period_ns: float, output_load: float, activity: float,
                  driver_cell: str) -> None:
    path.write_text(f"""read_liberty {lib}
read_verilog {netlist}
link_design {top}
create_clock -name core_clk -period {period_ns} [get_ports clk]
set_input_delay 0.0 -clock core_clk [all_inputs -no_clocks]
set_output_delay 0.0 -clock core_clk [all_outputs]
set_driving_cell -lib_cell {driver_cell} [all_inputs -no_clocks]
set_load {output_load} [all_outputs]
set_power_activity -input -activity {activity} -duty 0.5
puts "=== CRITICAL_PATHS_BEGIN ==="
report_checks -path_delay max -group_path_count 5 -format full_clock_expanded -fields {{slew cap input_pin net fanout}} -digits 6
puts "=== CRITICAL_PATHS_END ==="
report_power -digits 9
exit
""")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--lib", default=os.environ.get("SKY130_LIB"))
    ap.add_argument("--hybrid-rtl",
                    default=str(ROOT / "riscv_integration/picorv32_hybrid.v"))
    ap.add_argument("--adder-rtl",
                    default=str(ROOT / "riscv_integration/hybrid_32bit_3B_3C_2B.v"))
    ap.add_argument("--pure8c-rtl",
                    default=str(ROOT / "riscv_integration/picorv32_pure8c.v"))
    ap.add_argument("--pure8c-adder-rtl",
                    default=str(ROOT / "riscv_integration/pure8c_32bit.v"))
    ap.add_argument("--out", default=str(ROOT / "results/ppa_riscv32.csv"))
    ap.add_argument("--work", default=str(ROOT / "build/processor_ppa"))
    ap.add_argument("--yosys", default=os.environ.get("YOSYS", "yosys"))
    ap.add_argument("--sta", default=os.environ.get("STA", "sta"))
    ap.add_argument("--period-ns", type=float, default=10.0)
    ap.add_argument("--output-load", type=float, default=0.01)
    ap.add_argument("--activity", type=float, default=0.5)
    ap.add_argument("--driver-cell", default=DEFAULT_DRIVER)
    args = ap.parse_args()

    if not args.lib or not Path(args.lib).is_file():
        ap.error("Set SKY130_LIB to the decompressed Sky130 TT Liberty file.")
    for exe in (args.yosys, args.sta):
        if shutil.which(exe) is None:
            ap.error(f"Executable not found: {exe}")

    hybrid_path, adder_path = Path(args.hybrid_rtl), Path(args.adder_rtl)
    pure8c_path, pure8c_adder_path = Path(args.pure8c_rtl), Path(args.pure8c_adder_rtl)
    if not hybrid_path.is_file() or not adder_path.is_file():
        ap.error("Hybrid core or generated adder RTL is missing. Run scripts/build_riscv_hybrid.py first.")
    if not pure8c_path.is_file() or not pure8c_adder_path.is_file():
        ap.error("Pure 8C core or adder RTL is missing. Run scripts/build_riscv_pure8c.py first.")

    lib = Path(args.lib).resolve()
    work = Path(args.work).resolve()
    rtl_dir, net_dir, tcl_dir, log_dir = (
        work / name for name in ("rtl", "netlists", "tcl", "logs"))
    for directory in (rtl_dir, net_dir, tcl_dir, log_dir):
        directory.mkdir(parents=True, exist_ok=True)

    hybrid_text = hybrid_path.read_text()
    baseline_text = make_baseline(hybrid_text)
    baseline_rtl = rtl_dir / "picorv32_baseline.v"
    baseline_rtl.write_text(baseline_text)

    designs = [
        ("baseline", "picorv32_baseline", baseline_rtl, [], "baseline_alu_result"),
        ("hybrid_3B_3C_2B", "picorv32_hybrid", hybrid_path, [adder_path], "hybrid_alu_result"),
        ("pure_8C", "picorv32_pure8c", pure8c_path, [pure8c_adder_path], "pure8c_alu_result"),
    ]
    yosys_version = run([args.yosys, "-V"]).strip()
    sta_version = run([args.sta, "-version"]).strip()
    rows = []

    for label, top, core_rtl, extra_rtl, marker in designs:
        mapped = net_dir / f"{label}_mapped.v"
        ylog = log_dir / f"{label}_yosys.log"
        slog = log_dir / f"{label}_sta.log"
        tcl = tcl_dir / f"{label}.tcl"
        row = {
            "design": label, "top": top, "area_um2": "", "delay_ps": "",
            "power_uw_est": "", "status": "FAIL",
            "yosys_version": yosys_version, "sta_version": sta_version,
            "clock_period_ns": args.period_ns,
            "input_activity": args.activity, "output_load": args.output_load,
        }
        try:
            sources = " ".join(str(p.resolve()) for p in [core_rtl, *extra_rtl])
            ys_script = (
                f"read_verilog {sources}; hierarchy -check -top {top}; "
                f"synth -top {top} -flatten -noabc; "
                f"dfflibmap -liberty {lib}; abc -liberty {lib}; "
                f"clean; stat -liberty {lib}; write_verilog -noattr {mapped}"
            )
            yout = run([args.yosys, "-p", ys_script])
            ylog.write_text(yout)
            area = parse_area(yout)
            write_sta_tcl(tcl, mapped, top, lib, args.period_ns,
                          args.output_load, args.activity, args.driver_cell)
            sout = run([args.sta, "-exit", str(tcl)])
            slog.write_text(sout)
            path_report = extract_critical_paths(sout)
            if path_report.startswith("ERROR:"):
                raise RuntimeError(path_report.strip())
            (log_dir / f"{label}_critical_paths.rpt").write_text(path_report)
            delay = parse_delay_ps(sout)
            power = parse_power_uw(sout)
            row.update(area_um2=area, delay_ps=delay,
                       power_uw_est=power, status="PASS")
            print(f"{label}: area={area:.4f} um^2, delay={delay:.2f} ps, "
                  f"estimated_power={power:.4f} uW", flush=True)
        except Exception as exc:
            row["error"] = str(exc)
            print(f"{label}: FAIL — {exc}", flush=True)
        rows.append(row)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = ["design", "top", "area_um2", "delay_ps", "power_uw_est",
              "status", "yosys_version", "sta_version", "clock_period_ns",
              "input_activity", "output_load", "error"]
    with out.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    write_path_summary(log_dir, [(label, marker) for label, _, _, _, marker in designs])

    passed = sum(row["status"] == "PASS" for row in rows)
    print(f"\nWrote {out}; {passed}/{len(rows)} designs passed.")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
