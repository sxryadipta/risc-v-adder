`timescale 1ns/1ps
module tb_hybrid_alu_adder;
    reg [31:0] a, b;
    reg sub;
    wire [31:0] result;
    reg [31:0] expected;
    integer i;

    riscv_hybrid_alu_adder dut (
        .a(a), .b(b), .sub(sub), .result(result)
    );

    task check;
        input [31:0] x;
        input [31:0] y;
        input s;
        begin
            a = x; b = y; sub = s;
            expected = s ? (x - y) : (x + y);
            #1;
            if (result !== expected) begin
                $display("FAIL: a=%h b=%h sub=%b got=%h expected=%h",
                         x, y, s, result, expected);
                $fatal(1);
            end
        end
    endtask

    initial begin
        check(32'h00000000, 32'h00000000, 1'b0);
        check(32'hffffffff, 32'h00000001, 1'b0);
        check(32'h000000ff, 32'h00000001, 1'b0);
        check(32'h0000ffff, 32'h00000001, 1'b0);
        check(32'h7fffffff, 32'h00000001, 1'b0);
        check(32'h80000000, 32'h00000001, 1'b1);
        check(32'h00000000, 32'h00000001, 1'b1);
        check(32'h12345678, 32'h12345678, 1'b1);
        check(32'hffffffff, 32'hffffffff, 1'b0);

        for (i = 0; i < 2000; i = i + 1)
            check($random, $random, i[0]);

        $display("PASS: hybrid 32-bit ADD/SUB unit tests (directed + 2000 random cases).");
        $finish;
    end
endmodule
