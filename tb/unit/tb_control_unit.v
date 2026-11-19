`timescale 1ns / 1ps

module tb_control_unit;
    reg  [5:0] opcode;
    wire [3:0] alu_op;
    wire       alu_b_sel;
    wire       reg_we;
    wire       mem_re;
    wire       mem_we;
    wire [1:0] wb_sel;
    wire       flags_we;
    wire [2:0] branch_type;
    wire       is_jump;
    wire       is_jr;
    wire       is_halt;

    control_unit uut (
        .opcode(opcode),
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

    initial begin
        // Check ADD
        opcode = 6'h01; #10;
        if (reg_we !== 1 || flags_we !== 1 || alu_b_sel !== 0 || wb_sel !== 2'b00 || mem_re !== 0 || is_jr !== 0) begin
            $display("[FAIL] Control unit ADD mismatch!"); $fatal;
        end

        // Check LW
        opcode = 6'h0A; #10;
        if (reg_we !== 1 || alu_b_sel !== 1 || wb_sel !== 2'b01 || mem_re !== 1 || mem_we !== 0) begin
            $display("[FAIL] Control unit LW mismatch!"); $fatal;
        end

        // Check SW
        opcode = 6'h0B; #10;
        if (mem_we !== 1 || reg_we !== 0 || alu_b_sel !== 1) begin
            $display("[FAIL] Control unit SW mismatch!"); $fatal;
        end

        // Check CMP
        opcode = 6'h08; #10;
        if (reg_we !== 0 || flags_we !== 1 || alu_op !== 4'b0001) begin
            $display("[FAIL] Control unit CMP mismatch!"); $fatal;
        end

        // Check RAND_LANE
        opcode = 6'h12; #10;
        if (reg_we !== 1 || wb_sel !== 2'b10) begin
            $display("[FAIL] Control unit RAND_LANE mismatch!"); $fatal;
        end

        // Check JAL
        opcode = 6'h11; #10;
        if (is_jump !== 1 || reg_we !== 1 || wb_sel !== 2'b11) begin
            $display("[FAIL] Control unit JAL mismatch!"); $fatal;
        end

        // Check JR
        opcode = 6'h13; #10;
        if (is_jr !== 1 || reg_we !== 0 || mem_we !== 0) begin
            $display("[FAIL] Control unit JR mismatch!"); $fatal;
        end

        // Check COLLISION_CHK
        opcode = 6'h14; #10;
        if (alu_op !== 4'b0111 || reg_we !== 1 || flags_we !== 1 || alu_b_sel !== 0) begin
            $display("[FAIL] Control unit COLLISION_CHK mismatch!"); $fatal;
        end

        // Check HALT
        opcode = 6'h3F; #10;
        if (is_halt !== 1) begin
            $display("[FAIL] Control unit HALT mismatch!"); $fatal;
        end

        $display("[PASS] Module Control Unit: all opcodes truth table verified!");
        $finish;
    end
endmodule
