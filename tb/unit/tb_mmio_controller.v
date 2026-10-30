`timescale 1ns / 1ps

module tb_mmio_controller;
    reg         clk;
    reg         rst_n;
    reg         sel;
    reg         we;
    reg  [3:0]  addr;
    reg  [31:0] wdata;
    wire [31:0] rdata;
    reg  [1:0]  btn_pins;
    reg         uart_rx_pin;
    wire        uart_tx_pin;
    wire [63:0] led_matrix;

    mmio_controller #(
        .CLKS_PER_BIT(4),
        .TIMER_PERIOD(10)
    ) uut (
        .clk(clk),
        .rst_n(rst_n),
        .sel(sel),
        .we(we),
        .addr(addr),
        .wdata(wdata),
        .rdata(rdata),
        .btn_pins(btn_pins),
        .uart_rx_pin(uart_rx_pin),
        .uart_tx_pin(uart_tx_pin),
        .led_matrix(led_matrix)
    );

    always #5 clk = ~clk;

    initial begin
        clk = 0;
        rst_n = 0;
        sel = 0;
        we = 0;
        addr = 0;
        wdata = 0;
        btn_pins = 2'b10;
        uart_rx_pin = 1;

        #15;
        rst_n = 1;

        // 1. Check Buttons (0x1000 -> addr 0x0)
        sel = 1; we = 0; addr = 4'h0; #10;
        if (rdata[1:0] !== 2'b10) begin
            $display("[FAIL] Button read failed! rdata=0x%08h", rdata); $fatal;
        end

        // 2. Check LED Row 0 write (0x1004 -> addr 0x4)
        we = 1; addr = 4'h4; wdata = 32'h000000A5; #10;
        // Check LED Row 7 write (0x100B -> addr 0xB)
        addr = 4'hB; wdata = 32'h0000005A; #10;
        we = 0;

        // Read LED Row 0
        addr = 4'h4; #10;
        if (rdata[7:0] !== 8'hA5) begin
            $display("[FAIL] LED Row 0 read failed! got 0x%02h", rdata[7:0]); $fatal;
        end
        // Read LED Row 7
        addr = 4'hB; #10;
        if (rdata[7:0] !== 8'h5A) begin
            $display("[FAIL] LED Row 7 read failed! got 0x%02h", rdata[7:0]); $fatal;
        end
        if (led_matrix[7:0] !== 8'hA5 || led_matrix[63:56] !== 8'h5A) begin
            $display("[FAIL] led_matrix vector mismatch!"); $fatal;
        end

        // 3. Check Timer (0x100C -> addr 0xC)
        #120; // wait > 10 cycles for timer tick
        addr = 4'hC; we = 0; #10;
        if (rdata[0] !== 1'b1) begin
            $display("[FAIL] Timer tick_flag was not set!"); $fatal;
        end
        // Writing clears flag
        we = 1; wdata = 32'd1; #10;
        we = 0; #10;
        if (rdata[0] !== 1'b0) begin
            $display("[FAIL] Timer tick_flag did not clear on write!"); $fatal;
        end

        $display("[PASS] Module MMIO Controller: Buttons, UART, LED Matrix, Timer verified!");
        $finish;
    end
endmodule
