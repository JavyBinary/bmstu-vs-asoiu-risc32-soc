`timescale 1ns / 1ps

module control_unit (
    input  wire [5:0]  opcode,       // Код операции instr[31:26]
    output reg  [3:0]  alu_op,       // Код операции для АЛУ
    output reg         alu_b_sel,    // Выбор операнда B АЛУ (0: rs2, 1: imm32)
    output reg         reg_we,       // Разрешение записи в регистровый файл
    output reg         mem_re,       // Разрешение чтения памяти / MMIO (LW)
    output reg         mem_we,       // Разрешение записи в память / MMIO (SW)
    output reg  [1:0]  wb_sel,       // Источник записи в РОН (0:ALU, 1:MEM, 2:RAND, 3:PC+1)
    output reg         flags_we,     // Разрешение обновления регистра флагов NZCV
    output reg  [2:0]  branch_type,  // Тип условного перехода (0:NONE, 1:BEQ, 2:BNE, 3:BLT, 4:BGE)
    output reg         is_jump,      // Признак безусловного перехода (JMP, JAL)
    output reg         is_jr,        // Признак регистрового перехода (JR)
    output reg         is_halt       // Признак останова процессора (HALT)
);

    always @(*) begin
        // Значения по умолчанию (NOP)
        alu_op      = 4'b0000;
        alu_b_sel   = 1'b0;
        reg_we      = 1'b0;
        mem_re      = 1'b0;
        mem_we      = 1'b0;
        wb_sel      = 2'b00;
        flags_we    = 1'b0;
        branch_type = 3'b000;
        is_jump     = 1'b0;
        is_jr       = 1'b0;
        is_halt     = 1'b0;

        case (opcode)
            6'h00: begin // NOP
                // default signals
            end
            6'h01: begin // ADD
                alu_op   = 4'b0000;
                reg_we   = 1'b1;
                flags_we = 1'b1;
            end
            6'h02: begin // SUB
                alu_op   = 4'b0001;
                reg_we   = 1'b1;
                flags_we = 1'b1;
            end
            6'h03: begin // AND
                alu_op   = 4'b0010;
                reg_we   = 1'b1;
                flags_we = 1'b1;
            end
            6'h04: begin // OR
                alu_op   = 4'b0011;
                reg_we   = 1'b1;
                flags_we = 1'b1;
            end
            6'h05: begin // XOR
                alu_op   = 4'b0100;
                reg_we   = 1'b1;
                flags_we = 1'b1;
            end
            6'h06: begin // SHL
                alu_op   = 4'b0101;
                reg_we   = 1'b1;
                flags_we = 1'b1;
            end
            6'h07: begin // SHR
                alu_op   = 4'b0110;
                reg_we   = 1'b1;
                flags_we = 1'b1;
            end
            6'h08: begin // CMP
                alu_op   = 4'b0001; // SUB
                flags_we = 1'b1;
                reg_we   = 1'b0;    // Без записи
            end
            6'h09: begin // ADDI
                alu_op    = 4'b0000;
                alu_b_sel = 1'b1;   // imm32
                reg_we    = 1'b1;
                flags_we  = 1'b1;
            end
            6'h0A: begin // LW
                alu_op    = 4'b0000; // base + offset
                alu_b_sel = 1'b1;
                reg_we    = 1'b1;
                mem_re    = 1'b1;
                wb_sel    = 2'b01;   // MEM
            end
            6'h0B: begin // SW
                alu_op    = 4'b0000; // base + offset
                alu_b_sel = 1'b1;
                mem_we    = 1'b1;
            end
            6'h0C: begin // BEQ
                branch_type = 3'b001;
            end
            6'h0D: begin // BNE
                branch_type = 3'b010;
            end
            6'h0E: begin // BLT
                branch_type = 3'b011;
            end
            6'h0F: begin // BGE
                branch_type = 3'b100;
            end
            6'h10: begin // JMP
                is_jump = 1'b1;
            end
            6'h11: begin // JAL
                is_jump = 1'b1;
                reg_we  = 1'b1;
                wb_sel  = 2'b11; // PC + 1
            end
            6'h12: begin // RAND_LANE
                reg_we = 1'b1;
                wb_sel = 2'b10; // RAND
            end
            6'h13: begin // JR
                is_jr = 1'b1;
            end
            6'h14: begin // COLLISION_CHK
                alu_op   = 4'b0111;
                reg_we   = 1'b1;
                flags_we = 1'b1;
            end
            6'h3F: begin // HALT
                is_halt = 1'b1;
            end
            default: begin
                // safe default
            end
        endcase
    end

endmodule
