#pragma once
#include <stdint.h>
void game_widescreen_init(void);
void game_widescreen_post_nmi(void);
void game_widescreen_enable(int enabled);
void game_widescreen_configure(const char *aspect, const char *hud, const char *enemies, const char *camera);
int game_widescreen_arg(const char *key, const char *value);
int game_widescreen_debug(const char *cmd, int id);
#ifdef SMB2_CYCLE
#include <stdio.h>
void game_widescreen_cycle_stats(FILE *file,uint64_t frame);
#endif
