/* SMB2 USA's live decoded map is also its collision map. Optional room-edge
 * anchoring changes presentation and viewport loading, not the guest camera. */
#include "game_widescreen.h"
#include "smb2_symbols.h"
#ifdef SMB2_CYCLE
#include "cycle_bridge.h"
#include "smb2_coop_play.h"
#else
#include "nes_runtime.h"
#include "nes_video.h"
#include "mapper.h"
#endif
#include "mod_runtime.h"
#include "mod_function_hooks.h"
#include "mod_savestate.h"
#include "debug_server.h"
#include <stdio.h>
#include <string.h>
#include <stdlib.h>

#ifndef SMB2_CYCLE
extern uint16_t g_rts_target;
extern int g_recomp_stack_top;
#endif

#define R(name) g_ram[SMB2_##name]
#define PREFIX "super-mario-bros-2.widescreen."
static int s_enabled, s_ready, s_edges=1, s_extended=1, s_busy, s_virtual;
static int s_room_edges;
static NesAspectMode s_aspect=NES_ASPECT_FIT;
static uint64_t s_wide_frames, s_fallback_frames, s_spawns, s_latches;
static int s_camera, s_camera_y, s_seam_samples, s_seam_errors;
static int s_view_left, s_native_x0, s_hud_x;
static uint8_t s_opaque[NES_MAX_RENDER_WIDTH*240];
typedef struct { int16_t x,y; uint8_t tile,attr; } Sprite;
typedef struct { int count; Sprite sprites[64]; } Packet;
/* Every per-object field used by the basic walker family. Guest slots 5..8
 * remain available to thrown objects, projectiles and scripted actors. */
#define FIELDS(X) \
    X(ObjectXHi) X(ObjectYHi) X(ObjectXLo) X(ObjectYLo) \
    X(ObjectXVelocity) X(ObjectYVelocity) X(EnemyState) X(EnemyCollision) \
    X(ObjectAttributes) X(EnemyMovementDirection) X(EnemyVariable) \
    X(ObjectTimer1) X(ObjectType) X(ObjectAnimationTimer) X(ObjectBeingCarriedTimer) \
    X(EnemyArray_B1) X(ObjectXSubpixel) X(ObjectYSubpixel) X(ObjectLock) \
    X(ObjectProjectileTimer) X(ObjectStunTimer) X(EnemyRawDataOffset) \
    X(ObjectShakeTimer) X(ObjectTimer2) X(ObjectFlashTimer) X(EnemyHP) \
    X(EnemyArray_46E) X(EnemyArray_477) X(EnemyArray_480) X(ObjectHitbox) \
    X(EnemyArray_492) X(EnemyArray_SpawnsDoor) X(ObjectNonSticky) \
    X(ObjectXAcceleration) X(ObjectYAcceleration)
#define ENUM_FIELD(name) F_##name,
enum {FIELDS(ENUM_FIELD) FIELD_COUNT};
#define FIELD_ADDRESS(name) SMB2_##name,
static const uint16_t fields[]={FIELDS(FIELD_ADDRESS)};
#define RESIDENTS 64
typedef struct { int active; uint8_t data[FIELD_COUNT]; Packet next,display; } Resident;
typedef struct {
    Packet next[9],display[9];
    uint8_t graphics_seen[9];
    Resident resident[RESIDENTS];
    int level,area,initialized;
    uint64_t transfers,updates;
} Presentation;
static Presentation s;

/* These are generated from game.toml, never patched by hand. */
void func_827D_b1(void);
void func_88E8_b1(void);
void func_8894_b1(void);
void func_9B1B_b1(void);
void func_9BB3_b1(void);
void func_9AB5_b1(void);
void func_823D_b1(void);

