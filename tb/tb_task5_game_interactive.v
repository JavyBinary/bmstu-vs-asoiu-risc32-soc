`timescale 1ns / 1ps

module tb_task5_game_interactive;

    localparam CLK_PERIOD   = 10;
    localparam TIMER_PERIOD = 80; // 80 тактов на кадр для быстрой реакции

    reg        clk;
    reg        rst_n;
    reg  [1:0] btn_pins;
    reg        uart_rx;
    wire       uart_tx;
    wire [63:0] led_matrix;
    wire       halted;

    // Инстанцирование SoC Top
    soc_top #(
        .ROM_FILE("sw/task5_catch_drop.hex"),
        .CLKS_PER_BIT(16),
        .TIMER_PERIOD(TIMER_PERIOD)
    ) dut (
        .clk(clk),
        .rst_n(rst_n),
        .btn_pins(btn_pins),
        .uart_rx(uart_rx),
        .uart_tx(uart_tx),
        .led_matrix(led_matrix),
        .halted(halted)
    );

    // Тактовый генератор
    always #(CLK_PERIOD / 2) clk = ~clk;

    integer frame_count;
    integer score;
    integer misses;
    integer basket_x;
    integer last_rand;
    integer btn_code;
    integer scan_status;
    integer custom_ticks;

    initial begin
        clk             = 0;
        rst_n           = 0;
        btn_pins        = 2'b00;
        uart_rx         = 1'b1;
        btn_code        = 0;

        // Сброс системы
        #(CLK_PERIOD * 5);
        rst_n = 1;
        #(CLK_PERIOD * 10);

        // Настройка делителя скорости капель из командной строки (+DROP_TICKS=N)
        if ($value$plusargs("DROP_TICKS=%d", custom_ticks)) begin
            dut.ram_inst.ram[86] = custom_ticks;
            dut.ram_inst.ram[87] = custom_ticks;
        end

        $display("BRIDGE_READY");
        $fflush();

        // Бесконечный цикл синхронизации с Python-мостом
        forever begin
            // Ожидание тика кадра от аппаратного таймера MMIO
            @(posedge dut.mmio_inst.tick_flag);
            // Ждем завершения расчета кадра ядром
            #(CLK_PERIOD * 25);

            score       = dut.ram_inst.ram[80];
            misses      = dut.ram_inst.ram[81];
            frame_count = dut.ram_inst.ram[82];
            basket_x    = dut.ram_inst.ram[83];
            last_rand   = dut.ram_inst.ram[84];

            // Отправка кадра в Python bridge (включая last_rand для визуализации ускорителя)
            $display("FRAME %0d %0d %0d %0d %0d %02X %02X %02X %02X %02X %02X %02X %02X",
                     frame_count, score, misses, basket_x, last_rand,
                     dut.mmio_inst.led_rows[0], dut.mmio_inst.led_rows[1],
                     dut.mmio_inst.led_rows[2], dut.mmio_inst.led_rows[3],
                     dut.mmio_inst.led_rows[4], dut.mmio_inst.led_rows[5],
                     dut.mmio_inst.led_rows[6], dut.mmio_inst.led_rows[7]);
            $fflush();

            // Чтение команды от Python-моста (0=нет, 1=Влево, 2=Вправо, 3=Выход, 4=Рестарт)
            scan_status = $fscanf('h80000000, "%d", btn_code);
            if (scan_status == 1) begin
                if (btn_code == 3) begin
                    $display("BRIDGE_EXIT_CONFIRMED");
                    $finish;
                end else if (btn_code == 4) begin
                    // Аппаратный рестарт по клавише 'R'
                    rst_n = 1'b0;
                    btn_pins = 2'b00;
                    #(CLK_PERIOD * 5);
                    rst_n = 1'b1;
                    #(CLK_PERIOD * 5);
                    if ($value$plusargs("DROP_TICKS=%d", custom_ticks)) begin
                        dut.ram_inst.ram[86] = custom_ticks;
                        dut.ram_inst.ram[87] = custom_ticks;
                    end
                end else begin
                    btn_pins = btn_code[1:0];
                end
            end else begin
                btn_pins = 2'b00;
            end
        end
    end

endmodule
