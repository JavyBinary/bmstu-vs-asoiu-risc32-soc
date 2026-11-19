`timescale 1ns / 1ps

module tb_alu;
    reg         clk;
    reg         rst_n;
    reg         flags_we;
    reg  [31:0] a;
    reg  [31:0] b;
    reg  [3:0]  alu_op;
    wire [31:0] result;
    wire        z_out, n_out, c_out, v_out;
    wire        reg_z, reg_n, reg_c, reg_v;

    alu alu_inst (
        .a(a),
        .b(b),
        .alu_op(alu_op),
        .result(result),
        .z_out(z_out),
        .n_out(n_out),
        .c_out(c_out),
        .v_out(v_out)
    );

    flags_reg flags_inst (
        .clk(clk),
        .rst_n(rst_n),
        .we(flags_we),
        .z_in(z_out),
        .n_in(n_out),
        .c_in(c_out),
        .v_in(v_out),
        .z_out(reg_z),
        .n_out(reg_n),
        .c_out(reg_c),
        .v_out(reg_v)
    );

    always #5 clk = ~clk;

    initial begin
        clk = 0;
        rst_n = 0;
        flags_we = 0;
        a = 0;
        b = 0;
        alu_op = 0;

        #15;
        rst_n = 1;
        flags_we = 1;

        // 1. ADD: 10 + 20 = 30
        a = 32'd10; b = 32'd20; alu_op = 4'b0000;
        #10;
        if (result !== 32'd30 || z_out !== 0 || n_out !== 0) begin
            $display("[FAIL] ADD 10+20 failed! result=%d", result);
            $fatal;
        end

        // 2. SUB: 20 - 20 = 0 -> Z=1
        a = 32'd20; b = 32'd20; alu_op = 4'b0001;
        #10;
        if (result !== 32'd0 || z_out !== 1) begin
            $display("[FAIL] SUB 20-20=0 failed! result=%d, z=%b", result, z_out);
            $fatal;
        end

        // 3. SUB: 5 - 10 = -5 -> N=1
        a = 32'd5; b = 32'd10; alu_op = 4'b0001;
        #10;
        if (result !== -32'd5 || n_out !== 1) begin
            $display("[FAIL] SUB 5-10 failed! result=%d, n=%b", result, n_out);
            $fatal;
        end

        // 4. ADD Overflow: 0x7FFFFFFF + 1 -> V=1, N=1
        a = 32'h7FFFFFFF; b = 32'd1; alu_op = 4'b0000;
        #10;
        if (v_out !== 1 || n_out !== 1) begin
            $display("[FAIL] Overflow V test failed! v=%b, n=%b", v_out, n_out);
            $fatal;
        end

        // 5. AND, OR, XOR
        a = 32'hFF00FF00; b = 32'h0F0F0F0F;
        alu_op = 4'b0010; // AND
        #10;
        if (result !== 32'h0F000F00) begin
            $display("[FAIL] AND failed! 0x%08h", result);
            $fatal;
        end
        alu_op = 4'b0011; // OR
        #10;
        if (result !== 32'hFF0FFF0F) begin
            $display("[FAIL] OR failed! 0x%08h", result);
            $fatal;
        end
        alu_op = 4'b0100; // XOR
        #10;
        if (result !== 32'hF00FF00F) begin
            $display("[FAIL] XOR failed! 0x%08h", result);
            $fatal;
        end

        // 6. SHL, SHR
        a = 32'd1; b = 32'd4;
        alu_op = 4'b0101; // SHL
        #10;
        if (result !== 32'd16) begin
            $display("[FAIL] SHL 1<<4 failed! %d", result);
            $fatal;
        end
        a = 32'd32; b = 32'd3;
        alu_op = 4'b0110; // SHR
        #10;
        if (result !== 32'd4) begin
            $display("[FAIL] SHR 32>>3 failed! %d", result);
            $fatal;
        end

        // 6.5 COLLISION_CHK (4'b0111)
        a = 32'h00000018; b = 32'h00000010; alu_op = 4'b0111; // hit
        #10;
        if (result !== 32'd1 || z_out !== 0) begin
            $display("[FAIL] COLLISION_CHK hit failed! res=%d z=%b", result, z_out);
            $fatal;
        end
        a = 32'h00000018; b = 32'h00000004; alu_op = 4'b0111; // miss
        #10;
        if (result !== 32'd0 || z_out !== 1) begin
            $display("[FAIL] COLLISION_CHK miss failed! res=%d z=%b", result, z_out);
            $fatal;
        end

        // 7. Verify flags_reg saved the last flags (Z=1 from miss above, keep testing we=0)
        a = 32'd10; b = 32'd20; alu_op = 4'b0000; // Z=0
        #10;
        flags_we = 0;
        a = 32'd100; b = 32'd100; alu_op = 4'b0001; // would produce Z=1
        #10;
        if (reg_z !== 0) begin
            $display("[FAIL] Flags reg updated while we=0!");
            $fatal;
        end

        $display("[PASS] Modules ALU and FlagsReg: arithmetic, logic, and NZCV flags verified!");
        $finish;
    end
endmodule
