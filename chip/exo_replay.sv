// EXO1 replay datapath. Upstream validates the cartridge and supplies its length.
// A memory request is accepted when read_valid && read_ready. Data accompanies ready.
module exo_replay (
    input wire clk, input wire rst, input wire start,
    input wire [31:0] sample_count,
    output wire read_valid, output reg [31:0] read_addr,
    input wire read_ready, input wire [31:0] read_data,
    output wire sample_valid, input wire sample_ready, output reg [31:0] sample_data,
    output wire busy, output reg done, output reg error
);
    localparam IDLE = 2'd0, READ = 2'd1, EMIT = 2'd2;
    localparam MAX_SAMPLES = (2097152 - 64) / 4;
    reg [1:0] state;
    reg [31:0] remaining;
    assign read_valid = state == READ;
    assign sample_valid = state == EMIT;
    assign busy = state != IDLE;

    always @(posedge clk) begin
        if (rst) begin
            state <= IDLE;
            remaining <= 0;
            read_addr <= 0;
            sample_data <= 0;
            done <= 0;
            error <= 0;
        end else begin
            done <= 0;
            error <= 0;
            case (state)
                IDLE: if (start) begin
                    if (sample_count == 0 || sample_count > MAX_SAMPLES)
                        error <= 1;
                    else begin
                        read_addr <= 64;
                        remaining <= sample_count;
                        state <= READ;
                    end
                end
                READ: if (read_ready) begin
                    sample_data <= read_data;
                    state <= EMIT;
                end
                EMIT: if (sample_ready) begin
                    if (remaining == 1) begin
                        state <= IDLE;
                        done <= 1;
                    end else begin
                        remaining <= remaining - 1;
                        read_addr <= read_addr + 4;
                        state <= READ;
                    end
                end
                default: state <= IDLE;
            endcase
        end
    end
endmodule
