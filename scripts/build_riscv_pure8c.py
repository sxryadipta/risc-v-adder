#!/usr/bin/env python3
"""Generate a pure 8C (8-bit CLA) four-tile RV32 adder and PicoRV32 core."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from generator.hybrid import emit_hybrid, parse  # noqa: E402

CONFIG = "8C"
cfg = parse(CONFIG)
assert cfg == ((8, "C"),) and sum(width for width, _ in cfg) == 8

rtl = emit_hybrid(cfg)
rtl += """
// Four pure 8-bit CLA tiles form one 32-bit adder.
// Carry propagates from the least-significant tile to the most-significant tile.
module pure8c_32bit(
    input  [31:0] a,
    input  [31:0] b,
    input         cin,
    output [31:0] sum,
    output        cout
);
    wire [4:0] c;
    assign c[0] = cin;

    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : gen_pure8c_byte
            hyb_8C u_byte (
                .a(a[i*8 +: 8]),
                .b(b[i*8 +: 8]),
                .cin(c[i]),
                .sum(sum[i*8 +: 8]),
                .cout(c[i+1])
            );
        end
    endgenerate

    assign cout = c[4];
endmodule

// RV32I ADD/SUB wrapper. SUB is implemented as A + (~B) + 1.
module riscv_pure8c_alu_adder(
    input  [31:0] a,
    input  [31:0] b,
    input         sub,
    output [31:0] result
);
    wire [31:0] b_effective = b ^ {32{sub}};
    wire [31:0] sum;
    wire cout;

    pure8c_32bit u_adder (
        .a(a),
        .b(b_effective),
        .cin(sub),
        .sum(sum),
        .cout(cout)
    );

    assign result = sum;
endmodule
"""
adder_out = ROOT / "riscv_integration" / "pure8c_32bit.v"
adder_out.write_text(rtl)

hybrid_core = ROOT / "riscv_integration" / "picorv32_hybrid.v"
if not hybrid_core.is_file():
    raise SystemExit("Missing picorv32_hybrid.v; run the hybrid integration build first.")
source = hybrid_core.read_text()
source, n = re.subn(r"\bmodule\s+picorv32_hybrid\b",
                    "module picorv32_pure8c", source, count=1)
if n != 1:
    raise SystemExit("Could not identify picorv32_hybrid module declaration.")

block_pattern = re.compile(
    r"// Project integration: 32-bit add/sub datapath built from four 8-bit\\n"
    r"// 3B-3C-2B hybrid adder tiles\\. Subtraction uses B XOR 1 and carry-in 1\\.\\n"
    r"(?:\\(\\* keep = \\"true\\" \\*\\) )?wire \\[31:0\\] hybrid_alu_result;\\n"
    r"riscv_hybrid_alu_adder u_hybrid_alu_adder \\(\\n"
    r"    \\.a\\(reg_op1\\),\\n"
    r"    \\.b\\(reg_op2\\),\\n"
    r"    \\.sub\\(instr_sub\\),\\n"
    r"    \\.result\\(hybrid_alu_result\\)\\n"
    r"\\);", re.M)
new_block = """// Project integration: 32-bit add/sub datapath built from four pure 8C
// (8-bit CLA) tiles. Subtraction uses B XOR 1 and carry-in 1.
(* keep = "true" *) wire [31:0] pure8c_alu_result;
riscv_pure8c_alu_adder u_pure8c_alu_adder (
    .a(reg_op1),
    .b(reg_op2),
    .sub(instr_sub),
    .result(pure8c_alu_result)
);"""
match = block_pattern.search(source)
if not match:
    raise SystemExit("Could not locate hybrid ALU integration block, including optional keep marker.")
source = source[:match.start()] + new_block + source[match.end():]
source, n_reg = re.subn(r"alu_add_sub\s*<=\s*hybrid_alu_result\s*;",
                         "alu_add_sub <= pure8c_alu_result;", source, count=1)
source, n_comb = re.subn(r"alu_add_sub\s*=\s*hybrid_alu_result\s*;",
                         "alu_add_sub = pure8c_alu_result;", source, count=1)
if n_reg != 1 or n_comb != 1:
    raise SystemExit(f"Expected both ALU assignments; got registered={n_reg}, combinational={n_comb}.")
if "hybrid_alu_result" in source or "riscv_hybrid_alu_adder" in source:
    raise SystemExit("Hybrid adder references remain in generated pure 8C core.")
core_out = ROOT / "riscv_integration" / "picorv32_pure8c.v"
core_out.write_text(source)
print("Generated pure 8C 32-bit adder and picorv32_pure8c core.")
