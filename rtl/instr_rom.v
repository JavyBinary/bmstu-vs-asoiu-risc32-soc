`timescale 1ns / 1ps

module instr_rom #(
    parameter ROM_FILE = ""
)(
    input  wire [9:0]  addr,
    output wire [31:0] instr
);

    reg [31:0] rom [0:1023];

    integer i;
    initial begin
        for (i = 0; i < 1024; i = i + 1) begin
            rom[i] = 32'h00000000;
        end
        if (ROM_FILE != "") begin
            $readmemh(ROM_FILE, rom);
        end
    end

    assign instr = rom[addr];

endmodule
