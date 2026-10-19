`timescale 1ns / 1ps

module flags_reg (
    input  wire clk,
    input  wire rst_n,
    input  wire we,
    input  wire z_in,
    input  wire n_in,
    input  wire c_in,
    input  wire v_in,
    output reg  z_out,
    output reg  n_out,
    output reg  c_out,
    output reg  v_out
);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            z_out <= 1'b0;
            n_out <= 1'b0;
            c_out <= 1'b0;
            v_out <= 1'b0;
        end else if (we) begin
            z_out <= z_in;
            n_out <= n_in;
            c_out <= c_in;
            v_out <= v_in;
        end
    end

endmodule
