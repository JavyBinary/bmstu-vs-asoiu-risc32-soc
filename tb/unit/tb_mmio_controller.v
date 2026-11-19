`timescale 1ns / 1ps

module tb_mmio_controller;
    reg         clk;
    reg         rst_n;
    reg         sel;
    reg         re;
    reg         we;
    reg  [3:0]  addr;
    reg  [31:0] wdata;
    wire [31:0] rdata;
    reg  [1:0]  btn_pins;
    reg  [7:0]  cfg_switches;
    reg         uart_rx_pin;
    wire        uart_tx_pin;
    wire [63:0] led_matrix;
    wire [15:0] seg7_data;
    wire [7:0]  buzzer_tone;

    mmio_controller #(
        .CLKS_PER_BIT(4),
        .TIMER_PERIOD(10)
    ) uut (
        .clk(clk),
        .rst_n(rst_n),
        .sel(sel),
        .re(re),
        .we(we),
        .addr(addr),
        .wdata(wdata),
        .rdata(rdata),
        .btn_pins(btn_pins),
        .cfg_switches(cfg_switches),
        .uart_rx_pin(uart_rx_pin),
        .uart_tx_pin(uart_tx_pin),
        .led_matrix(led_matrix),
        .seg7_data(seg7_data),
        .buzzer_tone(buzzer_tone)
    );

    always #5 clk = ~clk;

    task send_uart_byte(input [7:0] b);
        integer k;
        begin
            uart_rx_pin = 1'b0; #(4*10);
            for (k = 0; k < 8; k = k + 1) begin
                uart_rx_pin = b[k]; #(4*10);
            end
            uart_rx_pin = 1'b1; #(4*10);
        end
    endtask

    initial begin
        clk = 0;
        rst_n = 0;
        sel = 0;
        re = 0;
        we = 0;
        addr = 0;
        wdata = 0;
        btn_pins = 2'b10;
        cfg_switches = 8'h3A;
        uart_rx_pin = 1;

        #15;
        rst_n = 1;

        // 1. Check Buttons (0x1000 -> addr 0x0)
        sel = 1; re = 1; we = 0; addr = 4'h0; #10;
        if (rdata[1:0] !== 2'b10) begin
            $display("[FAIL] Button read failed! rdata=0x%08h", rdata); $fatal;
        end
        re = 0;

        // 2. Check LED Row 0 write (0x1004 -> addr 0x4)
        we = 1; addr = 4'h4; wdata = 32'h000000A5; #10;
        // Check LED Row 7 write (0x100B -> addr 0xB)
        addr = 4'hB; wdata = 32'h0000005A; #10;
        we = 0;

        // Read LED Row 0
        addr = 4'h4; re = 1; #10;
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
        re = 0;

        // 3. Check 0x100D (seg7_data), 0x100E (buzzer_tone), 0x100F (cfg_switches)
        we = 1; addr = 4'hD; wdata = 32'h00001234; #10;
        addr = 4'hE; wdata = 32'h00000003; #10;
        we = 0; re = 1;
        addr = 4'hF; #10;
        if (seg7_data !== 16'h1234 || buzzer_tone !== 8'h03 || rdata[7:0] !== 8'h3A) begin
            $display("[FAIL] Extended MMIO 0x100D..0x100F failed!"); $fatal;
        end
        re = 0;

        // 4. Verify rx_ready gating with re (sel=1, addr=1, re=0 must NOT clear rx_ready!)
        send_uart_byte(8'h4B); // 'K'
        #40;
        addr = 4'h3; re = 1; #10;
        if (rdata[0] !== 1'b1) begin
            $display("[FAIL] UART rx_ready not set after RX!"); $fatal;
        end
        // Simulate ALU producing 0x1001 without LW (re=0, sel=1, addr=1)
        addr = 4'h1; re = 0; #20;
        addr = 4'h3; re = 1; #10;
        if (rdata[0] !== 1'b1) begin
            $display("[FAIL] rx_ready cleared spuriously when re=0!"); $fatal;
        end
        // Real LW from 0x1001 (re=1, addr=1) MUST clear rx_ready
        addr = 4'h1; re = 1; #10;
        if (rdata[7:0] !== 8'h4B) begin
            $display("[FAIL] UART rx_byte mismatch! got 0x%02h", rdata[7:0]); $fatal;
        end
        addr = 4'h3; #10;
        if (rdata[0] !== 1'b0) begin
            $display("[FAIL] rx_ready did not clear after LW (re=1)!"); $fatal;
        end
        re = 0;

        // 5. Check Timer (0x100C -> addr 0xC)
        #120;
        addr = 4'hC; re = 1; #10;
        if (rdata[0] !== 1'b1) begin
            $display("[FAIL] Timer tick_flag was not set!"); $fatal;
        end
        re = 0;
        we = 1; wdata = 32'd1; #10;
        we = 0; re = 1; #10;
        if (rdata[0] !== 1'b0) begin
            $display("[FAIL] Timer tick_flag did not clear on write!"); $fatal;
        end

        $display("[PASS] Module MMIO Controller: Buttons, UART re-gating, LED Matrix, Timer, 7Seg/Buzzer/DIP verified!");
        $finish;
    end
endmodule
