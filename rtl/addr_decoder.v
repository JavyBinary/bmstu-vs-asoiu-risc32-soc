`timescale 1ns / 1ps

module addr_decoder (
    input  wire [31:0] addr,         // Адрес с выхода АЛУ alu_res[31:0]
    input  wire        mem_re,       // Сигнал чтения (LW) от Control Unit
    input  wire        mem_we,       // Сигнал записи (SW) от Control Unit
    input  wire [31:0] ram_rdata,    // Данные из RAM
    input  wire [31:0] mmio_rdata,   // Данные из MMIO
    output wire        ram_sel,      // Выбор RAM (0x0000..0x03FF)
    output wire        ram_we,       // Разрешение записи в RAM
    output wire [9:0]  ram_addr,     // Пословный адрес RAM
    output wire        mmio_sel,     // Выбор MMIO (0x1000..0x100F)
    output wire        mmio_re,      // Разрешение чтения MMIO (с побочными эффектами)
    output wire        mmio_we,      // Разрешение записи в MMIO
    output wire [3:0]  mmio_addr,    // Смещение регистра MMIO
    output reg  [31:0] read_data     // Считанные данные на MUX WB
);

    assign ram_sel   = (addr < 32'h0000_0400);
    assign ram_we    = ram_sel & mem_we;
    assign ram_addr  = addr[9:0];

    assign mmio_sel  = (addr >= 32'h0000_1000 && addr <= 32'h0000_100F);
    assign mmio_re   = mmio_sel & mem_re;
    assign mmio_we   = mmio_sel & mem_we;
    assign mmio_addr = addr[3:0];

    always @(*) begin
        if (mmio_sel) begin
            read_data = mmio_rdata;
        end else if (ram_sel) begin
            read_data = ram_rdata;
        end else begin
            read_data = 32'h0000_0000;
        end
    end

endmodule
