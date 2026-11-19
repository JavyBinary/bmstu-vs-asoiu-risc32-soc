`timescale 1ns / 1ps

module soc_top #(
    parameter ROM_FILE = "",
    parameter CLKS_PER_BIT = 16,
    parameter TIMER_PERIOD = 50000
)(
    input  wire        clk,
    input  wire        rst_n,
    input  wire [1:0]  btn_pins,
    input  wire [7:0]  cfg_switches,
    input  wire        uart_rx,
    output wire        uart_tx,
    output wire [63:0] led_matrix,
    output wire [15:0] seg7_data,
    output wire [7:0]  buzzer_tone,
    output wire        halted
);

    // ==========================================
    // Проводники и шины ядра
    // ==========================================
    wire [9:0]  pc_out;
    wire [9:0]  next_pc;
    wire [31:0] instr;

    // Сигналы устройства управления
    wire [3:0]  alu_op;
    wire        alu_b_sel;
    wire        reg_we;
    wire        mem_re;
    wire        mem_we;
    wire [1:0]  wb_sel;
    wire        flags_we;
    wire [2:0]  branch_type;
    wire        is_jump;
    wire        is_jr;
    wire        is_halt;

    assign halted = is_halt;
    wire   pc_en  = !is_halt;

    // ==========================================
    // 1. Счетчик команд (PC)
    // ==========================================
    pc pc_inst (
        .clk(clk),
        .rst_n(rst_n),
        .en(pc_en),
        .next_pc(next_pc),
        .pc_out(pc_out)
    );

    // ==========================================
    // 2. Память инструкций (ROM)
    // ==========================================
    instr_rom #(
        .ROM_FILE(ROM_FILE)
    ) rom_inst (
        .addr(pc_out),
        .instr(instr)
    );

    // ==========================================
    // 3. Устройство управления (Control Unit)
    // ==========================================
    control_unit cu_inst (
        .opcode(instr[31:26]),
        .alu_op(alu_op),
        .alu_b_sel(alu_b_sel),
        .reg_we(reg_we),
        .mem_re(mem_re),
        .mem_we(mem_we),
        .wb_sel(wb_sel),
        .flags_we(flags_we),
        .branch_type(branch_type),
        .is_jump(is_jump),
        .is_jr(is_jr),
        .is_halt(is_halt)
    );

    // ==========================================
    // 4. Регистровый файл и мультиплексор rs2 для SW
    // ==========================================
    wire [3:0] rf_rs2_addr = mem_we ? instr[25:22] : instr[17:14];
    reg  [31:0] wb_data;
    wire [31:0] rs1_data;
    wire [31:0] rs2_data;

    reg_file rf_inst (
        .clk(clk),
        .rst_n(rst_n),
        .we(reg_we),
        .rd_addr(instr[25:22]),
        .rs1_addr(instr[21:18]),
        .rs2_addr(rf_rs2_addr),
        .wb_data(wb_data),
        .rs1_data(rs1_data),
        .rs2_data(rs2_data)
    );

    // ==========================================
    // 5. Расширение знака (Sign Extension)
    // ==========================================
    wire [31:0] imm32;
    sign_ext sign_ext_inst (
        .imm18(instr[17:0]),
        .imm32(imm32)
    );

    // ==========================================
    // 6. АЛУ и Регистр флагов
    // ==========================================
    wire [31:0] alu_op_b = alu_b_sel ? imm32 : rs2_data;
    wire [31:0] alu_res;
    wire        alu_z, alu_n, alu_c, alu_v;
    wire        flag_z, flag_n, flag_c, flag_v;

    alu alu_inst (
        .a(rs1_data),
        .b(alu_op_b),
        .alu_op(alu_op),
        .result(alu_res),
        .z_out(alu_z),
        .n_out(alu_n),
        .c_out(alu_c),
        .v_out(alu_v)
    );

    flags_reg flags_inst (
        .clk(clk),
        .rst_n(rst_n),
        .we(flags_we),
        .z_in(alu_z),
        .n_in(alu_n),
        .c_in(alu_c),
        .v_in(alu_v),
        .z_out(flag_z),
        .n_out(flag_n),
        .c_out(flag_c),
        .v_out(flag_v)
    );

    // ==========================================
    // 7. Логика переходов (Branch Logic)
    // ==========================================
    wire branch_taken;
    branch_logic branch_inst (
        .pc(pc_out),
        .imm18(instr[17:0]),
        .branch_type(branch_type),
        .is_jump(is_jump),
        .is_jr(is_jr),
        .jr_target(rs1_data[9:0]),
        .flag_z(flag_z),
        .flag_n(flag_n),
        .flag_c(flag_c),
        .flag_v(flag_v),
        .next_pc(next_pc),
        .branch_taken(branch_taken)
    );

    // ==========================================
    // 8. Аппаратный ускоритель RAND_LANE (LFSR)
    // ==========================================
    wire [2:0] rand_lane;
    lfsr_rand lfsr_inst (
        .clk(clk),
        .rst_n(rst_n),
        .rand_lane(rand_lane)
    );

    // ==========================================
    // 9. Подсистема памяти и MMIO
    // ==========================================
    wire [31:0] ram_rdata;
    wire [31:0] mmio_rdata;
    wire        ram_sel, ram_we;
    wire [9:0]  ram_addr;
    wire        mmio_sel, mmio_re, mmio_we;
    wire [3:0]  mmio_addr;
    wire [31:0] mem_read_data;

    addr_decoder addr_dec_inst (
        .addr(alu_res),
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
        .read_data(mem_read_data)
    );

    data_ram ram_inst (
        .clk(clk),
        .we(ram_we),
        .addr(ram_addr),
        .wdata(rs2_data),
        .rdata(ram_rdata)
    );

    mmio_controller #(
        .CLKS_PER_BIT(CLKS_PER_BIT),
        .TIMER_PERIOD(TIMER_PERIOD)
    ) mmio_inst (
        .clk(clk),
        .rst_n(rst_n),
        .sel(mmio_sel),
        .re(mmio_re),
        .we(mmio_we),
        .addr(mmio_addr),
        .wdata(rs2_data),
        .rdata(mmio_rdata),
        .btn_pins(btn_pins),
        .cfg_switches(cfg_switches),
        .uart_rx_pin(uart_rx),
        .uart_tx_pin(uart_tx),
        .led_matrix(led_matrix),
        .seg7_data(seg7_data),
        .buzzer_tone(buzzer_tone)
    );

    // ==========================================
    // 10. Мультиплексор обратной записи (WriteBack MUX)
    // ==========================================
    wire [9:0] pc_plus_one = pc_out + 10'd1;

    always @(*) begin
        case (wb_sel)
            2'b00: wb_data = alu_res;
            2'b01: wb_data = mem_read_data;
            2'b10: wb_data = {29'd0, rand_lane};
            2'b11: wb_data = {22'd0, pc_plus_one};
        endcase
    end

endmodule