static int camera(void) { return (R(ScreenBoundaryLeftHi)<<8)|R(ScreenBoundaryLeftLo); }
static int camera_y(void) { return (R(ScreenYHi)<<8)|R(ScreenYLo); }
static int object_x(int n) { return (g_ram[SMB2_ObjectXHi+n]<<8)|g_ram[SMB2_ObjectXLo+n]; }
static int gameplay(void) { return R(AreaInitialized) && R(CurrentLevelPages)<10; }
static int coop_gameplay(void) {
#ifdef SMB2_CYCLE
    return smb2_coop_play_active();
#else
    return 0;
#endif
}
static int wide_gameplay(void) { return !coop_gameplay() && s_enabled && gameplay() && R(IsHorizontalLevel) && !R(InSubspaceOrJar); }
static int view_left(int native_camera,int width) {
    int left=native_camera-(width-256)/2;
    if(!s_room_edges || !wide_gameplay())return left;
    int room_width=(R(CurrentLevelPages)+1)*256;
    if(room_width<width)return -(width-room_width)/2;
    if(left<0)return 0;
    if(left>room_width-width)return room_width-width;
    return left;
}
static int resident_x(const Resident *a) {return a->data[F_ObjectXHi]*256+a->data[F_ObjectXLo];}
static void pull(Resident *a,int slot) {for(int i=0;i<FIELD_COUNT;i++)a->data[i]=g_ram[fields[i]+slot];}
static void push(const Resident *a,int slot) {for(int i=0;i<FIELD_COUNT;i++)g_ram[fields[i]+slot]=a->data[i];}
static void packet_from_oam(Packet *p,int world_x) {
    p->count=0;
    for(int i=0;i<64;i++) {
        const uint8_t *o=g_ram+0x200+i*4;
        if(o[0]>=0xef)continue;
        Sprite *v=&p->sprites[p->count++];
        v->x=(int16_t)(world_x+(int)o[3]-128);v->y=o[0]+1;v->tile=o[1];v->attr=o[2];
    }
}
static void rts(void) {
#ifndef SMB2_CYCLE
    uint8_t lo=g_ram[0x100+(uint8_t)++g_cpu.S];
    uint8_t hi=g_ram[0x100+(uint8_t)++g_cpu.S];
    g_rts_target=(uint16_t)(lo|(hi<<8));
#endif
}
static void guest_call(void (*fn)(void)) {
#ifndef SMB2_CYCLE
    /* push_all_jsr: every host-initiated call supplies a real RTS operand. */
    g_ram[0x100+g_cpu.S--]=0xff;
    g_ram[0x100+g_cpu.S--]=0xfe;
#endif
    fn();
}
static void detach_distant_walkers(void) {
    int px=(R(PlayerXHi)<<8)|R(PlayerXLo);
    for(int slot=0;slot<5;slot++) {
        int kind=g_ram[SMB2_ObjectType+slot];
        if(g_ram[SMB2_EnemyState+slot]!=1||kind<1||kind>4||
           g_ram[SMB2_ObjectBeingCarriedTimer+slot]||g_ram[SMB2_ObjectProjectileTimer+slot]||
           abs(object_x(slot)-px)<192)continue;
        int n;for(n=0;n<RESIDENTS&&s.resident[n].active;n++);
        if(n==RESIDENTS)return;
        Resident *a=&s.resident[n];memset(a,0,sizeof *a);a->active=1;pull(a,slot);
        g_ram[SMB2_EnemyState+slot]=0;s.transfers++;
        memset(&s.next[slot],0,sizeof s.next[slot]);
    }
}
static int virtual_collision_hook(uint16_t addr) {
    (void)addr;
    if(!s_virtual)return 0;
    /* Distant residents have no player contact. They return to a native
     * interaction slot before entering the player's neighborhood. */
    rts();return 1;
}
static void update_residents(void) {
    int px=R(PlayerXHi)*256+R(PlayerXLo);
    for(int n=0;n<RESIDENTS;n++) {
        Resident *a=&s.resident[n];if(!a->active)continue;
        int wx=resident_x(a),left=view_left(camera(),g_render_width);
        if(wx<left-64||wx>left+g_render_width+64) {
            int ofs=a->data[F_EnemyRawDataOffset],raw=R(RawEnemyData)|(g_ram[SMB2_RawEnemyData+1]<<8);
            if(ofs<128&&raw>=0x6000&&raw+ofs<0x8000)g_sram[raw+ofs-0x6000]&=0x7f;
            a->active=0;a->next.count=0;continue;
        }
        if(abs(wx-px)<176) {
            int slot;for(slot=0;slot<5&&g_ram[SMB2_EnemyState+slot];slot++);
            if(slot<5) {push(a,slot);a->active=0;a->next.count=0;s.transfers++;continue;}
        }
#ifdef SMB2_CYCLE
        CPU6502State saved_cpu=g_cpu;
        Resident candidate=*a;
        if(!smb2_cycle_begin())continue;
        cyc_mod_allow_isolated_hooks(true);s_busy++;s_virtual=1;
        memset(g_ram+SMB2_EnemyState,0,9);push(a,0);
        int cam=wx-128;
        R(ScreenBoundaryLeftHi)=(uint8_t)(cam>>8);R(ScreenBoundaryLeftLo)=(uint8_t)cam;
        R(ScreenBoundaryRightHi)=(uint8_t)((cam+255)>>8);R(ScreenBoundaryRightLo)=(uint8_t)(cam+255);
        R(EnemyRawDataOffset)=0xff;g_ram[0x12]=0;g_ram[0xf4]=0x40;
        if(!R(StopwatchTimer)) {if(R(ObjectTimer1))R(ObjectTimer1)--;if(R(ObjectTimer2))R(ObjectTimer2)--;}
        if(R(ObjectFlashTimer))R(ObjectFlashTimer)--;
        if(!(g_ram[0x10]&1)&&R(ObjectStunTimer))R(ObjectStunTimer)--;
        for(int i=0;i<64;i++)g_ram[0x200+i*4]=0xf8;
        g_cpu.X=0;guest_call(func_9AB5_b1);
        g_cpu.X=0;guest_call(func_823D_b1);
        bool ok=smb2_cycle_calls_ok();
        if(ok) {
            uint8_t raw=a->data[F_EnemyRawDataOffset];pull(&candidate,0);candidate.data[F_EnemyRawDataOffset]=raw;
            packet_from_oam(&candidate.next,wx);candidate.active=candidate.data[F_EnemyState]!=0;
        }
        cyc_mod_isolate_end();g_cpu=saved_cpu;s_virtual=0;s_busy--;
        if(!ok)continue;
        *a=candidate;
        if(!a->active) {
            int raw=a->data[F_EnemyRawDataOffset],raw_addr=R(RawEnemyData)|(g_ram[SMB2_RawEnemyData+1]<<8);
            if(raw<128&&raw_addr>=0x6000&&raw_addr+raw<0x8000)cyc_mod_poke((uint16_t)(raw_addr+raw),(uint8_t)(cyc_mod_peek((uint16_t)(raw_addr+raw))&0x7f));
            a->next.count=0;
        }
#else
        uint8_t ram[0x800],sram[0x2000],runtime[1024];
        int length=runtime_get_state_blob(runtime,sizeof runtime);if(length<=0)continue;
        CPU6502State cpu=g_cpu;uint16_t target=g_rts_target;
        int bail=g_bail_active,stack=g_recomp_stack_top;
        memcpy(ram,g_ram,sizeof ram);memcpy(sram,g_sram,sizeof sram);
        runtime_begin_unclocked();s_busy++;s_virtual=1;
        memset(g_ram+SMB2_EnemyState,0,9);push(a,0);
        /* Only the private screen projection changes. Collision continues
         * reading the real decoded area at the object's absolute position. */
        int cam=wx-128;
        R(ScreenBoundaryLeftHi)=(uint8_t)(cam>>8);R(ScreenBoundaryLeftLo)=(uint8_t)cam;
        R(ScreenBoundaryRightHi)=(uint8_t)((cam+255)>>8);R(ScreenBoundaryRightLo)=(uint8_t)(cam+255);
        R(EnemyRawDataOffset)=0xff;
        g_ram[0x12]=0;g_ram[0xf4]=0x40;
        if(!R(StopwatchTimer)) {if(R(ObjectTimer1))R(ObjectTimer1)--;if(R(ObjectTimer2))R(ObjectTimer2)--;}
        if(R(ObjectFlashTimer))R(ObjectFlashTimer)--;
        if(!(g_ram[0x10]&1)&&R(ObjectStunTimer))R(ObjectStunTimer)--;
        for(int i=0;i<64;i++)g_ram[0x200+i*4]=0xf8;
        g_cpu.X=0;guest_call(func_9AB5_b1);
        g_cpu.X=0;guest_call(func_823D_b1);
        uint8_t raw=a->data[F_EnemyRawDataOffset];pull(a,0);a->data[F_EnemyRawDataOffset]=raw;
        packet_from_oam(&a->next,wx);
        if(!a->data[F_EnemyState])a->active=0;
        memcpy(g_ram,ram,sizeof ram);memcpy(g_sram,sram,sizeof sram);g_cpu=cpu;
        if(!a->active) {
            int raw_addr=R(RawEnemyData)|(g_ram[SMB2_RawEnemyData+1]<<8);
            if(raw<128&&raw_addr>=0x6000&&raw_addr+raw<0x8000)g_sram[raw_addr+raw-0x6000]&=0x7f;
            a->next.count=0;
        }
        g_bail_active=bail;g_recomp_stack_top=stack;g_rts_target=target;
        s_virtual=0;s_busy--;runtime_end_unclocked();runtime_set_state_blob(runtime,length);
#endif
        s.updates++;
    }
}

