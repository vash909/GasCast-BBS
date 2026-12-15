/* A minimal z80pack-compatible CP/M machine. The guest sees only RAM,
 * the console and two fixed-size floppy images. */
#define _POSIX_C_SOURCE 200809L
#include "z80.h"
#include <poll.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <time.h>

enum { SECTOR = 128, TRACKS = 77, SPT = 26, SIZE = SECTOR * TRACKS * SPT };
static uint8_t ram[65536], ports[17], *disk[2];
static const char *startup;

static uint8_t load(void *ctx, uint16_t address) { return ram[address]; }
static void store(void *ctx, uint16_t address, uint8_t value) { ram[address] = value; }

static uint8_t input(z80 *cpu, uint8_t port) {
    if (port == 0) {
        struct pollfd console = {STDIN_FILENO, POLLIN, 0};
        return poll(&console, 1, 0) > 0 ? 255 : 0;
    }
    if (port == 1) {
        if (*startup) return *startup++;
        uint8_t ch;
        if (read(STDIN_FILENO, &ch, 1) != 1) _exit(0);
        return ch;
    }
    if (port == 14) return ports[14];
    return 0;
}

static void output(z80 *cpu, uint8_t port, uint8_t value) {
    if (port == 1) {
        value &= 127;
        if ((value >= 32 && value < 127) || value == 8 || value == 9 || value == 10 || value == 13)
            if (write(STDOUT_FILENO, &value, 1) != 1) _exit(0);
    }
    if (port >= 10 && port <= 16) ports[port] = value;
    if (port != 13) return;
    unsigned drive = ports[10], track = ports[11], sector = ports[12];
    unsigned dma = ports[15] + 256u * ports[16];
    ports[14] = 1;
    if (drive > 1 || track >= TRACKS || !sector || sector > SPT || dma + SECTOR > sizeof ram)
        return;
    uint8_t *record = disk[drive] + (track * SPT + sector - 1) * SECTOR;
    if (value == 0) memcpy(ram + dma, record, SECTOR);
    else if (value == 1 && drive == 1) memcpy(record, ram + dma, SECTOR);
    else return;
    ports[14] = 0;
}

int main(int argc, char **argv) {
    if (argc != 3) return 1;
    startup = !strcmp(argv[2], "basic") ? "B:\rA:BBCBASIC\r" : "";
    int fds[] = {open("system.dsk", O_RDONLY), atoi(argv[1])};
    for (int i = 0; i < 2; i++) {
        struct stat st;
        if (fstat(fds[i], &st) || st.st_size != SIZE) return 1;
        disk[i] = mmap(NULL, SIZE, i ? PROT_READ|PROT_WRITE : PROT_READ,
                       i ? MAP_SHARED : MAP_PRIVATE, fds[i], 0);
        if (disk[i] == MAP_FAILED) return 1;
        close(fds[i]);
    }
    struct rlimit limit = {60, 60};
    if (setrlimit(RLIMIT_CPU, &limit)) return 1;
    memcpy(ram, disk[0], SECTOR);
    z80 cpu = {0};
    z80_init(&cpu);
    cpu.read_byte = load;
    cpu.write_byte = store;
    cpu.port_in = input;
    cpu.port_out = output;
    const struct timespec pause = {0, 10000000};
    while (!cpu.halted) {
        unsigned long start = cpu.cyc;
        while (!cpu.halted && cpu.cyc - start < 40000) z80_step(&cpu);
        nanosleep(&pause, NULL);
    }
    return 0;
}
