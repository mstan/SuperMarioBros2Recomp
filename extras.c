/*
 * extras.c — Super Mario Bros. 2 game-specific runner hooks
 * Implements game_extras.h (minimal stub, modeled on KirbysAdventureNESRecomp/extras.c).
 *
 * No game-specific logic yet — these are the hooks the runner links against.
 */
#include "game_extras.h"
#include "nes_runtime.h"
#include "debug_server.h"
#include "game_widescreen.h"
#include <stdio.h>
#include <string.h>

/* Globals expected by the runner framework (debug_server.c externs the watchdog
 * trio; main_runner.c assigns g_rom_path_for_extras). */
const char *g_rom_path_for_extras = NULL;
int         g_watchdog_triggered  = 0;
uint32_t    g_watchdog_frame      = 0;
const char *g_watchdog_stack_dump = "";

/* CRC32 of the ROM excluding the 16-byte iNES header.
 * Super Mario Bros. 2 (USA). */
uint32_t game_get_expected_crc32(void) { return 0x57AC67AFu; }

const char *game_get_name(void) { return "Super Mario Bros. 2"; }

void game_on_init(void) {
    debug_server_init(4370);
    game_widescreen_init();
}

void game_on_frame(uint64_t frame_count) { (void)frame_count; }

void game_post_nmi(uint64_t frame_count) { (void)frame_count; game_widescreen_post_nmi(); }

int game_handle_arg(const char *key, const char *val) {
    return game_widescreen_arg(key, val);
}

const char *game_arg_usage(void) {
    return "  --widescreen fit|16:9|21:9|32:9|off (experimental)\n"
           "  --widescreen-hud edges|center\n"
           "  --widescreen-enemies viewport|native\n"
           "  --widescreen-camera center|room-edges\n";
}

void game_run_nmi(void) { func_NMI(); }

void game_run_main(void) { func_RESET(); }

int game_dispatch_override(uint16_t addr) { (void)addr; return 0; }

uint8_t game_ram_read_hook(uint16_t pc, uint16_t addr, uint8_t val) {
    (void)pc; (void)addr;
    return val;
}

void game_fill_frame_record(void *record) { (void)record; }

int game_handle_debug_cmd(const char *cmd, int id, const char *json) {
    (void)json;
    return game_widescreen_debug(cmd, id);
}

void game_post_render(uint32_t *framebuf) { (void)framebuf; }
