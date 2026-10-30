`timescale 1ns / 1ps

module tb_pc;
    reg        clk;
    reg        rst_n;
    reg        en;
    reg  [9:0] next_pc;
    wire [9:0] pc_out;

    pc uut (
        .clk(clk),
        .rst_n(rst_n),
        .en(en),
        .next_pc(next_pc),
        .pc_out(pc_out)
    );

    always #5 clk = ~clk;

    initial begin
        clk = 0;
        rst_n = 0;
        en = 0;
        next_pc = 10'd0;

        #15;
        if (pc_out !== 10'd0) begin
            $display("[FAIL] PC not zero on reset! pc_out=%d", pc_out);
            $fatal;
        end

        rst_n = 1;
        en = 1;
        next_pc = 10'd1;
        #10;
        if (pc_out !== 10'd1) begin
            $display("[FAIL] Expected PC=1, got %d", pc_out);
            $fatal;
        end

        next_pc = 10'd42;
        #10;
        if (pc_out !== 10'd42) begin
            $display("[FAIL] Expected PC=42, got %d", pc_out);
            $fatal;
        end

        en = 0;
        next_pc = 10'd100;
        #10;
        if (pc_out !== 10'd42) begin
            $display("[FAIL] Expected PC=42 when en=0, got %d", pc_out);
            $fatal;
        end

        $display("[PASS] Module PC: reset, increment and enable verified successfully!");
        $finish;
    end
endmodule
