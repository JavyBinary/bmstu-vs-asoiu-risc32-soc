`timescale 1ns / 1ps

module reg_file (
    input  wire        clk,          // Системный такт записи
    input  wire        rst_n,        // Сброс регистров (активный 0)
    input  wire        we,           // Разрешение записи (reg_we)
    input  wire [3:0]  rd_addr,      // Номер регистра назначения instr[25:22]
    input  wire [3:0]  rs1_addr,     // Номер первого регистра-операнда instr[21:18]
    input  wire [3:0]  rs2_addr,     // Номер второго регистра-операнда
    input  wire [31:0] wb_data,      // Данные для записи с выхода MUX WB
    output wire [31:0] rs1_data,     // Данные, прочитанные из rs1
    output wire [31:0] rs2_data      // Данные, прочитанные из rs2
);

    reg [31:0] regs [0:15];
    integer i;

    // Чтение асинхронное (комбинационное). R0 всегда равен 0.
    assign rs1_data = (rs1_addr == 4'd0) ? 32'd0 : regs[rs1_addr];
    assign rs2_data = (rs2_addr == 4'd0) ? 32'd0 : regs[rs2_addr];

    // Запись синхронная по фронту clk. Запись в R0 аппаратно запрещена.
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            for (i = 0; i < 16; i = i + 1) begin
                regs[i] <= 32'd0;
            end
        end else if (we && (rd_addr != 4'd0)) begin
            regs[rd_addr] <= wb_data;
        end
    end

endmodule
