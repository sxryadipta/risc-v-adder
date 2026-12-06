module full_adder(input a, input b, input cin, output sum, output cout);
    assign sum  = a ^ b ^ cin;
    assign cout = (a & b) | (cin & (a ^ b));
endmodule

module bka_w2(input [1:0] a, input [1:0] b, input cin,
    output [1:0] sum, output cout);
    wire [1:0] p = a ^ b;
    wire [1:0] g = a & b;
    wire gg0 = g[0] | (p[0] & cin);
    wire gg1 = g[1] | (p[1] & gg0);
    wire [2:0] c;
    assign c[0] = cin;
    assign c[1] = gg0;
    assign c[2] = gg1;
    assign sum = p ^ c[1:0];
    assign cout = c[2];
endmodule

module bka_w3(input [2:0] a, input [2:0] b, input cin,
    output [2:0] sum, output cout);
    wire [2:0] p = a ^ b;
    wire [2:0] g = a & b;
    wire gg0 = g[0] | (p[0] & cin);
    wire gg1 = g[2] | (p[2] & g[1]);
    wire pp1 = p[2] & p[1];
    wire gg2 = gg1 | (pp1 & gg0);
    wire gg3 = g[1] | (p[1] & gg0);
    wire [3:0] c;
    assign c[0] = cin;
    assign c[1] = gg0;
    assign c[2] = gg3;
    assign c[3] = gg2;
    assign sum = p ^ c[2:0];
    assign cout = c[3];
endmodule

module cla_w3(input [2:0] a, input [2:0] b, input cin,
    output [2:0] sum, output cout);
    wire [2:0] p = a ^ b;
    wire [2:0] g = a & b;
    wire [3:0] c;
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
    assign sum = p ^ c[2:0];
    assign cout = c[3];
endmodule

module hyb_3B_3C_2B(input [7:0] a, input [7:0] b, input cin,
    output [7:0] sum, output cout);
    wire [3:0] c;
    assign c[0] = cin;
    bka_w3 u0(.a(a[2:0]), .b(b[2:0]), .cin(c[0]), .sum(sum[2:0]), .cout(c[1]));
    cla_w3 u1(.a(a[5:3]), .b(b[5:3]), .cin(c[1]), .sum(sum[5:3]), .cout(c[2]));
    bka_w2 u2(.a(a[7:6]), .b(b[7:6]), .cin(c[2]), .sum(sum[7:6]), .cout(c[3]));
    assign cout = c[3];
endmodule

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
