`timescale 1ns / 1ps

module tb_lfsr;
    reg        clk;
    reg        rst_n;
    wire [2:0] rand_lane;

    lfsr_rand uut (
        .clk(clk),
        .rst_n(rst_n),
        .rand_lane(rand_lane)
    );

    always #5 clk = ~clk;

    integer i;
    reg [7:0] seen_lanes;

    initial begin
        clk = 0;
        rst_n = 0;
        seen_lanes = 8'd0;

        #15;
        rst_n = 1;

        for (i = 0; i < 500; i = i + 1) begin
            #10;
            if (rand_lane > 3'd7) begin
                $display("[FAIL] rand_lane out of range: %d", rand_lane);
                $fatal;
            end
            seen_lanes[rand_lane] = 1'b1;
        end

        // Ensure all 8 lanes 0..7 were produced at least once in 500 cycles
        if (seen_lanes !== 8'hFF) begin
            $display("[FAIL] Not all lanes generated! seen_lanes=0x%02h", seen_lanes);
            $fatal;
        end

        $display("[PASS] Module LFSR RAND_LANE: range 0..7 and non-lockup sequence verified!");
        $finish;
    end
endmodule
