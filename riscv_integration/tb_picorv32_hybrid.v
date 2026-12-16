`timescale 1ns/1ps
module tb_picorv32_hybrid;
    reg clk = 0;
    reg resetn = 0;
    wire trap;
    wire mem_valid, mem_instr;
    wire [31:0] mem_addr, mem_wdata;
    wire [3:0] mem_wstrb;
    wire mem_ready;
    reg [31:0] mem_rdata;
    reg [31:0] rom [0:15];
    reg seen_store0 = 0, seen_store4 = 0;
    reg [31:0] store0 = 0, store4 = 0;
    integer k;

    always #5 clk = ~clk;
    assign mem_ready = mem_valid;

    always @* begin
        if (mem_instr)
            mem_rdata = rom[mem_addr[7:2]];
        else
            mem_rdata = 32'b0;
    end

    picorv32_hybrid dut (
        .clk(clk), .resetn(resetn), .trap(trap),
        .mem_valid(mem_valid), .mem_instr(mem_instr),
        .mem_ready(mem_ready), .mem_addr(mem_addr),
        .mem_wdata(mem_wdata), .mem_wstrb(mem_wstrb),
        .mem_rdata(mem_rdata),
        .pcpi_wr(1'b0), .pcpi_rd(32'b0),
        .pcpi_wait(1'b0), .pcpi_ready(1'b0),
        .irq(32'b0)
    );

    always @(posedge clk) begin
        if (mem_valid && mem_ready && !mem_instr && (|mem_wstrb)) begin
            if (mem_addr == 32'h00000000) begin
                store0 <= mem_wdata;
                seen_store0 <= 1;
            end
            if (mem_addr == 32'h00000004) begin
                store4 <= mem_wdata;
                seen_store4 <= 1;
            end
        end
    end

    initial begin
        for (k = 0; k < 16; k = k + 1)
            rom[k] = 32'h00000013; // NOP

        // RV32I program:
        // x1=5; x2=7; x3=x1+x2; x4=x2-x1; store x3 and x4.
        rom[0] = 32'h00500093; // addi x1,x0,5
        rom[1] = 32'h00700113; // addi x2,x0,7
        rom[2] = 32'h002081b3; // add  x3,x1,x2  -> 12
        rom[3] = 32'h40110233; // sub  x4,x2,x1  -> 2
        rom[4] = 32'h00302023; // sw   x3,0(x0)
        rom[5] = 32'h00402223; // sw   x4,4(x0)
        rom[6] = 32'h00100073; // ebreak

        repeat (5) @(posedge clk);
        resetn = 1;

        wait (seen_store0 && seen_store4);
        #1;
        if (store0 !== 32'd12 || store4 !== 32'd2) begin
            $display("FAIL: processor stores: [0]=%0d [4]=%0d (expected 12, 2)",
                     store0, store4);
            $fatal(1);
        end
        $display("PASS: PicoRV32 executes ADD and SUB using the hybrid adder; stored results are 12 and 2.");
        $finish;
    end

    initial begin
        repeat (2000) @(posedge clk);
        $fatal(1, "Timeout: processor did not complete the ADD/SUB test program.");
    end
endmodule
