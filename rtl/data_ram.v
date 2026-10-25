`timescale 1ns / 1ps

module data_ram (
    input  wire        clk,          // Системный такт записи
    input  wire        we,           // Разрешение записи (ram_we)
    input  wire [9:0]  addr,         // Пословный адрес (0..1023)
    input  wire [31:0] wdata,        // Записываемое 32-битное слово
    output wire [31:0] rdata         // Считанное 32-битное слово
);

    reg [31:0] ram [0:1023];
    integer i;

    initial begin
        for (i = 0; i < 1024; i = i + 1) begin
            ram[i] = 32'd0;
        end
    end

    // Комбинационное чтение для однотактного процессора
    assign rdata = ram[addr];

    // Синхронная запись по фронту тактового сигнала
    always @(posedge clk) begin
        if (we) begin
            ram[addr] <= wdata;
        end
    end

endmodule
