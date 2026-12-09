"""SPI response faults shared by the command-level tests and file-backed bench."""
from engram.cartridge import PAGE


class FaultTransfer:
    def __init__(self, transfer, fault):
        self.transfer = transfer
        self.fault = fault
        self.last_program = None

    def __call__(self, request):
        response = self.transfer(request)
        op = request[0]
        if op == 0x02:
            self.last_program = int.from_bytes(request[1:4], "big")
        if op == 0x9f and self.fault == "wrong_jedec":
            response[-1] ^= 1
        if op == 0x05:
            if self.fault == "stuck_busy" and self.last_program is not None:
                response[1] |= 1
            if self.fault == "wel_clear":
                response[1] &= ~2
        if op == 0x03:
            if self.fault == "short_read":
                return response[:-1]
            if self.fault == "page_verify" and self.last_program is not None and len(request) == PAGE + 4:
                response[4] ^= 1
            if self.fault == "final_compare" and self.last_program == 0 and len(request) > PAGE + 4:
                response[-1] ^= 1
        return response
