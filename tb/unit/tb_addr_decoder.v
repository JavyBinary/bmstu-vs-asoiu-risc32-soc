`timescale 1ns / 1ps

module tb_addr_decoder;
    reg  [31:0] addr;
    reg         mem_re;
    reg         mem_we;
    reg  [31:0] ram_rdata;
    reg  [31:0] mmio_rdata;
    wire        ram_sel;
    wire        ram_we;
    wire [9:0]  ram_addr;
    wire        mmio_sel;
    wire        mmio_re;
    wire        mmio_we;
    wire [3:0]  mmio_addr;
    wire [31:0] read_data;

    addr_decoder uut (
        .addr(addr),
        .mem_re(mem_re),
        .mem_we(mem_we),
        .ram_rdata(ram_rdata),
        .mmio_rdata(mmio_rdata),
        .ram_sel(ram_sel),
        .ram_we(ram_we),
        .ram_addr(ram_addr),
        .mmio_sel(mmio_sel),
        .mmio_re(mmio_re),
        .mmio_we(mmio_we),
        .mmio_addr(mmio_addr),
        .read_data(read_data)
    );

    initial begin
        mem_re = 0;
        mem_we = 0;
        ram_rdata = 32'hAAAAAAAA;
        mmio_rdata = 32'hBBBBBBBB;

        // Test RAM address 0x0020
        addr = 32'h0000_0020; #10;
        if (ram_sel !== 1 || mmio_sel !== 0 || ram_addr !== 10'h020 || read_data !== 32'hAAAAAAAA) begin
            $display("[FAIL] RAM decode failed!"); $fatal;
        end

        // Test MMIO address 0x1004 (LED_ROW0) without mem_re -> mmio_re must be 0
        addr = 32'h0000_1004; #10;
        if (ram_sel !== 0 || mmio_sel !== 1 || mmio_re !== 0 || mmio_addr !== 4'h4 || read_data !== 32'hBBBBBBBB) begin
            $display("[FAIL] MMIO decode failed!"); $fatal;
        end

        // Test MMIO address 0x100F (CFG_SWITCHES) with mem_re=1 -> mmio_re=1
        addr = 32'h0000_100F; mem_re = 1; #10;
        if (mmio_sel !== 1 || mmio_re !== 1 || mmio_addr !== 4'hF) begin
            $display("[FAIL] MMIO 0x100F / mmio_re failed!"); $fatal;
        end
        mem_re = 0;

        // Test mem_we write enable
        mem_we = 1; #10;
        if (mmio_we !== 1 || ram_we !== 0) begin
            $display("[FAIL] MMIO write enable failed!"); $fatal;
        end

        // Test out of range address 0x2000
        addr = 32'h0000_2000; #10;
        if (ram_sel !== 0 || mmio_sel !== 0 || mmio_re !== 0 || read_data !== 32'd0) begin
            $display("[FAIL] Invalid address decoding failed!"); $fatal;
        end

        $display("[PASS] Module Address Decoder: RAM vs MMIO boundaries, mmio_re and read mux verified!");
        $finish;
    end
endmodule
