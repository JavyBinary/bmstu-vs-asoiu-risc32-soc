`timescale 1ns / 1ps

module tb_soc_smoke;
    reg         clk;
    reg         rst_n;
    reg  [1:0]  btn_pins;
    reg  [7:0]  cfg_switches;
    reg         uart_rx;
    wire        uart_tx;
    wire [63:0] led_matrix;
    wire [15:0] seg7_data;
    wire [7:0]  buzzer_tone;
    wire        halted;

    soc_top #(
        .ROM_FILE("tb/smoke_test.hex"),
        .CLKS_PER_BIT(16),
        .TIMER_PERIOD(100)
    ) uut (
        .clk(clk),
        .rst_n(rst_n),
        .btn_pins(btn_pins),
        .cfg_switches(cfg_switches),
        .uart_rx(uart_rx),
        .uart_tx(uart_tx),
        .led_matrix(led_matrix),
        .seg7_data(seg7_data),
        .buzzer_tone(buzzer_tone),
        .halted(halted)
    );

    always #5 clk = ~clk;

    integer cycles;

    initial begin
        clk = 0;
        rst_n = 0;
        btn_pins = 2'b00;
        cfg_switches = 8'd0;
        uart_rx = 1;
        cycles = 0;

        #15;
        rst_n = 1;

        while (!halted && cycles < 50) begin
            #10;
            cycles = cycles + 1;
        end

        if (!halted) begin
            $display("[FAIL] SoC Smoke Test: Did not halt in 50 cycles! PC=%d", uut.pc_out);
            $fatal;
        end

        // Check R1=42, R2=10, R3=52, R4=52 in register file
        if (uut.rf_inst.regs[1] !== 32'd42) begin
            $display("[FAIL] R1 expected 42, got %d", uut.rf_inst.regs[1]); $fatal;
        end
        if (uut.rf_inst.regs[2] !== 32'd10) begin
            $display("[FAIL] R2 expected 10, got %d", uut.rf_inst.regs[2]); $fatal;
        end
        if (uut.rf_inst.regs[3] !== 32'd52) begin
            $display("[FAIL] R3 expected 52, got %d", uut.rf_inst.regs[3]); $fatal;
        end
        if (uut.rf_inst.regs[4] !== 32'd52) begin
            $display("[FAIL] R4 (from RAM[5]) expected 52, got %d", uut.rf_inst.regs[4]); $fatal;
        end

        // Check RAM[5] = 52
        if (uut.ram_inst.ram[5] !== 32'd52) begin
            $display("[FAIL] RAM[5] expected 52, got %d", uut.ram_inst.ram[5]); $fatal;
        end

        // Check RAND_LANE in R5 in range 0..7
        if (uut.rf_inst.regs[5] > 32'd7) begin
            $display("[FAIL] R5 (RAND_LANE) out of range 0..7! got %d", uut.rf_inst.regs[5]); $fatal;
        end

        // Check LED_ROW0 equals R5
        if (uut.mmio_inst.led_rows[0] !== uut.rf_inst.regs[5][7:0]) begin
            $display("[FAIL] LED_ROW0 expected %d, got %d", uut.rf_inst.regs[5][7:0], uut.mmio_inst.led_rows[0]); $fatal;
        end

        $display("[PASS] SoC Top Smoke Test: Datapath, SW rs2-mux, ALU, RAM and MMIO verified!");
        $finish;
    end
endmodule
