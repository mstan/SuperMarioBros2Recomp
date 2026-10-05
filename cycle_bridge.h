#pragma once
#include "cyc_presentation.h"
#include "cyc_mod.h"
#include "cyc_render.h"
#include "cyc_video.h"
#include "mod_function_hooks.h"
typedef struct { uint8_t A,X,Y,S,C,Z,I,D,V,N; uint16_t PC; } CPU6502State;
extern CPU6502State smb2_cycle_cpu;
#define g_cpu smb2_cycle_cpu
#define g_ppuscroll_x (cyc_render_line_scroll_x(0))
#define g_ppuscroll_y (cyc_render_line_scroll_y(0))
uint8_t *smb2_cycle_work_ram(void);
#define g_sram (smb2_cycle_work_ram())
uint8_t mapper_peek_prg(uint16_t addr);
void smb2_cycle_sync(void);
void smb2_cycle_init(void);
bool smb2_cycle_begin(void);
bool smb2_cycle_calls_ok(void);
void smb2_cycle_commit_memory(const uint8_t ram[2048],const uint8_t work[8192]);
int smb2_cycle_register_hook(const char *id,uint16_t addr,NESModFunctionEntryCallback callback);
int ppu_renderer_set_custom_render(CycCompositorFn fn,void *user);
int ppu_renderer_background_opaque(int x,int y);
void ppu_renderer_draw_sprites_wide(uint32_t *out,int width,int x0,const uint8_t *opaque,CycSpritePlaceFn place,void *user);
void runtime_get_visible_frame_start(uint8_t *ctrl,uint8_t *x,uint8_t *y,void *a,void *b);
