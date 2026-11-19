`timescale 1ns / 1ps

module alu (
    input  wire [31:0] a,            // Операнд A (rs1_data)
    input  wire [31:0] b,            // Операнд B (rs2_data или imm32)
    input  wire [3:0]  alu_op,       // Код операции от Control Unit
    output reg  [31:0] result,       // 32-битный результат
    output wire        z_out,        // Флаг нуля
    output wire        n_out,        // Флаг отрицательного результата
    output reg         c_out,        // Флаг переноса / заема
    output reg         v_out         // Флаг знакового переполнения
);

    wire [32:0] sum_ext;
    wire [32:0] sub_ext;

    assign sum_ext = {1'b0, a} + {1'b0, b};
    assign sub_ext = {1'b0, a} - {1'b0, b};

    always @(*) begin
        case (alu_op)
            4'b0000: begin // ADD
                result = sum_ext[31:0];
                c_out  = sum_ext[32];
                v_out  = (a[31] == b[31]) && (result[31] != a[31]);
            end
            4'b0001: begin // SUB / CMP
                result = sub_ext[31:0];
                c_out  = a < b; // заем
                v_out  = (a[31] != b[31]) && (result[31] != a[31]);
            end
            4'b0010: begin // AND
                result = a & b;
                c_out  = 1'b0;
                v_out  = 1'b0;
            end
            4'b0011: begin // OR
                result = a | b;
                c_out  = 1'b0;
                v_out  = 1'b0;
            end
            4'b0100: begin // XOR
                result = a ^ b;
                c_out  = 1'b0;
                v_out  = 1'b0;
            end
            4'b0101: begin // SHL
                result = a << b[4:0];
                c_out  = 1'b0;
                v_out  = 1'b0;
            end
            4'b0110: begin // SHR (логический)
                result = a >> b[4:0];
                c_out  = 1'b0;
                v_out  = 1'b0;
            end
            4'b0111: begin // COLLISION_CHK: 1 если (a & b) != 0, иначе 0
                result = ((a & b) != 32'd0) ? 32'd1 : 32'd0;
                c_out  = 1'b0;
                v_out  = 1'b0;
            end
            default: begin
                result = a + b;
                c_out  = 1'b0;
                v_out  = 1'b0;
            end
        endcase
    end

    assign z_out = (result == 32'd0);
    assign n_out = result[31];

endmodule
