`timescale 1ns / 1ps

module tb_task4_uart;

    localparam CLK_PERIOD   = 10; // 100 MHz clock
    localparam CLKS_PER_BIT = 16; // 16 clock cycles per UART bit for fast simulation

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

    // Инстанцирование SoC Top с параметрами
    soc_top #(
        .ROM_FILE("sw/task4_uart_echo.hex"),
        .CLKS_PER_BIT(CLKS_PER_BIT),
        .TIMER_PERIOD(50000)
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

    // Тактовый генератор
    always #(CLK_PERIOD / 2) clk = ~clk;

    // Буферы для приема ответа от SoC
    reg [7:0] rx_char;
    integer   rx_bit_idx;
    reg [7:0] received_bytes [0:31];
    integer   rx_count;

    // UART RX монитор тестбенча (слушает uart_tx процессора)
    initial begin
        rx_count = 0;
        forever begin
            // Ожидание стартового бита (спад 1 -> 0)
            @(negedge uart_tx);
            // Смещение к середине стартового бита
            #(CLKS_PER_BIT * CLK_PERIOD / 2);
            if (uart_tx == 1'b0) begin
                // Чтение 8 бит данных (LSB first)
                for (rx_bit_idx = 0; rx_bit_idx < 8; rx_bit_idx = rx_bit_idx + 1) begin
                    #(CLKS_PER_BIT * CLK_PERIOD);
                    rx_char[rx_bit_idx] = uart_tx;
                end
                // Переход к стоповому биту
                #(CLKS_PER_BIT * CLK_PERIOD);
                received_bytes[rx_count] = rx_char;
                rx_count = rx_count + 1;
            end
        end
    end

    // Задача передачи одного байта по UART в soc_top (порт uart_rx)
    task uart_send_byte(input [7:0] data_byte);
        integer b;
        begin
            // Стартовый бит (0)
            uart_rx = 1'b0;
            #(CLKS_PER_BIT * CLK_PERIOD);
            // 8 бит данных (LSB first)
            for (b = 0; b < 8; b = b + 1) begin
                uart_rx = data_byte[b];
                #(CLKS_PER_BIT * CLK_PERIOD);
            end
            // Стоповый бит (1)
            uart_rx = 1'b1;
            #(CLKS_PER_BIT * CLK_PERIOD);
        end
    endtask

    // Тестовые строки
    localparam TEST_LEN = 15;
    reg [7:0] test_input [0:TEST_LEN-1];
    reg [7:0] test_expected [0:TEST_LEN-1];
    integer i;
    reg match;

    initial begin
        // Инициализация тестовых данных: "Hello, iu5-51b!" -> "HELLO, IU5-51B!"
        test_input[0]  = "H"; test_expected[0]  = "H";
        test_input[1]  = "e"; test_expected[1]  = "E";
        test_input[2]  = "l"; test_expected[2]  = "L";
        test_input[3]  = "l"; test_expected[3]  = "L";
        test_input[4]  = "o"; test_expected[4]  = "O";
        test_input[5]  = ","; test_expected[5]  = ",";
        test_input[6]  = " "; test_expected[6]  = " ";
        test_input[7]  = "i"; test_expected[7]  = "I";
        test_input[8]  = "u"; test_expected[8]  = "U";
        test_input[9]  = "5"; test_expected[9]  = "5";
        test_input[10] = "-"; test_expected[10] = "-";
        test_input[11] = "5"; test_expected[11] = "5";
        test_input[12] = "1"; test_expected[12] = "1";
        test_input[13] = "b"; test_expected[13] = "B";
        test_input[14] = "!"; test_expected[14] = "!";

        // Настройка дампа временных диаграмм
        $dumpfile("wave_task4.vcd");
        $dumpvars(0, tb_task4_uart);

        // Начальные условия
        clk          = 0;
        rst_n        = 0;
        btn_pins     = 2'b00;
        cfg_switches = 8'd0;
        uart_rx      = 1'b1; // Idle состояние UART = 1

        // Сброс
        #(CLK_PERIOD * 5);
        rst_n = 1;
        #(CLK_PERIOD * 10);

        $display("=== Starting Task 13 (UART Echo Terminal) Verification ===");
        $display("Transmitting string: \"Hello, iu5-51b!\"");

        // Последовательная передача символов с ожиданием эхо-ответа
        for (i = 0; i < TEST_LEN; i = i + 1) begin
            uart_send_byte(test_input[i]);
            // Ожидание приема эхо этого символа
            while (rx_count <= i) begin
                #(CLK_PERIOD);
            end
            #(CLKS_PER_BIT * CLK_PERIOD);
        end

        // Дополнительная пауза для завершения передачи
        #(CLK_PERIOD * 50);

        // Проверка результатов
        $display("\n--- Verification Results ---");
        match = 1;
        for (i = 0; i < TEST_LEN; i = i + 1) begin
            $write("Char %2d: Sent '%c' (0x%02X) -> Received '%c' (0x%02X) [Expected '%c']",
                   i, test_input[i], test_input[i],
                   received_bytes[i], received_bytes[i],
                   test_expected[i]);
            if (received_bytes[i] !== test_expected[i]) begin
                $display(" --> MISMATCH!");
                match = 0;
            end else begin
                $display(" --> OK");
            end
        end

        $write("Full Input : \"");
        for (i = 0; i < TEST_LEN; i = i + 1) $write("%c", test_input[i]);
        $display("\"");

        $write("Full Output: \"");
        for (i = 0; i < TEST_LEN; i = i + 1) $write("%c", received_bytes[i]);
        $display("\"");

        if (match && (rx_count == TEST_LEN)) begin
            $display("\n============================================================");
            $display("[PASS] Task 13: UART Echo Terminal verified successfully!");
            $display("Input : \"Hello, iu5-51b!\"");
            $display("Output: \"HELLO, IU5-51B!\"");
            $display("============================================================\n");
            $finish;
        end else begin
            $display("\n[FAIL] Output mismatch or incomplete transmission (rx_count = %0d)!", rx_count);
            $fatal;
        end
    end

    // Сторожевой таймер (таймаут)
    initial begin
        #(CLK_PERIOD * 100000);
        $display("\n[ERROR] Simulation timeout exceeded!");
        $fatal;
    end

endmodule
