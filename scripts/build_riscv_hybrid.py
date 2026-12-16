#!/usr/bin/env python3
"""Generate the 32-bit RISC-V adder from the project's existing 8-bit emitter."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from generator.hybrid import emit_hybrid, parse  # noqa: E402

CONFIG = "3B-3C-2B"
cfg = parse(CONFIG)
assert sum(width for width, _ in cfg) == 8

rtl = emit_hybrid(cfg)
rtl += """
// Four 8-bit hybrid tiles form one 32-bit adder.
// Carry propagates from the least-significant tile to the most-significant tile.
module hybrid_32bit_3B_3C_2B(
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
        for (i = 0; i < 4; i = i + 1) begin : gen_hybrid_byte
            hyb_3B_3C_2B u_byte (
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
module riscv_hybrid_alu_adder(
    input  [31:0] a,
    input  [31:0] b,
    input         sub,
    output [31:0] result
);
    wire [31:0] b_effective = b ^ {32{sub}};
    wire [31:0] sum;
    wire cout;

    hybrid_32bit_3B_3C_2B u_adder (
        .a(a),
        .b(b_effective),
        .cin(sub),
        .sum(sum),
        .cout(cout)
    );

    assign result = sum;
endmodule
"""
out = ROOT / "riscv_integration" / "hybrid_32bit_3B_3C_2B.v"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(rtl)
print(f"Generated {out.relative_to(ROOT)} from {CONFIG} (four 8-bit tiles).")
