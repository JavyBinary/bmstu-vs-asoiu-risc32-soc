`timescale 1ns / 1ps

module branch_logic (
    input  wire [9:0]  pc,           // Текущий счетчик команд
    input  wire [17:0] imm18,        // 18-битное смещение перехода
    input  wire [2:0]  branch_type,  // 0:NONE, 1:BEQ, 2:BNE, 3:BLT, 4:BGE
    input  wire        is_jump,      // Безусловный переход (JMP, JAL)
    input  wire        is_jr,        // Регистровый переход (JR)
    input  wire [9:0]  jr_target,    // Целевой адрес из rs1_data[9:0]
    input  wire        flag_z,       // Флаг Zero
    input  wire        flag_n,       // Флаг Negative
    input  wire        flag_c,       // Флаг Carry
    input  wire        flag_v,       // Флаг Overflow
    output wire [9:0]  next_pc,      // Адрес следующей инструкции
    output reg         branch_taken  // Сигнал совершения перехода
);

    wire [9:0] pc_plus_one;
    wire [9:0] target_pc;

    assign pc_plus_one = pc + 10'd1;
    assign target_pc   = pc_plus_one + imm18[9:0];

    always @(*) begin
        if (is_jump || is_jr) begin
            branch_taken = 1'b1;
        end else begin
            case (branch_type)
                3'b001:  branch_taken = (flag_z == 1'b1);           // BEQ
                3'b010:  branch_taken = (flag_z == 1'b0);           // BNE
                3'b011:  branch_taken = (flag_n != flag_v);          // BLT (signed)
                3'b100:  branch_taken = (flag_n == flag_v);          // BGE (signed)
                default: branch_taken = 1'b0;
            endcase
        end
    end

    assign next_pc = is_jr ? jr_target : (branch_taken ? target_pc : pc_plus_one);

endmodule
