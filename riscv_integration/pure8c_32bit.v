module full_adder(input a, input b, input cin, output sum, output cout);
    assign sum  = a ^ b ^ cin;
    assign cout = (a & b) | (cin & (a ^ b));
endmodule

module cla_w8(input [7:0] a, input [7:0] b, input cin,
    output [7:0] sum, output cout);
    wire [7:0] p = a ^ b;
    wire [7:0] g = a & b;
    wire [8:0] c;
    assign c[0] = cin;
    assign c[1] = g[0]
        | p[0] & cin;
    assign c[2] = g[1]
        | p[1] & g[0]
        | p[1] & p[0] & cin;
    assign c[3] = g[2]
        | p[2] & g[1]
        | p[2] & p[1] & g[0]
        | p[2] & p[1] & p[0] & cin;
    assign c[4] = g[3]
        | p[3] & g[2]
        | p[3] & p[2] & g[1]
        | p[3] & p[2] & p[1] & g[0]
        | p[3] & p[2] & p[1] & p[0] & cin;
    assign c[5] = g[4]
        | p[4] & g[3]
        | p[4] & p[3] & g[2]
        | p[4] & p[3] & p[2] & g[1]
        | p[4] & p[3] & p[2] & p[1] & g[0]
        | p[4] & p[3] & p[2] & p[1] & p[0] & cin;
    assign c[6] = g[5]
        | p[5] & g[4]
        | p[5] & p[4] & g[3]
        | p[5] & p[4] & p[3] & g[2]
        | p[5] & p[4] & p[3] & p[2] & g[1]
        | p[5] & p[4] & p[3] & p[2] & p[1] & g[0]
        | p[5] & p[4] & p[3] & p[2] & p[1] & p[0] & cin;
    assign c[7] = g[6]
        | p[6] & g[5]
        | p[6] & p[5] & g[4]
        | p[6] & p[5] & p[4] & g[3]
        | p[6] & p[5] & p[4] & p[3] & g[2]
        | p[6] & p[5] & p[4] & p[3] & p[2] & g[1]
        | p[6] & p[5] & p[4] & p[3] & p[2] & p[1] & g[0]
        | p[6] & p[5] & p[4] & p[3] & p[2] & p[1] & p[0] & cin;
    assign c[8] = g[7]
        | p[7] & g[6]
        | p[7] & p[6] & g[5]
        | p[7] & p[6] & p[5] & g[4]
        | p[7] & p[6] & p[5] & p[4] & g[3]
        | p[7] & p[6] & p[5] & p[4] & p[3] & g[2]
        | p[7] & p[6] & p[5] & p[4] & p[3] & p[2] & g[1]
        | p[7] & p[6] & p[5] & p[4] & p[3] & p[2] & p[1] & g[0]
        | p[7] & p[6] & p[5] & p[4] & p[3] & p[2] & p[1] & p[0] & cin;
    assign sum = p ^ c[7:0];
    assign cout = c[8];
endmodule

module hyb_8C(input [7:0] a, input [7:0] b, input cin,
    output [7:0] sum, output cout);
    wire [1:0] c;
    assign c[0] = cin;
    cla_w8 u0(.a(a[7:0]), .b(b[7:0]), .cin(c[0]), .sum(sum[7:0]), .cout(c[1]));
    assign cout = c[1];
endmodule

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
