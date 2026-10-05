/* The widescreen profile reads the cycle machine. Speculative guest routines
 * run in isolated scopes; only their intended RAM effects are committed. */
#include "cycle_bridge.h"
#include "game_widescreen.h"
#include "hw_internal.h"
#include "cpu6502.h"
#include "mod_runtime.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
CPU6502State smb2_cycle_cpu;
static bool calls_ok;
static CycCompositorFn compositor_fn;
static void *compositor_user;
static void regs_read(void) {
    g_cpu.A=cpu.a;g_cpu.X=cpu.x;g_cpu.Y=cpu.y;g_cpu.S=cpu.s;g_cpu.PC=cpu.pc;
    g_cpu.C=cpu.c;g_cpu.Z=cpu.z;g_cpu.I=cpu.i;g_cpu.D=cpu.d;g_cpu.V=cpu.v;g_cpu.N=cpu.n;
}
static uint8_t flags(void) {
    return (uint8_t)(g_cpu.C|(g_cpu.Z<<1)|(g_cpu.I<<2)|(g_cpu.D<<3)|0x20|(g_cpu.V<<6)|(g_cpu.N<<7));
}
static void regs_write(void) {
    CycModRegs r={g_cpu.A,g_cpu.X,g_cpu.Y,g_cpu.S,flags(),g_cpu.PC};cyc_mod_set_regs(&r);
}
uint8_t *smb2_cycle_work_ram(void) {return hw_cart.wram;}
uint8_t mapper_peek_prg(uint16_t addr) {return cyc_mod_peek(addr);}
void smb2_cycle_sync(void) {cyc_presentation_sync();regs_read();}
bool smb2_cycle_begin(void) {calls_ok=cyc_mod_isolate_begin();return calls_ok;}
bool smb2_cycle_calls_ok(void) {return calls_ok;}
static void guest_call(uint16_t address) {
    if(!calls_ok)return;
    CycModRegs r={g_cpu.A,g_cpu.X,g_cpu.Y,g_cpu.S,flags(),g_cpu.PC};
    calls_ok=cyc_mod_call(address,&r);regs_read();
}
void func_827D_b1(void) {guest_call(0x827d);}
void func_88E8_b1(void) {guest_call(0x88e8);}
void func_8894_b1(void) {guest_call(0x8894);}
void func_9B1B_b1(void) {guest_call(0x9b1b);}
void func_9BB3_b1(void) {guest_call(0x9bb3);}
void func_9AB5_b1(void) {guest_call(0x9ab5);}
void func_823D_b1(void) {guest_call(0x823d);}
void smb2_cycle_commit_memory(const uint8_t ram[2048],const uint8_t work[8192]) {
    for(unsigned i=0;i<2048;i++)if(ram[i]!=g_ram[i])cyc_mod_poke((uint16_t)i,ram[i]);
    for(unsigned i=0;i<8192;i++)if(work[i]!=g_sram[i])cyc_mod_poke((uint16_t)(0x6000+i),work[i]);
}
typedef struct {NESModFunctionEntryCallback callback;uint16_t address;} Entry;
static Entry entries[8];static unsigned entry_count;
static int hook(unsigned n,uint16_t addr) {
    (void)addr;regs_read();int result=entries[n].callback(entries[n].address);regs_write();return result;
}
#define HOOK(n) static int hook##n(uint16_t addr){return hook(n,addr);}
HOOK(0) HOOK(1) HOOK(2) HOOK(3) HOOK(4) HOOK(5) HOOK(6) HOOK(7)
int smb2_cycle_register_hook(const char *id,uint16_t addr,NESModFunctionEntryCallback callback) {
    static NESModFunctionEntryCallback const callbacks[]={hook0,hook1,hook2,hook3,hook4,hook5,hook6,hook7};
    if(entry_count>=8)return 0;unsigned n=entry_count++;entries[n]=(Entry){callback,addr};
    return nes_mod_register_function_entry_plugin(id,addr,callbacks[n]);
}
static int compositor(uint32_t *out,int w,int h,int x0,const uint32_t *native,void *user) {
    (void)user;smb2_cycle_sync();return compositor_fn?compositor_fn(out,w,h,x0,native,compositor_user):0;
}
int ppu_renderer_set_custom_render(CycCompositorFn fn,void *user) {
    compositor_fn=fn;compositor_user=user;cyc_render_set_compositor(fn?compositor:NULL,NULL);return 1;
}
int ppu_renderer_background_opaque(int x,int y) {return cyc_frame_bg_opaque()[y*256+x];}
void ppu_renderer_draw_sprites_wide(uint32_t *out,int w,int x0,const uint8_t *opaque,CycSpritePlaceFn place,void *user) {
    cyc_render_sprites(out,w,240,x0,opaque,place,user);
}
void runtime_get_visible_frame_start(uint8_t *ctrl,uint8_t *x,uint8_t *y,void *a,void *b) {
    (void)a;(void)b;*ctrl=cyc_frame_lines()[0].ctrl;*x=(uint8_t)cyc_render_line_scroll_x(0);*y=(uint8_t)cyc_render_line_scroll_y(0);
}
static int nmi(uint16_t address) {(void)address;game_widescreen_post_nmi();return 0;}
void smb2_cycle_init(void) {
    smb2_cycle_sync();
    if(!nes_mod_set_function_hook_enabled("super-mario-bros-2.widescreen.nmi",1)) {
        fprintf(stderr,"[SMB2 cycle] Sprite latch hook is missing\n");abort();
    }
}
NES_MOD_CONSTRUCTOR(register_cycle_latch) {
    /* Latch after the PHP prologue, before this NMI transfers the next OAM. */
    smb2_cycle_register_hook("super-mario-bros-2.widescreen.nmi",0xeb8f,nmi);
}
