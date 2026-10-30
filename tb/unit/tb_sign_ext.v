`timescale 1ns / 1ps

module tb_sign_ext;
    reg  [17:0] imm18;
    wire [31:0] imm32;

    sign_ext uut (
        .imm18(imm18),
        .imm32(imm32)
    );

    initial begin
        // Test positive number 0x0005
        imm18 = 18'h00005;
        #10;
        if (imm32 !== 32'h00000005) begin
            $display("[FAIL] Expected 0x00000005, got 0x%08h", imm32);
            $fatal;
        end

        // Test negative number -1 (18'h3FFFF)
        imm18 = 18'h3FFFF;
        #10;
        if (imm32 !== 32'hFFFFFFFF) begin
            $display("[FAIL] Expected 0xFFFFFFFF, got 0x%08h", imm32);
            $fatal;
        end

        // Test negative number -5 (18'h3FFFB)
        imm18 = 18'h3FFFB;
        #10;
        if (imm32 !== 32'hFFFFFFFB) begin
            $display("[FAIL] Expected 0xFFFFFFFB, got 0x%08h", imm32);
            $fatal;
        end

        // Test max positive 18'h1FFFF (+131071)
        imm18 = 18'h1FFFF;
        #10;
        if (imm32 !== 32'h0001FFFF) begin
            $display("[FAIL] Expected 0x0001FFFF, got 0x%08h", imm32);
            $fatal;
        end

        // Test min negative 18'h20000 (-131072)
        imm18 = 18'h20000;
        #10;
        if (imm32 !== 32'hFFFE0000) begin
            $display("[FAIL] Expected 0xFFFE0000, got 0x%08h", imm32);
            $fatal;
        end

        $display("[PASS] Module Sign Extension: positive and negative immediates verified!");
        $finish;
    end
endmodule
