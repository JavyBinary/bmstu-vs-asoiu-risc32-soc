`timescale 1ns / 1ps

module lfsr_rand (
    input  wire       clk,           // Тактовый сигнал (непрерывный сдвиг)
    input  wire       rst_n,         // Сброс в ненулевое начальное зерно (0xACE1)
    output wire [2:0] rand_lane      // 3 младших бита псевдослучайного числа (0..7)
);

    reg [15:0] lfsr;

    // Полином Галуа x^16 + x^14 + x^13 + x^11 + 1 (маска 0xB400)
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            lfsr <= 16'hACE1;
        end else begin
            lfsr <= (lfsr >> 1) ^ (lfsr[0] ? 16'hB400 : 16'h0000);
        end
    end

    assign rand_lane = lfsr[2:0];

endmodule
