`timescale 1ns / 1ps

module mmio_controller #(
    parameter CLKS_PER_BIT = 16,     // Период одного бита UART в тактах clk
    parameter TIMER_PERIOD = 50000   // Тактов между игровыми кадрами
)(
    input  wire        clk,
    input  wire        rst_n,
    input  wire        sel,          // mmio_sel
    input  wire        re,           // mmio_re (активен только при LW)
    input  wire        we,           // mmio_we (активен только при SW)
    input  wire [3:0]  addr,         // mmio_addr (0x0 .. 0xF)
    input  wire [31:0] wdata,
    output reg  [31:0] rdata,

    // Внешние порты
    input  wire [1:0]  btn_pins,     // [0] Left, [1] Right
    input  wire [7:0]  cfg_switches, // Аппаратные DIP-переключатели (0x100F)
    input  wire        uart_rx_pin,
    output reg         uart_tx_pin,
    output wire [63:0] led_matrix,
    output reg  [15:0] seg7_data,    // Регистр индикации счета/уровня (0x100D)
    output reg  [7:0]  buzzer_tone   // Регистр звуковых событий (0x100E)
);

    // ==========================================
    // 1. Кнопки (0x1000, смещение 0x0)
    // ==========================================
    wire [1:0] buttons = btn_pins;

    // ==========================================
    // 2. UART RX (0x1001, смещение 0x1)
    // ==========================================
    reg [7:0]  rx_byte;
    reg        rx_ready;
    reg [2:0]  rx_state;
    reg [15:0] rx_clk_cnt;
    reg [2:0]  rx_bit_idx;
    reg [7:0]  rx_shift;

    localparam RX_IDLE  = 3'd0;
    localparam RX_START = 3'd1;
    localparam RX_DATA  = 3'd2;
    localparam RX_STOP  = 3'd3;

    // Синхронизатор входа RX
    reg rx_sync1, rx_sync2;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rx_sync1 <= 1'b1;
            rx_sync2 <= 1'b1;
        end else begin
            rx_sync1 <= uart_rx_pin;
            rx_sync2 <= rx_sync1;
        end
    end

    // Приемник UART
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rx_state   <= RX_IDLE;
            rx_clk_cnt <= 0;
            rx_bit_idx <= 0;
            rx_shift   <= 0;
            rx_byte    <= 0;
            rx_ready   <= 0;
        end else begin
            // Сброс флага готовности по факту реального чтения LW из 0x1001
            if (re && !we && (addr == 4'h1)) begin
                rx_ready <= 1'b0;
            end

            case (rx_state)
                RX_IDLE: begin
                    rx_clk_cnt <= 0;
                    rx_bit_idx <= 0;
                    if (rx_sync2 == 1'b0) begin // обнаружен стартовый бит
                        rx_state <= RX_START;
                    end
                end
                RX_START: begin
                    if (rx_clk_cnt == (CLKS_PER_BIT / 2)) begin
                        if (rx_sync2 == 1'b0) begin
                            rx_clk_cnt <= 0;
                            rx_state   <= RX_DATA;
                        end else begin
                            rx_state <= RX_IDLE;
                        end
                    end else begin
                        rx_clk_cnt <= rx_clk_cnt + 1;
                    end
                end
                RX_DATA: begin
                    if (rx_clk_cnt == CLKS_PER_BIT - 1) begin
                        rx_clk_cnt <= 0;
                        rx_shift[rx_bit_idx] <= rx_sync2;
                        if (rx_bit_idx == 3'd7) begin
                            rx_state <= RX_STOP;
                        end else begin
                            rx_bit_idx <= rx_bit_idx + 1;
                        end
                    end else begin
                        rx_clk_cnt <= rx_clk_cnt + 1;
                    end
                end
                RX_STOP: begin
                    if (rx_clk_cnt == CLKS_PER_BIT - 1) begin
                        rx_clk_cnt <= 0;
                        rx_byte    <= rx_shift;
                        rx_ready   <= 1'b1;
                        rx_state   <= RX_IDLE;
                    end else begin
                        rx_clk_cnt <= rx_clk_cnt + 1;
                    end
                end
                default: rx_state <= RX_IDLE;
            endcase
        end
    end

    // ==========================================
    // 3. UART TX (0x1002, смещение 0x2)
    // ==========================================
    reg [9:0]  tx_shift;
    reg        tx_busy;
    reg [15:0] tx_clk_cnt;
    reg [3:0]  tx_bit_idx;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            uart_tx_pin <= 1'b1;
            tx_busy     <= 1'b0;
            tx_clk_cnt  <= 0;
            tx_bit_idx  <= 0;
            tx_shift    <= 10'h3FF;
        end else begin
            if (sel && we && (addr == 4'h2) && !tx_busy) begin
                // Старт передачи: {stop_bit=1, data[7:0], start_bit=0}
                tx_shift    <= {1'b1, wdata[7:0], 1'b0};
                tx_busy     <= 1'b1;
                tx_clk_cnt  <= 0;
                tx_bit_idx  <= 0;
                uart_tx_pin <= 1'b0; // start bit
            end else if (tx_busy) begin
                if (tx_clk_cnt == CLKS_PER_BIT - 1) begin
                    tx_clk_cnt <= 0;
                    if (tx_bit_idx == 4'd9) begin
                        tx_busy     <= 1'b0;
                        uart_tx_pin <= 1'b1;
                    end else begin
                        tx_bit_idx  <= tx_bit_idx + 1;
                        uart_tx_pin <= tx_shift[tx_bit_idx + 1];
                    end
                end else begin
                    tx_clk_cnt <= tx_clk_cnt + 1;
                end
            end else begin
                uart_tx_pin <= 1'b1;
            end
        end
    end

    // ==========================================
    // 4. Светодиодная матрица 8x8 (0x1004 .. 0x100B, смещения 0x4..0xB)
    // ==========================================
    reg [7:0] led_rows [0:7];
    integer r;

    assign led_matrix = {led_rows[7], led_rows[6], led_rows[5], led_rows[4],
                         led_rows[3], led_rows[2], led_rows[1], led_rows[0]};

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            for (r = 0; r < 8; r = r + 1) begin
                led_rows[r] <= 8'd0;
            end
        end else if (sel && we && (addr >= 4'h4 && addr <= 4'hB)) begin
            led_rows[addr - 4'h4] <= wdata[7:0];
        end
    end

    // ==========================================
    // 5. Системный таймер каденции (0x100C, смещение 0xC)
    // ==========================================
    reg [15:0] timer_cnt;
    reg        tick_flag;
    reg [15:0] prescaler;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            timer_cnt <= 16'd0;
            tick_flag <= 1'b0;
            prescaler <= TIMER_PERIOD[15:0];
        end else begin
            // Сброс флага при записи в 0x100C
            if (sel && we && (addr == 4'hC)) begin
                tick_flag <= 1'b0;
                if (wdata[31:16] != 16'd0) begin
                    prescaler <= wdata[31:16];
                end
            end else if (timer_cnt >= prescaler - 1) begin
                timer_cnt <= 16'd0;
                tick_flag <= 1'b1;
            end else begin
                timer_cnt <= timer_cnt + 1;
            end
        end
    end

    // ==========================================
    // 6. Индикация (0x100D) и звуковой порт (0x100E)
    // ==========================================
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            seg7_data   <= 16'd0;
            buzzer_tone <= 8'd0;
        end else if (sel && we) begin
            if (addr == 4'hD) begin
                seg7_data <= wdata[15:0];
            end else if (addr == 4'hE) begin
                buzzer_tone <= wdata[7:0];
            end
        end
    end

    // ==========================================
    // Мультиплексор чтения MMIO
    // ==========================================
    wire [7:0] current_led_row = (addr >= 4'h4 && addr <= 4'hB) ? led_rows[addr - 4'h4] : 8'd0;

    always @(*) begin
        case (addr)
            4'h0: rdata = {30'd0, buttons};                    // 0x1000 BTN_INPUT
            4'h1: rdata = {24'd0, rx_byte};                    // 0x1001 UART_RX_DATA
            4'h2: rdata = 32'd0;                               // 0x1002 UART_TX_DATA (WO)
            4'h3: rdata = {30'd0, tx_busy, rx_ready};          // 0x1003 UART_STATUS
            4'h4, 4'h5, 4'h6, 4'h7,
            4'h8, 4'h9, 4'hA, 4'hB: rdata = {24'd0, current_led_row}; // 0x1004..0x100B LED_ROW0..7
            4'hC: rdata = {prescaler, 15'd0, tick_flag};       // 0x100C GAME_TIMER
            4'hD: rdata = {16'd0, seg7_data};                  // 0x100D SCORE_DISP
            4'hE: rdata = {24'd0, buzzer_tone};                // 0x100E BUZZER_CTRL
            4'hF: rdata = {24'd0, cfg_switches};               // 0x100F CFG_SWITCHES
            default: rdata = 32'd0;
        endcase
    end

endmodule
