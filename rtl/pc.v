`timescale 1ns / 1ps

module pc (
    input  wire        clk,        // Системный тактовый сигнал
    input  wire        rst_n,      // Сброс (активный 0)
    input  wire        en,         // Разрешение счета (!is_halt)
    input  wire [9:0]  next_pc,    // Следующий адрес команды
    output reg  [9:0]  pc_out      // Текущий адрес команды
);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            pc_out <= 10'd0;
        end else if (en) begin
            pc_out <= next_pc;
        end
    end

endmodule
