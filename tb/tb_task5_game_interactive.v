`timescale 1ns / 1ps

module tb_task5_game_interactive;

    localparam CLK_PERIOD   = 10;
    localparam TIMER_PERIOD = 220; // Достаточно для исполнения полного цикла игры за 1 кадр

    reg        clk;
    reg        rst_n;
    reg  [1:0] btn_pins;
    reg  [7:0] cfg_switches;
    reg        uart_rx;
    wire       uart_tx;
    wire [63:0] led_matrix;
    wire [15:0] seg7_data;
    wire [7:0]  buzzer_tone;
    wire       halted;

    soc_top #(
        .ROM_FILE("sw/task5_catch_drop.hex"),
        .CLKS_PER_BIT(16),
        .TIMER_PERIOD(TIMER_PERIOD)
    ) dut (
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

    always #(CLK_PERIOD / 2) clk = ~clk;

    integer frame_count;
    integer score;
    integer misses;
    integer basket_x;
    integer last_rand;
    integer combo;
    integer level;
    integer game_over;
    integer btn_code;
    integer cfg_code;
    integer scan_status;
    integer custom_ticks;
    integer init_cfg;

    task apply_custom_speed;
        begin
            // Ждем завершения стартовой инициализации RAM прошивкой (~40 тактов)
            #(CLK_PERIOD * 45);
            if ($value$plusargs("DROP_TICKS=%d", custom_ticks)) begin
                dut.ram_inst.ram[86] = custom_ticks;
                dut.ram_inst.ram[87] = custom_ticks;
            end
        end
    endtask

    initial begin
        clk          = 0;
        rst_n        = 0;
        btn_pins     = 2'b00;
        cfg_switches = 8'd0;
        uart_rx      = 1'b1;
        btn_code     = 0;
        cfg_code     = 0;

        if ($value$plusargs("CFG=%d", init_cfg)) begin
            cfg_switches = init_cfg[7:0];
        end

        #(CLK_PERIOD * 5);
        rst_n = 1;
        apply_custom_speed();

        $display("BRIDGE_READY");
        $fflush();

        forever begin
            @(posedge dut.mmio_inst.tick_flag);
            #(CLK_PERIOD * 140);

            score       = dut.ram_inst.ram[80];
            misses      = dut.ram_inst.ram[81];
            frame_count = dut.ram_inst.ram[82];
            basket_x    = dut.ram_inst.ram[83];
            last_rand   = dut.ram_inst.ram[84];
            combo       = dut.ram_inst.ram[88];
            level       = dut.ram_inst.ram[89];
            game_over   = dut.ram_inst.ram[90];

            // Формат: FRAME frame score misses bx rand combo level gameover buzzer row0..row7
            $display("FRAME %0d %0d %0d %0d %0d %0d %0d %0d %0d %02X %02X %02X %02X %02X %02X %02X %02X",
                     frame_count, score, misses, basket_x, last_rand,
                     combo, level, game_over, buzzer_tone,
                     dut.mmio_inst.led_rows[0], dut.mmio_inst.led_rows[1],
                     dut.mmio_inst.led_rows[2], dut.mmio_inst.led_rows[3],
                     dut.mmio_inst.led_rows[4], dut.mmio_inst.led_rows[5],
                     dut.mmio_inst.led_rows[6], dut.mmio_inst.led_rows[7]);
            $fflush();

            // Чтение пары "<btn_code> <cfg_switches>" от Python-моста
            scan_status = $fscanf('h80000000, "%d %d", btn_code, cfg_code);
            if (scan_status == 2) begin
                cfg_switches = cfg_code[7:0];
                if (btn_code == 3) begin
                    $display("BRIDGE_EXIT_CONFIRMED");
                    $finish;
                end else if (btn_code == 4) begin
                    rst_n = 1'b0;
                    btn_pins = 2'b00;
                    #(CLK_PERIOD * 5);
                    rst_n = 1'b1;
                    apply_custom_speed();
                end else begin
                    btn_pins = btn_code[1:0];
                end
            end else begin
                btn_pins = 2'b00;
            end
        end
    end

endmodule
