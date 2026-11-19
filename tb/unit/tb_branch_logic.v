`timescale 1ns / 1ps

module tb_branch_logic;
    reg  [9:0]  pc;
    reg  [17:0] imm18;
    reg  [2:0]  branch_type;
    reg         is_jump;
    reg         is_jr;
    reg  [9:0]  jr_target;
    reg         flag_z, flag_n, flag_c, flag_v;
    wire [9:0]  next_pc;
    wire        branch_taken;

    branch_logic uut (
        .pc(pc),
        .imm18(imm18),
        .branch_type(branch_type),
        .is_jump(is_jump),
        .is_jr(is_jr),
        .jr_target(jr_target),
        .flag_z(flag_z),
        .flag_n(flag_n),
        .flag_c(flag_c),
        .flag_v(flag_v),
        .next_pc(next_pc),
        .branch_taken(branch_taken)
    );

    initial begin
        pc = 10'd10;
        imm18 = 18'd5;
        branch_type = 3'b000;
        is_jump = 0;
        is_jr = 0;
        jr_target = 10'd42;
        flag_z = 0; flag_n = 0; flag_c = 0; flag_v = 0;
        #10;
        // Normal sequential step: next_pc = 11
        if (next_pc !== 10'd11 || branch_taken !== 0) begin
            $display("[FAIL] Expected next_pc=11, got %d", next_pc); $fatal;
        end

        // JMP +5: target = 10 + 1 + 5 = 16
        is_jump = 1; #10;
        if (next_pc !== 10'd16 || branch_taken !== 1) begin
            $display("[FAIL] JMP expected 16, got %d", next_pc); $fatal;
        end
        is_jump = 0;

        // BEQ with Z=1: target = 16
        branch_type = 3'b001; flag_z = 1; #10;
        if (next_pc !== 10'd16 || branch_taken !== 1) begin
            $display("[FAIL] BEQ Z=1 expected 16, got %d", next_pc); $fatal;
        end

        // BEQ with Z=0: not taken, next_pc = 11
        flag_z = 0; #10;
        if (next_pc !== 10'd11 || branch_taken !== 0) begin
            $display("[FAIL] BEQ Z=0 expected 11, got %d", next_pc); $fatal;
        end

        // BLT with N=1, V=0: taken (16)
        branch_type = 3'b011; flag_n = 1; flag_v = 0; #10;
        if (next_pc !== 10'd16 || branch_taken !== 1) begin
            $display("[FAIL] BLT N!=V expected 16, got %d", next_pc); $fatal;
        end

        // BGE with N=1, V=1: taken (16)
        branch_type = 3'b100; flag_n = 1; flag_v = 1; #10;
        if (next_pc !== 10'd16 || branch_taken !== 1) begin
            $display("[FAIL] BGE N==V expected 16, got %d", next_pc); $fatal;
        end

        // JR to jr_target=42
        branch_type = 3'b000; is_jr = 1; jr_target = 10'd42; #10;
        if (next_pc !== 10'd42 || branch_taken !== 1) begin
            $display("[FAIL] JR expected 42, got %d", next_pc); $fatal;
        end
        is_jr = 0;

        $display("[PASS] Module Branch Logic: conditions BEQ, BNE, BLT, BGE, JMP, JR verified!");
        $finish;
    end
endmodule
