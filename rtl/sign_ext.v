`timescale 1ns / 1ps

module sign_ext (
    input  wire [17:0] imm18,
    output wire [31:0] imm32
);

    assign imm32 = {{14{imm18[17]}}, imm18};

endmodule