/* Sample original graphics without advancing the guest, audio, or clocks.
 * Each object gets an independent packet, so extended sprites need neither
 * wrapped 8-bit X coordinates nor unused slots in the original OAM. */
static void capture_graphics(void (*fn)(void), int slot) {
#ifdef SMB2_CYCLE
    CPU6502State saved_cpu=g_cpu;Packet packet={0};
    if(!smb2_cycle_begin())return;
    int wx=object_x(slot);s_busy++;
    for(int i=0;i<64;i++)g_ram[0x200+i*4]=0xf8;
    R(SpriteTempScreenX)=128;g_ram[0xee]=0;
    guest_call(fn);bool ok=smb2_cycle_calls_ok();
    if(ok)packet_from_oam(&packet,wx);
    cyc_mod_isolate_end();g_cpu=saved_cpu;s_busy--;
    if(ok)s.next[slot]=packet;
#else
    uint8_t ram[0x800],runtime[1024];
    int length=runtime_get_state_blob(runtime,sizeof runtime);
    if (length<=0) return;
    CPU6502State cpu=g_cpu;
    int bail=g_bail_active,stack=g_recomp_stack_top;
    uint16_t target=g_rts_target;
    memcpy(ram,g_ram,sizeof ram);
    int wx=object_x(slot);
    runtime_begin_unclocked(); s_busy++;
    for (int i=0;i<64;i++) g_ram[0x200+i*4]=0xf8;
    R(SpriteTempScreenX)=128;
    g_ram[0xee]=0;
    /* Vertical clipping and object-specific invisibility remain the game's. */
    guest_call(fn);
    packet_from_oam(&s.next[slot],wx);
    memcpy(g_ram,ram,sizeof ram); g_cpu=cpu;
    g_bail_active=bail; g_recomp_stack_top=stack; g_rts_target=target;
    s_busy--; runtime_end_unclocked(); runtime_set_state_blob(runtime,length);
#endif
}
static int graphics_hook(uint16_t addr) {
    if (!wide_gameplay() || s_busy || g_cpu.X>=9) return 0;
    void (*fn)(void)=addr==SMB2_RenderSprite?func_9B1B_b1:func_9BB3_b1;
    if(addr==SMB2_RenderSprite||!s.graphics_seen[g_cpu.X]) {
        capture_graphics(fn,g_cpu.X);s.graphics_seen[g_cpu.X]=1;
    }
    return 0; /* Native graphics execute normally, with no host stack guard. */
}

