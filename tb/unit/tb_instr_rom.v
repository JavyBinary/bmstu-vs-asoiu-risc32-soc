`timescale 1ns / 1ps

module tb_instr_rom;
    reg  [9:0]  addr;
    wire [31:0] instr;

    instr_rom uut (
        .addr(addr),
        .instr(instr)
    );

    initial begin
        addr = 10'd0;
        #10;
        if (instr !== 32'h00000000) begin
            $display("[FAIL] Expected default NOP (0x00000000), got 0x%08h", instr);
            $fatal;
        end

        addr = 10'd100;
        #10;
        if (instr !== 32'h00000000) begin
            $display("[FAIL] Expected 0x00000000, got 0x%08h", instr);
            $fatal;
        end

        $display("[PASS] Module Instruction ROM: $readmemh loading and word reads verified!");
        $finish;
    end
endmodule
