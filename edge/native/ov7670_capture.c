#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

// Bare OV7670 capture helper for Raspberry Pi 4 (BCM2711).
// Best-effort userspace GPIO polling via /dev/gpiomem. Not real-time.
// Captures one QQVGA frame by default as raw YUYV bytes to stdout.

#define BCM2711_PERI_BASE 0xFE000000
#define GPIO_BASE_OFFSET  0x200000
#define GPIO_LEN          0xB4

static volatile uint32_t *gpio_map = NULL;

static inline uint32_t gpio_read_level0(void) {
    return gpio_map[13]; // GPLEV0
}

static inline int gpio_get(int pin) {
    return (gpio_read_level0() >> pin) & 1u;
}

static int map_gpio(void) {
    int fd = open("/dev/gpiomem", O_RDONLY | O_SYNC);
    if (fd < 0) {
        perror("open /dev/gpiomem");
        return -1;
    }
    void *map = mmap(NULL, GPIO_LEN, PROT_READ, MAP_SHARED, fd, 0);
    close(fd);
    if (map == MAP_FAILED) {
        perror("mmap /dev/gpiomem");
        return -1;
    }
    gpio_map = (volatile uint32_t *)map;
    return 0;
}

static int parse_pin_list(const char *s, int *pins, int n) {
    char *copy = strdup(s);
    if (!copy) return -1;
    int i = 0;
    char *tok = strtok(copy, ",");
    while (tok && i < n) {
        pins[i++] = atoi(tok);
        tok = strtok(NULL, ",");
    }
    free(copy);
    return i == n ? 0 : -1;
}

static inline uint8_t sample_bus(const int *d, int lsb_first) {
    uint8_t v = 0;
    if (lsb_first) {
        for (int i = 0; i < 8; i++) v |= ((uint8_t)gpio_get(d[i]) & 1u) << i;
    } else {
        for (int i = 0; i < 8; i++) v |= ((uint8_t)gpio_get(d[i]) & 1u) << (7 - i);
    }
    return v;
}

static int wait_for_level(int pin, int level, int timeout_us) {
    struct timeval start, now;
    gettimeofday(&start, NULL);
    while (gpio_get(pin) != level) {
        gettimeofday(&now, NULL);
        long elapsed = (now.tv_sec - start.tv_sec) * 1000000L + (now.tv_usec - start.tv_usec);
        if (elapsed > timeout_us) return -1;
    }
    return 0;
}

static int wait_for_edge(int pin, int from, int to, int timeout_us) {
    if (wait_for_level(pin, from, timeout_us) != 0) return -1;
    if (wait_for_level(pin, to, timeout_us) != 0) return -1;
    return 0;
}

static void usage(const char *argv0) {
    fprintf(stderr,
        "Usage: %s --width 160 --height 120 --vsync 27 --href 22 --pclk 17 --d0-d7 5,6,13,19,26,16,20,21 [--lsb-first] [--frames 1] [--timeout-ms 2000]\n",
        argv0);
}

int main(int argc, char **argv) {
    int width = 160, height = 120;
    int vsync = 27, href = 22, pclk = 17;
    int d[8] = {5, 6, 13, 19, 26, 16, 20, 21};
    int lsb_first = 1;
    int frames = 1;
    int timeout_ms = 2000;

    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--width") && i + 1 < argc) width = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--height") && i + 1 < argc) height = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--vsync") && i + 1 < argc) vsync = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--href") && i + 1 < argc) href = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--pclk") && i + 1 < argc) pclk = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--d0-d7") && i + 1 < argc) {
            if (parse_pin_list(argv[++i], d, 8) != 0) { usage(argv[0]); return 2; }
        }
        else if (!strcmp(argv[i], "--lsb-first")) lsb_first = 1;
        else if (!strcmp(argv[i], "--msb-first")) lsb_first = 0;
        else if (!strcmp(argv[i], "--frames") && i + 1 < argc) frames = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--timeout-ms") && i + 1 < argc) timeout_ms = atoi(argv[++i]);
        else { usage(argv[0]); return 2; }
    }

    if (width <= 0 || height <= 0 || frames <= 0) { usage(argv[0]); return 2; }
    size_t frame_bytes = (size_t)width * (size_t)height * 2; // YUYV/RGB565
    uint8_t *buf = (uint8_t *)malloc(frame_bytes);
    if (!buf) { perror("malloc"); return 1; }

    if (map_gpio() != 0) { free(buf); return 1; }

    for (int f = 0; f < frames; f++) {
        // Wait for VSYNC rising edge (start of frame), then falling.
        if (wait_for_edge(vsync, 0, 1, timeout_ms * 1000) != 0) {
            fprintf(stderr, "timeout waiting VSYNC rising\n"); free(buf); return 1;
        }
        if (wait_for_level(vsync, 0, timeout_ms * 1000) != 0) {
            fprintf(stderr, "timeout waiting VSYNC falling\n"); free(buf); return 1;
        }

        size_t idx = 0;
        for (int row = 0; row < height; row++) {
            if (wait_for_level(href, 1, timeout_ms * 1000) != 0) {
                fprintf(stderr, "timeout waiting HREF high row %d\n", row); free(buf); return 1;
            }
            int prev_pclk = gpio_get(pclk);
            size_t row_bytes = (size_t)width * 2;
            size_t got = 0;
            struct timeval row_start, now;
            gettimeofday(&row_start, NULL);
            while (got < row_bytes) {
                int cur = gpio_get(pclk);
                if (prev_pclk == 0 && cur == 1) {
                    // Sample on rising edge. If unstable, change to falling edge.
                    buf[idx + got] = sample_bus(d, lsb_first);
                    got++;
                }
                prev_pclk = cur;
                if (gpio_get(href) == 0 && got >= row_bytes) break;
                gettimeofday(&now, NULL);
                long elapsed = (now.tv_sec - row_start.tv_sec) * 1000000L + (now.tv_usec - row_start.tv_usec);
                if (elapsed > timeout_ms * 1000) {
                    fprintf(stderr, "timeout row %d got %zu/%zu\n", row, got, row_bytes);
                    free(buf); return 1;
                }
            }
            idx += got;
            // Wait for HREF low before next row.
            (void)wait_for_level(href, 0, timeout_ms * 1000);
            if (idx > frame_bytes) break;
        }

        if (idx != frame_bytes) {
            fprintf(stderr, "short frame: %zu/%zu bytes\n", idx, frame_bytes);
            // Pad with zeros for downstream consumers.
            if (idx < frame_bytes) memset(buf + idx, 0, frame_bytes - idx);
        }
        if (fwrite(buf, 1, frame_bytes, stdout) != frame_bytes) {
            perror("fwrite"); free(buf); return 1;
        }
        fflush(stdout);
    }

    free(buf);
    return 0;
}
