`timescale 1ns / 1ps

module tb_task4_uart_interactive;

    localparam CLK_PERIOD   = 10;
    localparam CLKS_PER_BIT = 16;

    reg        clk;
    reg        rst_n;
    reg  [1:0] btn_pins;
    reg  [7:0] cfg_switches;
    reg        uart_rx;
    wire       uart_tx;
    wire [63:0] led_matrix;
    wire [15:0] seg7_data;
    wire [7:0]  buzzer_tone;
    wire       halted;

    soc_top #(
        .ROM_FILE("sw/task4_uart_echo.hex"),
        .CLKS_PER_BIT(CLKS_PER_BIT),
        .TIMER_PERIOD(50000)
    ) dut (
        .clk(clk),
        .rst_n(rst_n),
        .btn_pins(btn_pins),
        .cfg_switches(cfg_switches),
        .uart_rx(uart_rx),
        .uart_tx(uart_tx),
        .led_matrix(led_matrix),
        .seg7_data(seg7_data),
        .buzzer_tone(buzzer_tone),
        .halted(halted)
    );

    always #(CLK_PERIOD / 2) clk = ~clk;

    integer cycle_count;
    always @(posedge clk) begin
        if (!rst_n)
            cycle_count <= 0;
        else
            cycle_count <= cycle_count + 1;
    end

    // Фоновый приемник UART TX процессора
    reg [7:0] rx_char;
    reg [7:0] last_rx_byte;
    reg       rx_done_flag;
    integer   rx_end_cycle;
    integer   rx_bit_idx;

    initial begin
        rx_done_flag = 0;
        last_rx_byte = 8'd0;
        rx_end_cycle = 0;
        forever begin
            @(negedge uart_tx);
            #(CLKS_PER_BIT * CLK_PERIOD / 2);
            if (uart_tx == 1'b0) begin
                for (rx_bit_idx = 0; rx_bit_idx < 8; rx_bit_idx = rx_bit_idx + 1) begin
                    #(CLKS_PER_BIT * CLK_PERIOD);
                    rx_char[rx_bit_idx] = uart_tx;
                end
                #(CLKS_PER_BIT * CLK_PERIOD);
                last_rx_byte = rx_char;
                rx_end_cycle = cycle_count;
                rx_done_flag = 1'b1;
            end
        end
    end

    task uart_send_byte(input [7:0] data_byte);
        integer b;
        begin
            uart_rx = 1'b0;
            #(CLKS_PER_BIT * CLK_PERIOD);
            for (b = 0; b < 8; b = b + 1) begin
                uart_rx = data_byte[b];
                #(CLKS_PER_BIT * CLK_PERIOD);
            end
            uart_rx = 1'b1;
            #(CLKS_PER_BIT * CLK_PERIOD);
        end
    endtask

    integer scan_res;
    reg [255:0] cmd;
    integer arg_val;
    integer init_mode;
    integer start_cycle;

    initial begin
        clk          = 0;
        rst_n        = 0;
        btn_pins     = 2'b00;
        cfg_switches = 8'd0;
        uart_rx      = 1'b1;

        if ($value$plusargs("MODE=%d", init_mode)) begin
            cfg_switches = init_mode[7:0];
        end

        #(CLK_PERIOD * 5);
        rst_n = 1;
        #(CLK_PERIOD * 10);

        $display("UART_BRIDGE_READY");
        $fflush();

        forever begin
            scan_res = $fscanf('h80000000, "%s", cmd);
            if (scan_res == 1) begin
                if (cmd == "MODE") begin
                    scan_res = $fscanf('h80000000, "%d", arg_val);
                    if (scan_res == 1) begin
                        cfg_switches = arg_val[7:0];
                        $display("MODE_OK %0d", cfg_switches);
                        $fflush();
                    end
                end else if (cmd == "SEND") begin
                    scan_res = $fscanf('h80000000, "%d", arg_val);
                    if (scan_res == 1) begin
                        rx_done_flag = 1'b0;
                        start_cycle  = cycle_count;
                        uart_send_byte(arg_val[7:0]);
                        while (!rx_done_flag && (cycle_count - start_cycle) < 3000) begin
                            #(CLK_PERIOD);
                        end
                        if (rx_done_flag) begin
                            $display("UART_RX %02X %02X %0d",
                                     arg_val[7:0], last_rx_byte, rx_end_cycle - start_cycle);
                        end else begin
                            $display("UART_TIMEOUT %02X", arg_val[7:0]);
                        end
                        $fflush();
                    end
                end else if (cmd == "QUIT" || cmd == "EXIT") begin
                    $display("UART_EXIT");
                    $fflush();
                    $finish;
                end
            end
        end
    end

endmodule