static int spawn_hook(uint16_t addr) {
    (void)addr;
    if (!wide_gameplay() || s_busy) return 0;
    if(!s.initialized||s.level!=R(CurrentLevel)||s.area!=R(CurrentLevelArea)) {
        memset(&s,0,sizeof s);s.initialized=1;s.level=R(CurrentLevel);s.area=R(CurrentLevelArea);
    }
    memset(s.next,0,sizeof s.next);
    memset(s.graphics_seen,0,sizeof s.graphics_seen);
    if(s_extended) {detach_distant_walkers();update_residents();}
    if (!s_extended || R(BossBeaten)) return 0;
#ifdef SMB2_CYCLE
    CPU6502State saved_cpu=g_cpu;Presentation before=s;
    uint8_t ram[2048],work[8192],scratch[0x14],stack_page[256];uint64_t before_spawns=s_spawns;
    memcpy(scratch,g_ram,sizeof scratch);memcpy(stack_page,g_ram+0x100,sizeof stack_page);
    int left=view_left(camera(),g_render_width),first=(left-32)&~15;
    int end=left+g_render_width+32,limit=(R(CurrentLevelPages)+1)*256;
    if(first<0)first=0;if(end>limit)end=limit;
    if(!smb2_cycle_begin())return 0;
    s_busy++;
    for(int wx=first;wx<end;wx+=16) {
        detach_distant_walkers();g_ram[5]=(uint8_t)wx;g_ram[6]=(uint8_t)(wx>>8);
        int count=0;for(int n=0;n<5;n++)count+=g_ram[SMB2_EnemyState+n]!=0;
        guest_call(func_827D_b1);
        int after=0;for(int n=0;n<5;n++)after+=g_ram[SMB2_EnemyState+n]!=0;
        if(after>count)s_spawns+=(unsigned)(after-count);
    }
    bool ok=smb2_cycle_calls_ok();
    if(ok) {memcpy(ram,g_ram,sizeof ram);memcpy(work,g_sram,sizeof work);}
    cyc_mod_isolate_end();g_cpu=saved_cpu;s_busy--;
    if(ok) {
        memcpy(ram,scratch,sizeof scratch);memcpy(ram+0x100,stack_page,sizeof stack_page);
        smb2_cycle_commit_memory(ram,work);
    } else {s=before;s_spawns=before_spawns;}
#else
    CPU6502State cpu=g_cpu;
    uint8_t scratch[0x14],stack_page[256],runtime[1024];
    int length=runtime_get_state_blob(runtime,sizeof runtime);
    if (length<=0) return 0;
    memcpy(scratch,g_ram,sizeof scratch); memcpy(stack_page,g_ram+0x100,256);
    int bail=g_bail_active,stack=g_recomp_stack_top; uint16_t target=g_rts_target;
    int left=view_left(camera(),g_render_width),first=(left-32)&~15;
    int end=left+g_render_width+32,limit=(R(CurrentLevelPages)+1)*256;
    if (first<0) first=0;
    if (end>limit) end=limit;
    runtime_begin_unclocked(); s_busy++;
    for (int wx=first;wx<end;wx+=16) {
        detach_distant_walkers();
        g_ram[5]=(uint8_t)wx; g_ram[6]=(uint8_t)(wx>>8);
        /* Native initialization retains authored positions, raw-record
         * ownership, facing, per-type state and the reserved projectile slots. */
        int before=0; for(int n=0;n<5;n++) before+=g_ram[SMB2_EnemyState+n]!=0;
        guest_call(func_827D_b1);
        int after=0; for(int n=0;n<5;n++) after+=g_ram[SMB2_EnemyState+n]!=0;
        if(after>before) s_spawns+=(unsigned)(after-before);
    }
    s_busy--; runtime_end_unclocked(); runtime_set_state_blob(runtime,length);
    memcpy(g_ram,scratch,sizeof scratch); memcpy(g_ram+0x100,stack_page,256);
    g_cpu=cpu; g_bail_active=bail; g_recomp_stack_top=stack; g_rts_target=target;
#endif
    return 0; /* The native boundary check still runs, with its normal RTS. */
}

