`timescale 1ns / 1ps

module tb_task5_game_auto;

    localparam CLK_PERIOD   = 10;
    localparam TIMER_PERIOD = 80;  // Короткий период таймера для быстрой симуляции
    localparam TARGET_FRAMES = 120;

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

    // Статистика верификации
    integer frame_count;
    integer score;
    integer misses;
    integer basket_x;
    integer min_x, max_x;
    integer last_rand;
    reg [7:0] rand_lanes_seen;
    integer unique_lanes;
    integer i;
    reg [7:0] target_row;
    integer target_col;

    // Подсчет установленных бит в байте
    function integer popcount8(input [7:0] val);
        integer c, k;
        begin
            c = 0;
            for (k = 0; k < 8; k = k + 1) begin
                if (val[k]) c = c + 1;
            end
            popcount8 = c;
        end
    endfunction

    initial begin
        $dumpfile("wave_task5_auto.vcd");
        $dumpvars(0, tb_task5_game_auto);

        clk             = 0;
        rst_n           = 0;
        btn_pins        = 2'b00;
        uart_rx         = 1'b1;
        rand_lanes_seen = 8'h00;
        min_x           = 7;
        max_x           = 0;

        // Сброс системы
        #(CLK_PERIOD * 5);
        rst_n = 1;
        #(CLK_PERIOD * 10);

        $display("============================================================");
        $display("=== Starting Task 8 (Catch the Drop) Automated Regress ===");
        $display("Target frames to simulate: %0d", TARGET_FRAMES);

        // Главный цикл симуляции кадров
        while (1) begin
            // Ожидание каждого игрового кадра (TICK_FLAG в MMIO таймере)
            @(posedge dut.mmio_inst.tick_flag);
            // Ждем завершения вычислений кадра процессором (25 тактов clk)
            #(CLK_PERIOD * 25);

            score       = dut.ram_inst.ram[80];
            misses      = dut.ram_inst.ram[81];
            frame_count = dut.ram_inst.ram[82];
            basket_x    = dut.ram_inst.ram[83];
            last_rand   = dut.ram_inst.ram[84];

            // Отслеживание границ движения корзины
            if (basket_x < min_x) min_x = basket_x;
            if (basket_x > max_x) max_x = basket_x;

            // Проверка допустимости диапазона корзины X in [0..6]
            if (basket_x < 0 || basket_x > 6) begin
                $display("[FAIL] Basket X out of bounds: X = %0d at frame %0d!", basket_x, frame_count);
                $finish;
            end

            // Отслеживание дорожек капель RAND_LANE
            if (last_rand >= 0 && last_rand <= 7) begin
                rand_lanes_seen[last_rand] = 1'b1;
            end else begin
                $display("[FAIL] RAND_LANE produced invalid column %0d!", last_rand);
                $finish;
            end

            // Интеллектуальное управление кнопками:
            // Чередуем попытки поймать каплю и пропустить для проверки обеих веток логики
            if (frame_count < 50) begin
                // Фаза 1: Двигаем корзину к текущей капле в строке 5/6
                if (dut.mmio_inst.led_rows[5] != 8'h00 || dut.mmio_inst.led_rows[6] != 8'h00) begin
                    target_row = (dut.mmio_inst.led_rows[6] != 0) ? dut.mmio_inst.led_rows[6] : dut.mmio_inst.led_rows[5];
                    target_col = 0;
                    for (i = 0; i < 8; i = i + 1) begin
                        if (target_row[i]) target_col = i;
                    end
                    if (basket_x < target_col && basket_x < 6)
                        btn_pins = 2'b10; // Вправо
                    else if (basket_x > target_col && basket_x > 0)
                        btn_pins = 2'b01; // Влево
                    else
                        btn_pins = 2'b00;
                end else begin
                    btn_pins = 2'b00;
                end
            end else begin
                // Фаза 2: Смешанные движения для проверки граничных позиций
                if ((frame_count % 8) < 4)
                    btn_pins = 2'b01; // Сдвиг влево
                else
                    btn_pins = 2'b10; // Сдвиг вправо
            end

            // Периодический вывод лога прогресса
            if (frame_count % 20 == 0) begin
                unique_lanes = popcount8(rand_lanes_seen);
                $display("Frame %3d | Score: %2d | Misses: %2d | Basket X: %0d | Seen Lanes: %0d/8",
                         frame_count, score, misses, basket_x, unique_lanes);
            end

            // Проверка достижения целевого количества кадров
            if (frame_count >= TARGET_FRAMES) begin
                unique_lanes = popcount8(rand_lanes_seen);
                $display("\n============================================================");
                $display("--- Summary Verification Results ---");
                $display("Total Frames Simulated : %0d", frame_count);
                $display("Drops Caught (Score)   : %0d", score);
                $display("Drops Missed           : %0d", misses);
                $display("Basket Range Observed  : [%0d .. %0d] (Expected [0..6])", min_x, max_x);
                $display("Unique RAND Lanes Seen : %0d of 8 (LFSR distribution OK)", unique_lanes);
                $display("Final Basket Row7 Mask : 0x%02X", dut.mmio_inst.led_rows[7]);

                if (frame_count >= 100 && score > 0 && misses > 0 &&
                    min_x >= 0 && max_x <= 6 && (max_x - min_x) >= 2 &&
                    unique_lanes >= 4) begin
                    $display("\n[PASS] Task 8: Catch the Drop automated game logic verified!");
                    $display("Drops spawned, collisions detected, score updated, LFSR randomized.");
                    $display("============================================================\n");
                    $finish;
                end else begin
                    $display("\n[FAIL] Automated verification conditions not fully met!");
                    $finish;
                end
            end
        end
    end

    // Сторожевой таймаут
    initial begin
        #(CLK_PERIOD * TIMER_PERIOD * 300);
        $display("\n[ERROR] Simulation timeout exceeded!");
        $finish;
    end

endmodule
