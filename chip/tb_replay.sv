`timescale 1ns/1ps
module tb_replay;
    reg clk = 0, rst = 1, start = 0, read_ready = 0, sample_ready = 0;
    reg [31:0] sample_count = 0;
    wire read_valid, sample_valid, busy, done, error;
    wire [31:0] read_addr, sample_data;
    reg [31:0] words [0:2];
    wire [31:0] read_data = words[(read_addr-64)>>2];
    exo_replay dut(.*);
    always #5 clk = ~clk;
    task tick;
        begin @(posedge clk); #1; end
    endtask
    integer i;
    initial begin
        // Raw IEEE-754 little-endian words for 1.0, -2.5 and 0.0 µV.
        words[0] = 32'h3f800000; words[1] = 32'hc0200000; words[2] = 0;
        tick; rst = 0; start = 1; tick;
        if (!error || busy) $fatal(1, "empty start");
        sample_count = 524273; tick;
        if (!error || busy) $fatal(1, "out of bank");
        sample_count = 3; tick; start = 0;
        for (i = 0; i < 3; i = i+1) begin
            tick;
            if (!read_valid || read_addr != 64+4*i) $fatal(1, "unstable address");
            read_ready = 1; tick; read_ready = 0;
            if (!sample_valid || sample_data !== words[i]) $fatal(1, "data mismatch");
            tick;
            if (!sample_valid || sample_data !== words[i] || done) $fatal(1, "backpressure");
            sample_ready = 1; tick; sample_ready = 0;
        end
        if (busy || !done) $fatal(1, "completion");
        tick;
        if (done) $fatal(1, "done pulse");
        $display("PASS: request stalls, sample backpressure, word order, bounds, completion");
        $finish;
    end
endmodule
