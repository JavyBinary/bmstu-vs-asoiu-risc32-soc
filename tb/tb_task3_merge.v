`timescale 1ns / 1ps

module tb_task3_merge;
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
        .ROM_FILE("sw/task3_merge.hex"),
        .CLKS_PER_BIT(16),
        .TIMER_PERIOD(1000)
    ) soc (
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
    integer i;
    reg [31:0] golden [0:9];
    reg        test_failed;

    initial begin
        // Формирование файла временных диаграмм для GTKWave
        $dumpfile("wave_task3.vcd");
        $dumpvars(0, tb_task3_merge);

        clk = 0;
        rst_n = 0;
        btn_pins = 2'b00;
        cfg_switches = 8'd0;
        uart_rx = 1;
        cycles = 0;
        test_failed = 0;

        // Инициализация эталонного массива
        golden[0] = 32'd1;
        golden[1] = 32'd2;
        golden[2] = 32'd4;
        golden[3] = 32'd5;
        golden[4] = 32'd8;
        golden[5] = 32'd9;
        golden[6] = 32'd12;
        golden[7] = 32'd15;
        golden[8] = 32'd18;
        golden[9] = 32'd20;

        // Предварительная загрузка входных массивов A и B в Data RAM
        soc.ram_inst.ram[16'h0010] = 32'd1;
        soc.ram_inst.ram[16'h0011] = 32'd5;
        soc.ram_inst.ram[16'h0012] = 32'd8;
        soc.ram_inst.ram[16'h0013] = 32'd12;
        soc.ram_inst.ram[16'h0014] = 32'd20;

        soc.ram_inst.ram[16'h0018] = 32'd2;
        soc.ram_inst.ram[16'h0019] = 32'd4;
        soc.ram_inst.ram[16'h001A] = 32'd9;
        soc.ram_inst.ram[16'h001B] = 32'd15;
        soc.ram_inst.ram[16'h001C] = 32'd18;

        #20;
        rst_n = 1;

        // Ожидание останова процессора (команда HALT)
        while (!halted && cycles < 1000) begin
            #10;
            cycles = cycles + 1;
        end

        if (!halted) begin
            $display("[FAIL] Timeout: Processor did not halt within 1000 cycles! PC=0x%03h", soc.pc_out);
            $fatal;
        end

        $display("------------------------------------------------------------------");
        $display("Task 24 (Merge Arrays) Execution Finished in %0d cycles at PC=0x%03h", cycles, soc.pc_out);
        $display("------------------------------------------------------------------");
        $display("Index | RAM Addr | Merged Value | Golden Value | Result");
        $display("------+----------+--------------+--------------+-------");

        for (i = 0; i < 10; i = i + 1) begin
            if (soc.ram_inst.ram[16'h0020 + i] !== golden[i]) begin
                $display(" [%0d]  |  0x%04h  |  %10d  |  %10d  | [MISMATCH]", 
                         i, 16'h0020 + i, soc.ram_inst.ram[16'h0020 + i], golden[i]);
                test_failed = 1;
            end else begin
                $display(" [%0d]  |  0x%04h  |  %10d  |  %10d  | [OK]", 
                         i, 16'h0020 + i, soc.ram_inst.ram[16'h0020 + i], golden[i]);
            end
        end

        // Проверка свойства монотонности: RAM[i] <= RAM[i+1]
        for (i = 0; i < 9; i = i + 1) begin
            if (soc.ram_inst.ram[16'h0020 + i] > soc.ram_inst.ram[16'h0020 + i + 1]) begin
                $display("[FAIL] Monotonicity violated at index %0d: %d > %d",
                         i, soc.ram_inst.ram[16'h0020 + i], soc.ram_inst.ram[16'h0020 + i + 1]);
                test_failed = 1;
            end
        end

        $display("------------------------------------------------------------------");
        if (test_failed) begin
            $display("[FAIL] Task 24: Array merge output verification FAILED!");
            $fatal;
        end else begin
            $display("[PASS] Task 24: Array merge verified successfully! Output matches Golden Reference.");
        end

        $finish;
    end

endmodule