static int bounds_hook(uint16_t addr) {
    (void)addr;
    if (!wide_gameplay() || !s_extended || s_busy || g_cpu.X>=9) return 0;
#ifdef SMB2_CYCLE
    CPU6502State incoming=g_cpu,first_result;
    uint8_t ram[2048],work[8192],stack_page[256];memcpy(stack_page,g_ram+0x100,sizeof stack_page);
    uint8_t left_hi=R(ScreenBoundaryLeftHi),left_lo=R(ScreenBoundaryLeftLo);
    uint8_t right_hi=R(ScreenBoundaryRightHi),right_lo=R(ScreenBoundaryRightLo);
    int left=view_left(camera(),g_render_width),right=left+g_render_width-1;
    if(!smb2_cycle_begin())return 0;
    s_busy++;
    R(ScreenBoundaryLeftHi)=(uint8_t)(left>>8);R(ScreenBoundaryLeftLo)=(uint8_t)left;
    R(ScreenBoundaryRightHi)=(uint8_t)(right>>8);R(ScreenBoundaryRightLo)=(uint8_t)right;
    guest_call(func_88E8_b1);first_result=g_cpu;
    R(ScreenBoundaryLeftHi)=left_hi;R(ScreenBoundaryLeftLo)=left_lo;
    R(ScreenBoundaryRightHi)=right_hi;R(ScreenBoundaryRightLo)=right_lo;
    guest_call(func_8894_b1);bool ok=smb2_cycle_calls_ok();
    if(ok) {memcpy(ram,g_ram,sizeof ram);memcpy(work,g_sram,sizeof work);}
    cyc_mod_isolate_end();g_cpu=incoming;s_busy--;
    if(!ok)return 0;
    memcpy(ram+0x100,stack_page,sizeof stack_page);smb2_cycle_commit_memory(ram,work);
    g_cpu=first_result;return 1; /* The cycle hook performs the caller's RTS. */
#else
    uint8_t left_hi=R(ScreenBoundaryLeftHi),left_lo=R(ScreenBoundaryLeftLo);
    uint8_t right_hi=R(ScreenBoundaryRightHi),right_lo=R(ScreenBoundaryRightLo);
    int left=view_left(camera(),g_render_width),right=left+g_render_width-1;
    R(ScreenBoundaryLeftHi)=(uint8_t)(left>>8); R(ScreenBoundaryLeftLo)=(uint8_t)left;
    R(ScreenBoundaryRightHi)=(uint8_t)(right>>8); R(ScreenBoundaryRightLo)=(uint8_t)right;
    /* No vblank/save may observe temporary widened guest boundaries. */
    runtime_begin_unclocked();s_busy++; func_88E8_b1(); s_busy--;
    R(ScreenBoundaryLeftHi)=left_hi; R(ScreenBoundaryLeftLo)=left_lo;
    R(ScreenBoundaryRightHi)=right_hi; R(ScreenBoundaryRightLo)=right_lo;
    runtime_end_unclocked();
    /* Keep the native OAM clipping intact: wide packets draw the margins.
     * Otherwise the original byte-sized sprite X wraps into the center. */
    CPU6502State cpu=g_cpu; uint16_t target=g_rts_target;
    runtime_begin_unclocked(); guest_call(func_8894_b1); runtime_end_unclocked();
    g_cpu=cpu; g_rts_target=target;
    return 1;
#endif
}

