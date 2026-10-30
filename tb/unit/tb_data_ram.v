`timescale 1ns / 1ps

module tb_data_ram;
    reg         clk;
    reg         we;
    reg  [9:0]  addr;
    reg  [31:0] wdata;
    wire [31:0] rdata;

    data_ram uut (
        .clk(clk),
        .we(we),
        .addr(addr),
        .wdata(wdata),
        .rdata(rdata)
    );

    always #5 clk = ~clk;

    initial begin
        clk = 0;
        we = 0;
        addr = 0;
        wdata = 0;

        #15;
        // Check initial 0
        addr = 10'd10; #5;
        if (rdata !== 32'd0) begin
            $display("[FAIL] Expected initial 0, got 0x%08h", rdata); $fatal;
        end

        // Write 0xCAFEBABE to address 10
        we = 1;
        addr = 10'd10;
        wdata = 32'hCAFEBABE;
        #10;

        // Write 0x12345678 to address 20
        addr = 10'd20;
        wdata = 32'h12345678;
        #10;
        we = 0;

        // Read address 10
        addr = 10'd10; #5;
        if (rdata !== 32'hCAFEBABE) begin
            $display("[FAIL] Read addr 10 mismatch! 0x%08h", rdata); $fatal;
        end

        // Read address 20
        addr = 10'd20; #5;
        if (rdata !== 32'h12345678) begin
            $display("[FAIL] Read addr 20 mismatch! 0x%08h", rdata); $fatal;
        end

        $display("[PASS] Module Data RAM: word read/write and memory persistence verified!");
        $finish;
    end
endmodule
