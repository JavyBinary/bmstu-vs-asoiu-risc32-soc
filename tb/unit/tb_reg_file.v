`timescale 1ns / 1ps

module tb_reg_file;
    reg         clk;
    reg         rst_n;
    reg         we;
    reg  [3:0]  rd_addr;
    reg  [3:0]  rs1_addr;
    reg  [3:0]  rs2_addr;
    reg  [31:0] wb_data;
    wire [31:0] rs1_data;
    wire [31:0] rs2_data;

    reg_file uut (
        .clk(clk),
        .rst_n(rst_n),
        .we(we),
        .rd_addr(rd_addr),
        .rs1_addr(rs1_addr),
        .rs2_addr(rs2_addr),
        .wb_data(wb_data),
        .rs1_data(rs1_data),
        .rs2_data(rs2_data)
    );

    always #5 clk = ~clk;

    initial begin
        clk = 0;
        rst_n = 0;
        we = 0;
        rd_addr = 0;
        rs1_addr = 0;
        rs2_addr = 0;
        wb_data = 0;

        #15;
        rst_n = 1;

        // Test R0 hardwired zero
        we = 1;
        rd_addr = 4'd0;
        wb_data = 32'hDEADBEEF;
        #10;
        rs1_addr = 4'd0;
        if (rs1_data !== 32'h00000000) begin
            $display("[FAIL] R0 was modified! Expected 0, got 0x%08h", rs1_data);
            $fatal;
        end

        // Write to R1 and R2
        rd_addr = 4'd1;
        wb_data = 32'h12345678;
        #10;
        rd_addr = 4'd2;
        wb_data = 32'h87654321;
        #10;

        // Dual read R1 and R2
        we = 0;
        rs1_addr = 4'd1;
        rs2_addr = 4'd2;
        #5;
        if (rs1_data !== 32'h12345678 || rs2_data !== 32'h87654321) begin
            $display("[FAIL] Dual read error: rs1=0x%08h, rs2=0x%08h", rs1_data, rs2_data);
            $fatal;
        end

        // Check write disable
        rd_addr = 4'd1;
        wb_data = 32'hFFFFFFFF;
        #10;
        if (rs1_data !== 32'h12345678) begin
            $display("[FAIL] R1 was written when we=0! got 0x%08h", rs1_data);
            $fatal;
        end

        $display("[PASS] Module RegFile: dual-read, write, and R0==0 hardwired zero verified!");
        $finish;
    end
endmodule