static int map_pixel(int wx,int wy,int *palette) {
    if (wx<0 || wy<0) return -1;
    int page,x,y,meta;
    if (R(InSubspaceOrJar)) return -1;
    if (R(IsHorizontalLevel)) { page=wx/256; x=(wx&255)/16; y=wy/16; }
    else { page=wy/240; x=wx/16; y=(wy%240)/16; }
    if (page>R(CurrentLevelPages) || page>=10 || x>=16 || y>=15) return -1;
    meta=g_sram[page*240+y*16+x];
    int group=meta>>6;
    int ptr=mapper_peek_prg(SMB2_TileQuadPointersLo+group)|
            (mapper_peek_prg(SMB2_TileQuadPointersHi+group)<<8);
    int tile=mapper_peek_prg((uint16_t)(ptr+(uint8_t)(meta*4)+((wy&8)?2:0)+((wx&8)?1:0)));
    int off=((g_ppuctrl&16)?0x1000:0)+tile*16+(wy&7),bit=7-(wx&7);
    int color=((g_chr_ram[off]>>bit)&1)|(((g_chr_ram[off+8]>>bit)&1)<<1);
    *palette=color?(group*4+color):0;
    return color;
}
static int health_sprite(int slot) {
    const uint8_t *o=g_ppu_oam+slot*4;
    return o[3]==16 && o[2]==1 && (o[1]==0xb8 || o[1]==0xba) &&
           o[0]>=48 && o[0]<=96 && ((o[0]-48)&15)==0;
}
static int place_sprite(int slot,int x,int y,int *out_x,void *user) {
    (void)x;(void)y;(void)user;
    if(health_sprite(slot)) *out_x=s_hud_x;
    return 1;
}
static void draw_packet(uint32_t *out,int width,int x0,const Packet *p,int margins_only) {
    for(int i=p->count-1;i>=0;i--) {
        const Sprite *v=&p->sprites[i]; int sx=v->x-s_camera+x0;
        int tall=(g_ppuctrl&32)!=0,h=tall?16:8;
        int bank=tall?((v->tile&1)?4096:0):((g_ppuctrl&8)?4096:0);
        int tile=tall?(v->tile&254):v->tile;
        for(int y=0;y<h;y++) {
            int py=v->y+y;if(py<0||py>=240)continue;
            int row=(v->attr&128)?h-1-y:y;
            int off=bank+(tile+row/8)*16+(row&7);
            for(int x=0;x<8;x++) {
                int px=sx+x;
                if(px<0||px>=width||(margins_only&&px>=x0&&px<x0+256))continue;
                int bit=(v->attr&64)?x:7-x;
                int c=((g_chr_ram[off]>>bit)&1)|(((g_chr_ram[off+8]>>bit)&1)<<1);
                if(!c || ((v->attr&32)&&s_opaque[py*width+px]))continue;
                out[py*width+px]=g_nes_palette[g_ppu_pal[16+(v->attr&3)*4+c]&63];
            }
        }
    }
}
static int render(uint32_t *out,int width,int height,int x0,const uint32_t *native,void *user) {
    (void)native;(void)user;
    /* Subspace and jars really are one-screen rooms. Preserve their original
     * centered presentation rather than showing inaccessible scenery. */
    /* StackArea bit 7 distinguishes gameplay/transition rendering from static
     * cards. Pause swaps CHR, palettes and nametables while leaving the decoded
     * level initialized. Keep residents intact; only hand presentation back. */
    if(coop_gameplay()||!s_enabled||!gameplay()||!(R(StackArea)&0x80)||R(InSubspaceOrJar)||!(g_ppumask&8)) {
        s_seam_errors=s_seam_samples=0;s_fallback_frames++;return 0;
    }
    uint8_t ctrl=g_ppuctrl,sx=g_ppuscroll_x,sy=g_ppuscroll_y;
    runtime_get_visible_frame_start(&ctrl,&sx,&sy,NULL,NULL);
    s_camera=camera(); s_camera_y=camera_y();
    /* SMB2 starts horizontal areas in the second nametable. Its page parity
     * is not the absolute world-page parity; unwrap only the pixel scroll. */
    if(R(IsHorizontalLevel)) s_camera+=((sx-s_camera+128)&255)-128;
#ifdef SMB2_CYCLE
    else {
        /* The guest has advanced the next frame's camera during VBlank.
         * Vertical nametables wrap at 240 rows, rather than byte 256. */
        int delta=cyc_render_line_scroll_y(0)%240-s_camera_y%240;
        if(delta>120)delta-=240;if(delta<-120)delta+=240;
        s_camera_y+=delta;
    }
#endif
    s_view_left=view_left(s_camera,width);
    s_native_x0=s_camera-s_view_left;
    s_hud_x=s_edges?16:x0+16;
    x0=s_native_x0;
    s_seam_errors=s_seam_samples=0;
    for(int y=0;y<height;y++) for(int x=0;x<width;x++) {
        int pal=0,color=map_pixel(s_camera+x-x0,s_camera_y+y,&pal);
        out[y*width+x]=g_nes_palette[g_ppu_pal[pal]&63];
        s_opaque[y*width+x]=(uint8_t)(color>0);
        if(x>=x0+8 && x<x0+248) {
            s_seam_samples++;s_seam_errors+=(color>0)!=ppu_renderer_background_opaque(x-x0,y);
        }
    }
    ppu_renderer_draw_sprites_wide(out,width,x0,s_opaque,place_sprite,NULL);
    if(R(IsHorizontalLevel) && !R(InSubspaceOrJar)) {
        for(int n=8;n>=0;n--)draw_packet(out,width,x0,&s.display[n],1);
        for(int n=RESIDENTS-1;n>=0;n--)draw_packet(out,width,x0,&s.resident[n].display,0);
    }
    s_wide_frames++;return 1;
}
static void apply(void) {
    /* The lobby seals the viewport before power-on. Publish the selected
     * geometry now; renderer and guest hooks still wait for initialization. */
    if(!s_ready) {
        nes_video_set_aspect_mode(s_enabled?s_aspect:NES_ASPECT_STOCK);
        return;
    }
    if(s_enabled && !ppu_renderer_set_custom_render(render,NULL))s_enabled=0;
    if(!s_enabled)ppu_renderer_set_custom_render(NULL,NULL);
    nes_video_set_aspect_mode(s_enabled?s_aspect:NES_ASPECT_STOCK);
    const char *hooks[]={"spawn","bounds","graphics","object-graphics"};
    for(int i=0;i<4;i++) {char id[96];snprintf(id,sizeof id,PREFIX "%s",hooks[i]);nes_mod_set_function_hook_enabled(id,s_enabled);}
    nes_mod_set_function_hook_enabled(PREFIX "resident-contact",s_enabled);
}
void game_widescreen_enable(int enabled) {
    if(s_enabled&&!enabled) {
        int raw=R(RawEnemyData)|(g_ram[SMB2_RawEnemyData+1]<<8);
        for(int n=0;n<RESIDENTS;n++)if(s.resident[n].active) {
            int ofs=s.resident[n].data[F_EnemyRawDataOffset];
            if(ofs<128&&raw>=0x6000&&raw+ofs<0x8000)g_sram[raw+ofs-0x6000]&=0x7f;
        }
        memset(&s,0,sizeof s);
    }
    s_enabled=enabled!=0;apply();
}
void game_widescreen_configure(const char *aspect,const char *hud,const char *enemies,const char *camera_mode) {
    NesAspectMode mode;
    if(nes_video_aspect_from_name(aspect,&mode)&&mode!=NES_ASPECT_STOCK)s_aspect=mode;
    s_edges=!hud||strcmp(hud,"center");s_extended=!enemies||strcmp(enemies,"native");
    s_room_edges=camera_mode&&!strcmp(camera_mode,"room-edges");apply();
}
void game_widescreen_init(void) {
    memset(&s,0,sizeof s);
    /* These counters are serialized with the presentation state. A fresh
     * machine must not inherit the previous match's last presented tick. */
    s_wide_frames=s_fallback_frames=s_spawns=s_latches=0;
    s_camera=s_camera_y=s_seam_samples=s_seam_errors=0;
    s_view_left=s_native_x0=s_hud_x=0;
    s_ready=1;apply();
}
void game_widescreen_post_nmi(void) {
    if(!s_enabled||coop_gameplay())return;
    s_latches++;
    if(!gameplay())memset(&s,0,sizeof s);
    else {
        memcpy(s.display,s.next,sizeof s.display);
        for(int n=0;n<RESIDENTS;n++)s.resident[n].display=s.resident[n].next;
    }
}
int game_widescreen_arg(const char *key,const char *value) {
    if(!value)return 0;
    if(!strcmp(key,"--widescreen")) {
        NesAspectMode mode;
        if(!strcmp(value,"off"))mode=NES_ASPECT_STOCK;
        else if(!nes_video_aspect_from_name(value,&mode))mode=NES_ASPECT_COUNT;
        if(mode!=NES_ASPECT_COUNT) {s_aspect=mode;game_widescreen_enable(mode!=NES_ASPECT_STOCK);}
        else fprintf(stderr,"[Widescreen] Expected fit,16:9,21:9,32:9,off\n");
        return 1;
    }
    if(!strcmp(key,"--widescreen-hud")) {s_edges=strcmp(value,"center")!=0;return 1;}
    if(!strcmp(key,"--widescreen-enemies")) {s_extended=strcmp(value,"native")!=0;return 1;}
    if(!strcmp(key,"--widescreen-camera")) {s_room_edges=!strcmp(value,"room-edges");return 1;}
    return 0;
}
int game_widescreen_debug(const char *cmd,int id) {
    if(strcmp(cmd,"smb2_ws_state"))return 0;
    int residents=0;for(int n=0;n<RESIDENTS;n++)residents+=s.resident[n].active;
    debug_server_send_fmt("{\"id\":%d,\"enabled\":%d,\"width\":%d,\"horizontal\":%d,\"area\":%d,\"pages\":%d,\"initialized\":%d,\"camera\":%d,\"camera_y\":%d,\"view_left\":%d,\"native_x0\":%d,\"room_edges\":%d,\"subarea\":%d,\"wide_frames\":%llu,\"fallback_frames\":%llu,\"extra_spawns\":%llu,\"terrain_samples\":%d,\"terrain_errors\":%d,\"residents\":%d,\"resident_updates\":%llu,\"transfers\":%llu}",
        id,s_enabled,g_render_width,R(IsHorizontalLevel),R(CurrentLevelArea),R(CurrentLevelPages),R(AreaInitialized),s_camera,s_camera_y,s_view_left,s_native_x0,s_room_edges,R(InSubspaceOrJar),
        (unsigned long long)s_wide_frames,(unsigned long long)s_fallback_frames,(unsigned long long)s_spawns,s_seam_samples,s_seam_errors,
        residents,(unsigned long long)s.updates,(unsigned long long)s.transfers);
    return 1;
}
#ifdef SMB2_CYCLE
void game_widescreen_cycle_stats(FILE *file,uint64_t frame) {
    int residents=0;for(int i=0;i<RESIDENTS;i++)residents+=s.resident[i].active;
    CycModStats stats;cyc_mod_stats(&stats);
    fprintf(file,"%llu,%d,%d,%d,%d,%d,%d,%llu,%llu,%llu,%llu,%llu\n",
        (unsigned long long)frame,g_render_width,R(IsHorizontalLevel),R(InSubspaceOrJar),
        s_seam_samples,s_seam_errors,residents,(unsigned long long)s_spawns,
        (unsigned long long)s.updates,(unsigned long long)stats.calls,(unsigned long long)stats.failures,(unsigned long long)s_latches);
}
typedef struct {
    uint32_t version;int32_t enabled,aspect,edges,extended,room_edges;
    uint64_t wide_frames,fallback_frames,spawns,latches;
} CycleStateHeader;
static int save(uint8_t *buf,int cap) {
    if(cap<(int)(sizeof(CycleStateHeader)+sizeof s))return -1;
    CycleStateHeader h={0};h.version=1;h.enabled=s_enabled;h.aspect=s_aspect;h.edges=s_edges;h.extended=s_extended;h.room_edges=s_room_edges;
    h.wide_frames=s_wide_frames;h.fallback_frames=s_fallback_frames;h.spawns=s_spawns;h.latches=s_latches;
    memcpy(buf,&h,sizeof h);memcpy(buf+sizeof h,&s,sizeof s);return sizeof h+sizeof s;
}
static int valid_packet(const Packet *p) {return p->count>=0&&p->count<=64;}
static int validate(const uint8_t *buf,int len) {
    if(!buf||len!=(int)(sizeof(CycleStateHeader)+sizeof s))return 0;
    CycleStateHeader h;Presentation v;memcpy(&h,buf,sizeof h);memcpy(&v,buf+sizeof h,sizeof v);
    if(h.version!=1||h.enabled!=s_enabled||h.aspect!=(int)s_aspect||h.edges!=s_edges||h.extended!=s_extended||h.room_edges!=s_room_edges)return 0;
    if(v.initialized<0||v.initialized>1||v.level<0||v.level>255||v.area<0||v.area>255)return 0;
    for(int i=0;i<9;i++)if(v.graphics_seen[i]>1||!valid_packet(&v.next[i])||!valid_packet(&v.display[i]))return 0;
    for(int i=0;i<RESIDENTS;i++)if(v.resident[i].active<0||v.resident[i].active>1||!valid_packet(&v.resident[i].next)||!valid_packet(&v.resident[i].display))return 0;
    return 1;
}
static int load(const uint8_t *buf,int len) {
    if(!validate(buf,len))return 0;CycleStateHeader h;memcpy(&h,buf,sizeof h);memcpy(&s,buf+sizeof h,sizeof s);
    s_wide_frames=h.wide_frames;s_fallback_frames=h.fallback_frames;s_spawns=h.spawns;s_latches=h.latches;return 1;
}
#else
static int save(uint8_t *buf,int cap) {if(cap<(int)sizeof s)return -1;memcpy(buf,&s,sizeof s);return sizeof s;}
static int load(const uint8_t *buf,int len) {if(len!=(int)sizeof s)return 0;memcpy(&s,buf,sizeof s);return 1;}
#endif
NES_MOD_CONSTRUCTOR(register_widescreen_hooks) {
#ifdef SMB2_CYCLE
#define nes_mod_register_function_entry_plugin smb2_cycle_register_hook
#endif
    nes_mod_register_function_entry_plugin(PREFIX "spawn",SMB2_CheckObjectSpawnBoundaries,spawn_hook);
    nes_mod_register_function_entry_plugin(PREFIX "bounds",SMB2_HandleEnemyScreenBounds,bounds_hook);
    nes_mod_register_function_entry_plugin(PREFIX "graphics",SMB2_RenderSprite,graphics_hook);
    nes_mod_register_function_entry_plugin(PREFIX "object-graphics",SMB2_RenderSprite_DrawObject,graphics_hook);
    nes_mod_register_function_entry_plugin(PREFIX "resident-contact",0xb7e5,virtual_collision_hook);
    nes_mod_register_savestate_hook(PREFIX "presentation",save,load);
#ifdef SMB2_CYCLE
    nes_mod_register_savestate_validator(PREFIX "presentation",validate);
#undef nes_mod_register_function_entry_plugin
#endif
}
