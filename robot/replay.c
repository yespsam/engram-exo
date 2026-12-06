/* Independent robot-side EXO1 reader. The host model drives a virtual chest lamp. */
#include <float.h>
#include <inttypes.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { bank_size = 2 * 1024 * 1024, header_size = 64 };

static uint32_t word(const unsigned char *p) {
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static float voltage(const unsigned char *p) {
    uint32_t value = word(p);
    float result;
    memcpy(&result, &value, sizeof(result));
    return result;
}

static uint32_t crc32(const unsigned char *data, size_t length) {
    uint32_t state = UINT32_MAX;
    for (size_t i = 0; i < length; ++i) {
        state ^= data[i];
        for (unsigned bit = 0; bit < 8; ++bit)
            state = (state >> 1) ^ ((state & 1) ? UINT32_C(0xedb88320) : 0);
    }
    return ~state;
}

static int valid_bank(const unsigned char *bank) {
    unsigned char header[header_size];
    memcpy(header, bank, sizeof(header));
    memset(header + 28, 0, 4);
    if (memcmp(header, "EXO1", 4) || header[4] != 1 || header[5] > 1 ||
        header[6] != header_size || header[7] || crc32(header, sizeof(header)) != word(bank+28))
        return 0;
    int ended = 0;
    for (size_t i = 32; i < header_size; ++i) {
        if (!header[i]) ended = 1;
        else if (ended || header[i] < 33 || header[i] > 126) return 0;
    }
    if (header[32] == 0) return 0;
    uint32_t rate = word(bank+8), count = word(bank+12), events = word(bank+16);
    uint32_t length = word(bank+20);
    if (rate < 16 || rate > 4096 || !count || length > bank_size - header_size ||
        (uint64_t)count * 4 + (uint64_t)events * 8 != length) return 0;
    const unsigned char *payload = bank + header_size;
    if (crc32(payload, length) != word(bank+24)) return 0;
    for (uint32_t i = 0; i < count; ++i)
        if (!isfinite(voltage(payload + 4*i))) return 0;
    uint32_t previous = 0;
    for (uint32_t i = 0; i < events; ++i) {
        const unsigned char *p = payload + count*4 + i*8;
        uint32_t index = word(p);
        if (index >= count || (i && index <= previous) || (p[4] != 1 && p[4] != 2) ||
            p[5] || p[6] || p[7]) return 0;
        previous = index;
    }
    for (size_t i = header_size + length; i < bank_size; ++i)
        if (bank[i] != 0xff) return 0;
    return 1;
}

int main(int argc, char **argv) {
    if ((argc != 2 && argc != 3) || (argc == 3 && strcmp(argv[2], "--trace"))) {
        fprintf(stderr, "usage: exo-robot BANK.nor [--trace]\n");
        return 2;
    }
    if (sizeof(float) != 4 || FLT_RADIX != 2 || FLT_MANT_DIG != 24) return 2;
    FILE *file = fopen(argv[1], "rb");
    if (!file) { perror("bank"); return 1; }
    unsigned char *bank = malloc(bank_size);
    if (!bank) { fclose(file); return 1; }
    size_t size = fread(bank, 1, bank_size, file);
    int complete = size == bank_size && fgetc(file) == EOF && !ferror(file);
    fclose(file);
    if (!complete || !valid_bank(bank)) {
        fputs("Cartridge rejected. No robot output emitted.\n", stderr);
        free(bank);
        return 1;
    }
    uint32_t rate = word(bank+8), samples = word(bank+12), step = rate/4;
    uint32_t frames = 0;
    const unsigned char *data = bank + header_size;
    for (uint32_t i = 0; i < samples; i += step) {
        uint32_t end = i + step < samples ? i + step : samples;
        double low = voltage(data + 4*i), high = low;
        for (uint32_t j = i+1; j < end; ++j) {
            double x = voltage(data + 4*j);
            if (x < low) low = x;
            if (x > high) high = x;
        }
        /* 0..50 microvolt peak-to-peak maps to a virtual LED duty cycle. */
        unsigned level = (unsigned)fmin(255, (high-low) * 255 / 50);
        if (argc == 3) printf("{\"sample\":%" PRIu32 ",\"chest_led\":%u}\n", i, level);
        ++frames;
    }
    printf("{\"device\":\"virtual_robot\",\"source\":\"%s\",\"samples\":%" PRIu32
           ",\"events\":%" PRIu32 ",\"frames\":%" PRIu32 ",\"payload_crc32\":\"%08" PRIx32 "\"}\n",
           bank[5] ? "recorded" : "synthetic", samples, word(bank+16), frames, word(bank+24));
    free(bank);
    return 0;
}
