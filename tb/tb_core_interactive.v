`timescale 1ns / 1ps

// ==============================================================================
// Курсовая работа: Вычислительные средства АСОИУ (2026)
// Разработчик: Чоботов Л.К., Вариант №20
//
// Модуль: tb_core_interactive.v (Интерактивный тестбенч телеметрии ядра)
// Назначение: Пошаговая отладка процессора (Step Mode) и передача полного
//             состояния регистров, шин и флагов в Python GUI/CLI через IPC.
// ==============================================================================

module tb_core_interactive;

    localparam CLK_PERIOD   = 10;
    localparam TIMER_PERIOD = 80;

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

    integer cycles;
    integer scan_res;
    reg [255:0] cmd;
    integer arg1, arg2;
    integer i;

    // Экземпляр SoC Top
    soc_top #(
        .ROM_FILE("sw/task3_merge.hex"),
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

    // Поддержка начальной прошивки через плюс-аргумент: +ROM_FILE="..."
    reg [1024*8-1:0] plus_rom_path;

    // Процедура вывода полного снимка состояния процессора
    task print_telemetry;
        begin
            $display("CPU_TICK pc=%04X instr=%08X r0=%08X r1=%08X r2=%08X r3=%08X r4=%08X r5=%08X r6=%08X r7=%08X r8=%08X r9=%08X r10=%08X r11=%08X r12=%08X r13=%08X r14=%08X r15=%08X flags=%b%b%b%b alu=%08X mem_addr=%08X mem_we=%b mem_wdata=%08X mem_rdata=%08X halted=%b cycles=%0d",
                dut.pc_out, dut.instr,
                dut.rf_inst.regs[0],  dut.rf_inst.regs[1],
                dut.rf_inst.regs[2],  dut.rf_inst.regs[3],
                dut.rf_inst.regs[4],  dut.rf_inst.regs[5],
                dut.rf_inst.regs[6],  dut.rf_inst.regs[7],
                dut.rf_inst.regs[8],  dut.rf_inst.regs[9],
                dut.rf_inst.regs[10], dut.rf_inst.regs[11],
                dut.rf_inst.regs[12], dut.rf_inst.regs[13],
                dut.rf_inst.regs[14], dut.rf_inst.regs[15],
                dut.flags_inst.z_out, dut.flags_inst.n_out,
                dut.flags_inst.c_out, dut.flags_inst.v_out,
                dut.alu_res, dut.alu_res, dut.mem_we,
                dut.rs2_data, dut.mem_read_data,
                dut.is_halt, cycles);
            $fflush();
        end
    endtask

    // Процедура аппаратного тактирования 1 периода clk
    task clock_tick;
        begin
            if (!dut.is_halt) begin
                clk = 1'b1;
                #(CLK_PERIOD / 2);
                clk = 1'b0;
                #(CLK_PERIOD / 2);
                cycles = cycles + 1;
            end
        end
    endtask

    initial begin
        clk          = 1'b0;
        rst_n        = 1'b0;
        btn_pins     = 2'b00;
        cfg_switches = 8'd0;
        uart_rx      = 1'b1;
        cycles       = 0;

        #(CLK_PERIOD * 5);
        rst_n = 1'b1;
        #(CLK_PERIOD * 2);

        // Проверка кастомного файла ROM при старте
        if ($value$plusargs("ROM_FILE=%s", plus_rom_path)) begin
            $readmemh(plus_rom_path, dut.rom_inst.rom);
        end

        $display("CORE_INTERACTIVE_READY");
        $fflush();

        // Отправка начального состояния
        print_telemetry();

        // Главный цикл обработки команд IPC
        while (1) begin
            scan_res = $fscanf('h80000000, "%s", cmd);
            if (scan_res == 1) begin
                if (cmd == "STEP") begin
                    clock_tick();
                    print_telemetry();
                end else if (cmd == "RUN") begin
                    scan_res = $fscanf('h80000000, "%d", arg1);
                    if (scan_res == 1) begin
                        for (i = 0; i < arg1 && !dut.is_halt; i = i + 1) begin
                            clock_tick();
                        end
                        print_telemetry();
                    end
                end else if (cmd == "RESET") begin
                    rst_n = 1'b0;
                    clk = 1'b0;
                    #(CLK_PERIOD * 3);
                    rst_n = 1'b1;
                    #(CLK_PERIOD * 2);
                    cycles = 0;
                    $display("RESET_DONE");
                    $fflush();
                    print_telemetry();
                end else if (cmd == "LOAD_ROM") begin
                    scan_res = $fscanf('h80000000, "%s", cmd);
                    if (scan_res == 1) begin
                        $readmemh(cmd, dut.rom_inst.rom);
                        $display("ROM_LOAD_OK");
                        $fflush();
                    end
                end else if (cmd == "WRITE_RAM") begin
                    scan_res = $fscanf('h80000000, "%d %d", arg1, arg2);
                    if (scan_res == 2) begin
                        dut.ram_inst.ram[arg1] = arg2;
                        $display("RAM_WRITE_OK %0d %0d", arg1, arg2);
                        $fflush();
                    end
                end else if (cmd == "READ_RAM") begin
                    scan_res = $fscanf('h80000000, "%d", arg1);
                    if (scan_res == 1) begin
                        $display("RAM_VAL %0d %08X", arg1, dut.ram_inst.ram[arg1]);
                        $fflush();
                    end
                end else if (cmd == "DUMP_RAM") begin
                    scan_res = $fscanf('h80000000, "%d %d", arg1, arg2);
                    if (scan_res == 2) begin
                        $write("RAM_BLOCK %0d", arg1);
                        for (i = 0; i < arg2; i = i + 1) begin
                            $write(" %08X", dut.ram_inst.ram[arg1 + i]);
                        end
                        $write("\n");
                        $fflush();
                    end
                end else if (cmd == "QUIT" || cmd == "EXIT") begin
                    $display("EXIT_CONFIRMED");
                    $fflush();
                    $finish;
                end
            end
        end
    end

endmodule
