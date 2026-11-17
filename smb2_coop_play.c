/* One native world, multiple native character controllers. Room caches contain
 * game memory, never a second CPU, PPU, clock or emulator instance. */
#include "smb2_coop_play.h"
#include "smb2_coop.h"
#include "smb2_symbols.h"
#include "cyc_mod.h"
#include "cyc_core.h"
#include "cyc_ring.h"
#include "cyc_render.h"
#include "cyc_tcp.h"
#include "logical_input.h"
#include "mod_runtime.h"
#include "mod_function_hooks.h"
#include "mod_savestate.h"
#ifdef NESRECOMP_NET
#include "nes_netplay.h"
#endif
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define PREFIX "super-mario-bros-2.coop."
#define MAX_ROOMS 64
#define PLAYER_FIELDS(X) \
 X(PlayerXHi) X(PlayerYHi) X(PlayerXLo) X(PlayerYLo) \
 X(PlayerXVelocity) X(PlayerYVelocity) X(PlayerState) X(PlayerCollision) \
 X(PlayerAttributes) X(PlayerMovementDirection) X(PlayerStateTimer) \
 X(FreeSubconsTimer) X(PlayerWalkFrameCounter) X(DamageInvulnTime) \
 X(CurrentCharacter) X(PlayerInAir) X(PlayerDucking) X(PlayerWalkFrame) \
 X(HoldingItem) X(PlayerDirection) X(PlayerRidingTimer) X(PlayerAnimationFrame) \
 X(PlayerXSubpixel) X(PlayerYSubpixel) X(PlayerLock) X(PlayerScreenX) \
 X(PlayerScreenYHi) X(PlayerScreenYLo) X(ObjectBeingCarriedIndex) \
 X(ObjectCarriedOver) X(PlayerRidingCarpet) X(PlayerHealth) X(PlayerMaxHealth) \
 X(PlayerInRocket) X(JumpFloatTimer) X(CrouchJumpTimer) \
 X(PlayerXAcceleration) X(PlayerYAcceleration) X(QuicksandDepth) \
 X(StarInvincibilityTimer) X(GroundSlipperiness) X(PlayerCurrentSize) \
 X(DoorAnimationTimer) X(CurrentLevelPage) X(CurrentLevelPageX) \
 X(TransitionType) X(DoAreaTransition) X(InJarType) X(InSubspaceOrJar) \
 X(SubspaceTimer) X(SubspaceDoorTimer) X(CurrentLevelAreaCopy) \
 X(PlayerXHi_Backup) X(PlayerYHi_Backup) X(PlayerXLo_Backup) X(PlayerYLo_Backup) \
 X(ScreenYHi_Backup) X(ScreenYLo_Backup) X(ScreenBoundaryLeftHi_Backup)
#define ADDRESS(n) SMB2_##n,
static const uint16_t player_address[] = {PLAYER_FIELDS(ADDRESS)};
#define ENUM(n) P_##n,
enum {PLAYER_FIELDS(ENUM) PLAYER_BYTES};

typedef struct {
    uint8_t data[PLAYER_BYTES], previous, pressed, room, fallen;
    int16_t camera_x, camera_y;
    uint8_t oam[256]; /* Native character art packet, in this player's view. */
} Actor;
typedef struct {int16_t x,y;uint8_t tile,attr;} Sprite;
typedef struct {uint8_t count;Sprite sprite[64];} Packet;
typedef struct {
    uint8_t level, area, subarea, jar;
    uint8_t ram[2048], work[8192];
    uint8_t palette[32];
    Packet object[9];
} Room;
typedef struct {
    uint8_t active,stack,slot,room,seat,anchor;
    uint8_t held,pressed,oam[256];
    Actor previous;
} ObjectContext;
typedef struct {
    uint32_t version, failures, steps;
    uint8_t started, count, rooms, level, team_retry;
    Actor actor[4];
    ObjectContext object_binding; /* A native update may straddle a video-frame save. */
    Room room[MAX_ROOMS];
} World;
static World world;
#define object_context (world.object_binding)
static bool enabled;
static bool actor_scope;
static bool world_scope;
static unsigned world_owner;
static unsigned actor_owner;
static uint8_t native_timers_done;
static uint8_t assets[0x40000]; /* Verified loaded PRG + CHR; never serialized. */
static uint8_t owned[2048];
static uint32_t composite[640*480], view[256*240];
static uint8_t opaque[256*240];
static uint64_t rendered_frame = UINT64_MAX;

static uint8_t prg(unsigned bank, unsigned address) {
    return assets[bank * 0x4000 + (address & 0x3fff)];
}
static const uint8_t *ram(void) { return cyc_cpu_ram(); }
static void poke(unsigned address, unsigned value) { cyc_mod_poke((uint16_t)address, (uint8_t)value); }
static void put_bytes(unsigned address, const uint8_t *bytes, unsigned length) {
    for (unsigned i = 0; i < length; ++i) if (cyc_mod_peek((uint16_t)(address+i)) != bytes[i])
        poke(address+i, bytes[i]);
}
static void pull(Actor *a) {
    for (unsigned i = 0; i < PLAYER_BYTES; ++i) a->data[i] = ram()[player_address[i]];
}
static void push(const Actor *a) {
    for (unsigned i = 0; i < PLAYER_BYTES; ++i) poke(player_address[i], a->data[i]);
    unsigned c = a->data[P_CurrentCharacter];
    unsigned off = prg(SMB2_StatOffsets_BANK, SMB2_StatOffsets+c);
    const uint8_t *stats = assets + SMB2_CharacterStats_BANK*0x4000 + (SMB2_CharacterStats&0x3fff) + off;
    put_bytes(SMB2_CharacterStatsRAM, stats, 23);
    for (unsigned i = 0; i < 4; ++i)
        poke(SMB2_RestorePlayerPalette0+i, prg(SMB2_CharacterPalette_BANK, SMB2_CharacterPalette+4*c+i));
    /* AreaInitialization's four character-specific final carry heights. */
    for (unsigned i = 0; i < 4; ++i) poke(SMB2_ItemCarryYOffsetsRAM+7*i, prg(1,0x8000+4*i+c));
}
static int actor_x(const Actor *a) { return a->data[P_PlayerXHi]*256+a->data[P_PlayerXLo]; }
static int actor_y(const Actor *a) { return (int16_t)(a->data[P_PlayerYHi]*256+a->data[P_PlayerYLo]); }
static int clamp(int n, int lo, int hi) { return n < lo ? lo : n > hi ? hi : n; }
static void camera(Actor *a, const Room *r) {
    if(a->fallen||a->data[P_PlayerState]==7)return; /* Death falls out of the last live view. */
    if (r->ram[SMB2_IsHorizontalLevel]) {
        a->camera_x = (int16_t)clamp(actor_x(a)-120,0,r->ram[SMB2_CurrentLevelPages]*256);
        a->camera_y = 0;
    } else {
        a->camera_x = 0;
        a->camera_y = (int16_t)clamp(actor_y(a)-120,0,r->ram[SMB2_CurrentLevelPages]*240);
    }
}
static void push_camera(const Actor *a) {
    poke(SMB2_ScreenBoundaryLeftLo,a->camera_x);
    poke(SMB2_ScreenBoundaryLeftHi,a->camera_x>>8);
    poke(SMB2_ScreenBoundaryRightLo,a->camera_x+255);
    poke(SMB2_ScreenBoundaryRightHi,(a->camera_x+255)>>8);
    poke(SMB2_ScreenYLo,a->camera_y); poke(SMB2_ScreenYHi,a->camera_y>>8);
    poke(SMB2_PlayerScreenX,actor_x(a)-a->camera_x);
    int y = actor_y(a)-a->camera_y;
    poke(SMB2_PlayerScreenYLo,y); poke(SMB2_PlayerScreenYHi,y>>8);
}
static void capture(Room *r) {
    memcpy(r->ram,ram(),sizeof r->ram);
    size_t length; const uint8_t *work = cyc_cart_ram(&length);
    if (length >= sizeof r->work) memcpy(r->work,work,sizeof r->work);
}
static void load_room(const Room *r) {
    put_bytes(0,r->ram,2048); put_bytes(0x6000,r->work,8192);
}
static bool call(unsigned routine, CycModRegs *regs) {
    if (cyc_mod_call((uint16_t)routine,regs)) return true;
    ++world.failures;
    return false;
}
static bool bank(unsigned n, CycModRegs *regs) {
    regs->a = (uint8_t)n;
    if(!call(SMB2_ChangeMappedPRGBank,regs))return false;
    for(unsigned i=0;i<16;++i)if(cyc_mod_peek((uint16_t)(0x8000+i))!=prg(n,0x8000+i)) {
        fprintf(stderr,"[SMB2 co-op] bank %u did not map at $%04X (%02X != %02X)\n",n,0x8000+i,cyc_mod_peek((uint16_t)(0x8000+i)),prg(n,0x8000+i));
        ++world.failures;return false;
    }
    return true;
}
static unsigned current_room(void) {
    const uint8_t *r = ram();
    for (unsigned i = 0; i < world.rooms; ++i) {
        Room *v = &world.room[i];
        if (v->level == r[SMB2_CurrentLevel] && v->area == r[SMB2_CurrentLevelArea] &&
            v->subarea == r[SMB2_InSubspaceOrJar] && v->jar == r[SMB2_InJarType]) return i;
    }
    if (world.rooms == MAX_ROOMS) { ++world.failures; return 0; }
    unsigned i = world.rooms++;
    Room *v = &world.room[i];
    v->level=r[SMB2_CurrentLevel]; v->area=r[SMB2_CurrentLevelArea];
    v->subarea=r[SMB2_InSubspaceOrJar]; v->jar=r[SMB2_InJarType];
    capture(v);
    memcpy(v->palette,cyc_ppu_palette(),32);
    return i;
}
static bool transition_actor(Actor *a,CycModRegs *regs) {
    /* The original controller has requested a real authored area pointer. */
    if(!call(SMB2_SetAreaStartPage,regs)||!call(SMB2_FollowCurrentAreaPointer,regs))return false;
    unsigned level=ram()[SMB2_CurrentLevel],area=ram()[SMB2_CurrentLevelArea];
    unsigned entry=ram()[SMB2_CurrentLevelEntryPage],type=ram()[SMB2_TransitionType];
    unsigned dest=world.rooms;
    for(unsigned i=0;i<world.rooms;++i)
        if(world.room[i].level==level&&world.room[i].area==area&&!world.room[i].subarea) {dest=i;break;}
    if(dest==world.rooms) {
        if(world.rooms==MAX_ROOMS) {++world.failures;return false;}
        /* Decode the original room once. Its CPU-memory layout remains shared
         * on later visits; the PPU upload loop is presentation, not decoding. */
        if(!bank(4,regs)||!call(SMB2_CopyLevelDataToMemory,regs)||
           !bank(3,regs)||!call(SMB2_LoadCurrentArea,regs)||!call(SMB2_LoadCurrentPalette,regs))return false;
        uint8_t palette[32];memcpy(palette,ram()+0x304,32);
        poke(SMB2_InSubspaceOrJar,0);poke(SMB2_InJarType,0);
        for(unsigned i=0;i<9;++i)poke(SMB2_EnemyState+i,0);
        poke(SMB2_AreaInitialized,0);poke(SMB2_DoAreaTransition,0);poke(SMB2_NeedsScroll,0);
        if(!call(SMB2_LoadWorldCHRBanks,regs)||!bank(0,regs)||!call(SMB2_ApplyAreaTransition,regs))return false;
        dest=current_room();a->room=(uint8_t)dest;pull(a);camera(a,&world.room[dest]);push_camera(a);
        if(!bank(1,regs))return false;
        regs->a=0; /* AreaMainRoutine enters this initializer with A == 0. */
        if(!call(SMB2_AreaInitialization,regs))return false;
        capture(&world.room[dest]);memcpy(world.room[dest].palette,palette,32);
    } else {
        load_room(&world.room[dest]);push(a);
        poke(SMB2_CurrentLevelEntryPage,entry);poke(SMB2_TransitionType,type);
        poke(SMB2_DoAreaTransition,0);
        if(!bank(0,regs)||!call(SMB2_ApplyAreaTransition,regs))return false;
        a->room=(uint8_t)dest;pull(a);camera(a,&world.room[dest]);push_camera(a);
    }
    return true;
}
static bool graphics(Actor *a, CycModRegs *regs) {
    for (unsigned i = 0; i < 64; ++i) poke(0x200+4*i,0xf8);
    push_camera(a);
    if (!call(SMB2_RenderPlayer,regs)) return false;
    memcpy(a->oam,ram()+0x200,256);
    return true;
}
static void commit_world(const uint8_t *after, const uint8_t *work) {
    /* Scratch, stack, player/camera/stat fields and character graphics are local
     * to the controller call. Terrain and shared object effects are committed. */
    for (unsigned i = 0x14; i < 2048; ++i)
        if (!owned[i] && !(i >= 0x100 && i < 0x300) && ram()[i] != after[i]) poke(i,after[i]);
    for (unsigned i = 0; i < 8192; ++i) {
        if (i >= 0x1f00 && i < 0x1f1c) continue;
        if (cyc_mod_peek((uint16_t)(0x6000+i)) != work[i]) poke(0x6000+i,work[i]);
    }
}
static void step_actor(unsigned seat) {
    Actor *a = &world.actor[seat];
    if (a->fallen) return;
    Room *r = &world.room[a->room];
    uint8_t after[2048], work[8192];
    CycModRegs regs;
    cyc_mod_regs(&regs);
    uint8_t frame_counter=ram()[0x10];
    if (!cyc_mod_isolate_begin()) { ++world.failures; return; }
    if (a->room != world.actor[0].room) load_room(r);
    poke(0x10,frame_counter);
    push(a); camera(a,r); push_camera(a);
    uint8_t buttons = nes_input_seat((int)seat+1);
    a->pressed=buttons & (uint8_t)~a->previous;
    poke(SMB2_Player1JoypadHeld,buttons);
    poke(SMB2_Player1JoypadPress,a->pressed);
    a->previous = buttons;
    /* Normal controllers run directly. Running their camera/upload scheduler
     * as well would overwrite the primary room's in-flight scroll work. Jar
     * handlers that return nonlocally retain the real enclosing JSR frame. */
    actor_scope=true;actor_owner=seat;
    cyc_mod_allow_isolated_hooks(true);
    bool nonlocal=a->data[P_PlayerState]==4 || (a->data[P_InJarType] && actor_y(a)<-16);
    bool ok = call(SMB2_SetAreaStartPage,&regs) && bank(0,&regs) &&
        call(nonlocal?(r->ram[SMB2_IsHorizontalLevel]?SMB2_RunFrame_Horizontal:SMB2_RunFrame_Vertical):SMB2_HandlePlayerState,&regs);
    if (ok) {
        pull(a);
        if(ram()[SMB2_DoAreaTransition])ok=transition_actor(a,&regs);
        r=&world.room[a->room];
        camera(a,r);
        if(ok&&!nonlocal) {push_camera(a);ok=call(SMB2_SetPlayerScreenPosition,&regs);if(ok)pull(a);}
        if (ok) ok = graphics(a,&regs);
        if (ok) {
            memcpy(after,ram(),2048);
            size_t n; const uint8_t *w = cyc_cart_ram(&n);
            if (n >= 8192) memcpy(work,w,8192); else ok=false;
        }
    }
    cyc_mod_isolate_end();
    actor_scope=false;
    if (!ok) return;
    if (a->room == world.actor[0].room) {
        commit_world(after,work);capture(&world.room[a->room]);
    }
    else { memcpy(r->ram,after,2048); memcpy(r->work,work,8192); }
}
static unsigned room_owner(unsigned index) {
    /* A door belongs to its entering player. Its native animation reads that
     * player's lock/timer and performs the original transition at its end. */
    for(unsigned p=0;p<world.count;++p)
        if(world.actor[p].room==index&&!world.actor[p].fallen&&world.actor[p].data[P_DoorAnimationTimer])return p;
    unsigned seat;
    for (seat=0; seat<world.count; ++seat)
        if (world.actor[seat].room == index && !world.actor[seat].fallen) break;
    return seat;
}
static int object_entry(uint16_t address) {
    (void)address;
    if(!enabled||!world.started||actor_scope||object_context.active)return 0;
    CycModRegs regs;cyc_mod_regs(&regs);
    if(regs.x>=9)return 0;
    unsigned anchor=world_scope?world_owner:0,index=world.actor[anchor].room,slot=regs.x;
    Packet *packet=&world.room[index].object[slot];packet->count=0;
    if(!ram()[SMB2_EnemyState+slot])return 0;
    /* Native object behaviors read a single player structure. Bind that view
     * to the actual carrier, otherwise the nearest living player in this room.
     * The native object loop still visits this object exactly once. */
    pull(&world.actor[anchor]);
    unsigned seat=anchor;int distance=0x7fffffff;
    int x=ram()[SMB2_ObjectXHi+slot]*256+ram()[SMB2_ObjectXLo+slot];
    int y=(int16_t)(ram()[SMB2_ObjectYHi+slot]*256+ram()[SMB2_ObjectYLo+slot]);
    for(unsigned p=0;p<world.count;++p) {
        const Actor *a=&world.actor[p];if(a->room!=index||a->fallen)continue;
        if(a->data[P_HoldingItem]&&a->data[P_ObjectBeingCarriedIndex]==slot) {seat=p;break;}
        int d=abs(actor_x(a)-x)+abs(actor_y(a)-y);
        if(d<distance) {distance=d;seat=p;}
    }
    /* Door animations already select their entering player for the room pass. */
    if(ram()[SMB2_ObjectType+slot]==0x3c)seat=anchor;
    object_context.active=true;object_context.stack=(uint8_t)(regs.s+2);
    object_context.slot=(uint8_t)slot;object_context.room=(uint8_t)index;
    object_context.seat=(uint8_t)seat;object_context.anchor=(uint8_t)anchor;
    pull(&object_context.previous);
    object_context.previous.camera_x=(int16_t)(ram()[SMB2_ScreenBoundaryLeftHi]*256+ram()[SMB2_ScreenBoundaryLeftLo]);
    object_context.previous.camera_y=(int16_t)(ram()[SMB2_ScreenYHi]*256+ram()[SMB2_ScreenYLo]);
    object_context.held=ram()[SMB2_Player1JoypadHeld];object_context.pressed=ram()[SMB2_Player1JoypadPress];
    memcpy(object_context.oam,ram()+0x200,256);
    for(unsigned i=0;i<64;++i)poke(0x200+4*i,0xf8);
    Actor *a=&world.actor[seat];
    if(seat!=anchor) {
        push(a);push_camera(a);
        poke(SMB2_Player1JoypadHeld,a->previous);poke(SMB2_Player1JoypadPress,a->pressed);
        poke(SMB2_SpriteTempScreenX,x-a->camera_x);poke(SMB2_SpriteTempScreenY,y-a->camera_y);
    }
    return 0;
}
static void object_return(void) {
    if(!object_context.active)return;
    CycModRegs regs;cyc_mod_regs(&regs);
    /* Includes the original door handler's deliberate nonlocal return. */
    if((uint8_t)(regs.s-object_context.stack)>=128)return;
    unsigned slot=object_context.slot,seat=object_context.seat,anchor=object_context.anchor;
    Actor *a=&world.actor[seat];uint8_t max_health=a->data[P_PlayerMaxHealth];pull(a);
    Packet *packet=&world.room[object_context.room].object[slot];
    int x=ram()[SMB2_ObjectXHi+slot]*256+ram()[SMB2_ObjectXLo+slot];
    int y=(int16_t)(ram()[SMB2_ObjectYHi+slot]*256+ram()[SMB2_ObjectYLo+slot]);
    int sx=x-(seat==anchor?object_context.previous.camera_x:a->camera_x);
    int sy=y-(seat==anchor?object_context.previous.camera_y:a->camera_y);
    for(unsigned i=0;i<64;++i) {
        const uint8_t *o=ram()+0x200+4*i;if(o[0]>=0xef)continue;
        Sprite *v=&packet->sprite[packet->count++];
        v->x=(int16_t)(x+(int8_t)(o[3]-sx));v->y=(int16_t)(y+(int8_t)(o[0]+1-sy));
        v->tile=o[1];v->attr=o[2];
    }
    if(a->data[P_PlayerMaxHealth]>max_health) {
        for(unsigned p=0;p<world.count;++p) {
            world.actor[p].data[P_PlayerMaxHealth]=a->data[P_PlayerMaxHealth];
            world.actor[p].data[P_PlayerHealth]=a->data[P_PlayerHealth];
        }
        object_context.previous.data[P_PlayerMaxHealth]=a->data[P_PlayerMaxHealth];
        object_context.previous.data[P_PlayerHealth]=a->data[P_PlayerHealth];
    }
    if(seat!=anchor) {push(&object_context.previous);push_camera(&object_context.previous);}
    put_bytes(0x200,object_context.oam,256);
    poke(SMB2_Player1JoypadHeld,object_context.held);poke(SMB2_Player1JoypadPress,object_context.pressed);
    object_context.active=false;
}
static bool controlled_world(unsigned index) {
    unsigned seat=room_owner(index);
    if(seat==world.count)return false;
    Room *r=&world.room[index]; Actor *a=&world.actor[seat];
    CycModRegs regs; cyc_mod_regs(&regs);
    uint8_t frame_counter=ram()[0x10];
    if (!cyc_mod_isolate_begin()) { ++world.failures; return false; }
    load_room(r); push(a); push_camera(a);
    poke(0x10,frame_counter);
    for (unsigned i=0;i<64;++i)poke(0x200+i*4,0xf8);
    world_scope=true;world_owner=seat;
    cyc_mod_allow_isolated_hooks(true);
    /* The full native caller supplies the frames that a door's nonlocal return
     * unwinds. Calling AreaMainRoutine alone would escape into a display wait. */
    bool ok=call(SMB2_RunFrame_Common,&regs);
    if(ok) {
        pull(a);capture(r);
        if(ram()[SMB2_DoAreaTransition])ok=transition_actor(a,&regs);
        else native_timers_done|=(uint8_t)(1u<<seat);
        if(ok) {pull(a);camera(a,&world.room[a->room]);graphics(a,&regs);}
    }
    cyc_mod_isolate_end();
    world_scope=false;
    if(ok && index==world.actor[0].room)commit_world(r->ram,r->work);
    return ok;
}
static int area_reset(uint16_t address) {
    (void)address;
    if(!world_scope)return 0;
    Actor *a=&world.actor[world_owner];
    unsigned carried=ram()[SMB2_ObjectBeingCarriedIndex];
    poke(SMB2_ObjectCarriedOver,ram()[SMB2_HoldingItem]&&carried<9?ram()[SMB2_ObjectType+carried]:0);
    for(unsigned i=0;i<9;++i) {
        int x=ram()[SMB2_ObjectXHi+i]*256+ram()[SMB2_ObjectXLo+i];
        int y=ram()[SMB2_ObjectYHi+i]*256+ram()[SMB2_ObjectYLo+i];
        bool door=ram()[SMB2_ObjectType+i]==0x3c&&abs(x-actor_x(a))<32&&abs(y-actor_y(a))<64;
        if(door || (ram()[SMB2_HoldingItem]&&i==carried))poke(SMB2_EnemyState+i,0);
    }
    poke(SMB2_SubspaceTimer,0);poke(SMB2_SubspaceDoorTimer,0);
    /* Keep the room and its consumed placements. Only this actor departs. */
    return 1;
}
static int lose_life(uint16_t address) {
    (void)address;
    if(!enabled||!world.started)return 0;
    unsigned seat=actor_scope?actor_owner:world_scope?world_owner:0;
    Actor *a=&world.actor[seat];
    a->fallen=1;
    if(ram()[SMB2_HoldingItem]) {
        unsigned item=ram()[SMB2_ObjectBeingCarriedIndex];
        if(item<9)poke(SMB2_ObjectBeingCarriedTimer+item,0);
        poke(SMB2_HoldingItem,0);
    }
    poke(SMB2_PlayerLock,1);
    return 1; /* Individual deaths never enter the native stock/title-card path. */
}
static int frame(uint16_t address) {
    (void)address;
    if(actor_scope)return 1; /* Controller wrapper ends here; no duplicate world pass. */
    if(world_scope)return 0;
    const Smb2CoopRoster *roster = smb2_coop_current_roster();
    if (!enabled || !roster || !ram()[SMB2_AreaInitialized]) return 0;
    if (world.started && (world.level != ram()[SMB2_CurrentLevel] ||
                         (world.team_retry && !ram()[SMB2_GameMode]))) {
        uint32_t failures=world.failures;
        memset(&world,0,sizeof world);world.version=4;world.failures=failures;
    }
    unsigned room=current_room();
    if(world.started && room!=world.actor[0].room)
        commit_world(world.room[room].ram,world.room[room].work);
    capture(&world.room[room]);
    if (!world.started) {
        world.started=1; world.count=roster->count; world.level=ram()[SMB2_CurrentLevel];
        for(unsigned p=0;p<world.count;++p) {
            pull(&world.actor[p]);world.actor[p].room=(uint8_t)room;
            world.actor[p].data[P_CurrentCharacter]=roster->character[p];
            if(p)world.actor[p].data[P_PlayerLock]=0;
        }
    }
    Actor *primary=&world.actor[0];primary->room=(uint8_t)room;pull(primary);
    primary->previous=ram()[SMB2_Player1JoypadHeld];primary->pressed=ram()[SMB2_Player1JoypadPress];
    camera(primary,&world.room[room]);
    native_timers_done=0;
    for(unsigned p=1;p<world.count;++p) step_actor(p);
    bool all_fallen=true;
    for(unsigned p=0;p<world.count;++p)if(!world.actor[p].fallen)all_fallen=false;
    if(all_fallen&&!world.team_retry) {
        uint8_t stock=(uint8_t)(ram()[SMB2_ExtraLives]-1);
        poke(SMB2_ExtraLives,stock);poke(SMB2_GameMode,stock?1:2);
        world.team_retry=1;
    }
    for(unsigned i=0;i<world.rooms;++i)if(i!=room)controlled_world(i);
    unsigned owner=room_owner(room);
    bool replaced=owner!=0;
    if(replaced&&owner<world.count)controlled_world(room);
    for(unsigned p=replaced?0:1;p<world.count;++p)if(!(native_timers_done&(1u<<p))) {
        const unsigned counters[]={P_PlayerStateTimer,P_FreeSubconsTimer,P_PlayerWalkFrameCounter,P_DamageInvulnTime};
        for(unsigned i=0;i<4;++i)if(world.actor[p].data[counters[i]])--world.actor[p].data[counters[i]];
    }
    if(replaced)for(unsigned i=0;i<PLAYER_BYTES;++i)poke(player_address[i],primary->data[i]);
    /* Sample P1 with native art too, independent of the original OAM budget. */
    CycModRegs regs;cyc_mod_regs(&regs);
    if(cyc_mod_isolate_begin()) {push(primary);graphics(primary,&regs);cyc_mod_isolate_end();}
    ++world.steps;
    return replaced?1:0; /* Exactly one world pass for each occupied room. */
}

void smb2_coop_play_init(bool active) {
    enabled=active; memset(&world,0,sizeof world);world.version=4;
    memset(&object_context,0,sizeof object_context);
    cyc_mod_set_return_hook(enabled?object_return:NULL);
    memset(owned,0,sizeof owned);
    for(unsigned i=0;i<PLAYER_BYTES;++i)owned[player_address[i]]=1;
    const unsigned ranges[][2]={{0xc8,0xcb},{0xce,0xe8},{0xf5,0xf8},{0x4be,0x4c1},{0x546,0x55c},{0x637,0x63a},
        {0x300,0x3ff},{0x500,0x51c},
        {SMB2_GameMode,SMB2_ExtraLives},{SMB2_DoAreaTransition,SMB2_DoAreaTransition},
        {SMB2_AreaInitialized,SMB2_AreaInitialized},{SMB2_SpriteCHR1,SMB2_SpriteCHR1}};
    for(unsigned n=0;n<sizeof ranges/sizeof ranges[0];++n)
        for(unsigned i=ranges[n][0];i<=ranges[n][1];++i)owned[i]=1;
    cyc_mod_copy_cart_payload(assets,sizeof assets);
    rendered_frame=UINT64_MAX;
    nes_mod_set_function_hook_enabled(PREFIX "frame",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "area-reset",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "object",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "lose-life",enabled);
}
bool smb2_coop_play_active(void) {return enabled;}
void smb2_coop_play_frame_end(void) {
    if(!enabled || !world.started || !ram()[SMB2_AreaInitialized])return;
    unsigned i=world.actor[0].room;
    Room *r=&world.room[i];
    if(r->level!=ram()[SMB2_CurrentLevel] || r->area!=ram()[SMB2_CurrentLevelArea] ||
       r->subarea!=ram()[SMB2_InSubspaceOrJar])return;
    capture(r);
    if(!object_context.active)pull(&world.actor[0]);
    memcpy(r->palette,cyc_ppu_palette(),32);
    rendered_frame=UINT64_MAX;
}

static uint8_t chr(const Room *r, unsigned address, unsigned player_bank) {
    unsigned bank,offset;
    if(address<0x1000) {bank=address<0x400?player_bank:r->ram[SMB2_SpriteCHR1+(address>>10)];offset=address&0x3ff;}
    else {bank=r->ram[address<0x1800?SMB2_BackgroundCHR1:SMB2_BackgroundCHR2];offset=address&0x7ff;}
    unsigned index=0x20000+bank*1024+offset;
    return index<sizeof assets?assets[index]:0;
}
static void tile(const Room *r, const Actor *a, int x, int y, unsigned pattern, unsigned attr,
                 bool behind, bool personal) {
    unsigned c=a->data[P_CurrentCharacter];
    unsigned charbank=prg(SMB2_CHRBank_CharacterSize_BANK,SMB2_CHRBank_CharacterSize+2*c+a->data[P_PlayerCurrentSize]);
    for(int row=0;row<16;++row)for(int col=0;col<8;++col) {
        int dx=x+col,dy=y+row;
        if(dx<0||dx>=256||dy<0||dy>=240)continue;
        int sy=(attr&0x80)?15-row:row,bit=(attr&0x40)?col:7-col;
        unsigned addr=(pattern&1)*0x1000+(pattern&254)*16+(sy/8)*16+(sy&7);
        unsigned color=((chr(r,addr,charbank)>>bit)&1)|(((chr(r,addr+8,charbank)>>bit)&1)<<1);
        if(!color || (behind&&opaque[dy*256+dx]))continue;
        unsigned p=16+(attr&3)*4+color;
        unsigned value=personal && !(attr&3)?prg(SMB2_CharacterPalette_BANK,SMB2_CharacterPalette+4*c+color):r->palette[p];
        view[dy*256+dx]=cyc_render_color_value((uint8_t)value);
    }
}
static void render_view(unsigned seat) {
    const Actor *a=&world.actor[seat];const Room *r=&world.room[a->room];
    for(int y=0;y<240;++y)for(int x=0;x<256;++x) {
        int wx=a->camera_x+x,wy=a->camera_y+y;
        int page=r->ram[SMB2_IsHorizontalLevel]?wx/256:wy/240;
        int mx=r->ram[SMB2_IsHorizontalLevel]?(wx&255)/16:wx/16;
        int my=r->ram[SMB2_IsHorizontalLevel]?wy/16:(wy%240)/16;
        unsigned color=0,group=0;
        if(wx>=0&&wy>=0&&page>=0&&page<=r->ram[SMB2_CurrentLevelPages]&&page<10&&mx<16&&my<15) {
            unsigned meta=r->work[page*240+my*16+mx];group=meta>>6;
            unsigned ptr=prg(SMB2_TileQuadPointersLo_BANK,SMB2_TileQuadPointersLo+group)|
                         (prg(SMB2_TileQuadPointersHi_BANK,SMB2_TileQuadPointersHi+group)<<8);
            unsigned t=prg(7,ptr+(uint8_t)(meta*4)+((wy&8)?2:0)+((wx&8)?1:0));
            unsigned off=0x1000+t*16+(wy&7),bit=7-(wx&7);
            color=((chr(r,off,r->ram[SMB2_SpriteCHR1])>>bit)&1)|(((chr(r,off+8,r->ram[SMB2_SpriteCHR1])>>bit)&1)<<1);
        }
        view[y*256+x]=cyc_render_color_value(r->palette[color?group*4+color:0]);
        opaque[y*256+x]=(uint8_t)(color!=0);
    }
    for(int slot=8;slot>=0;--slot)for(int i=(int)r->object[slot].count-1;i>=0;--i) {
        const Sprite *s=&r->object[slot].sprite[i];
        tile(r,a,s->x-a->camera_x,s->y-a->camera_y,s->tile,s->attr,(s->attr&0x20)!=0,false);
    }
    for(unsigned p=0;p<world.count;++p) {
        const Actor *v=&world.actor[p];if(v->room!=a->room||v->fallen)continue;
        for(int i=63;i>=0;--i) {
            const uint8_t *o=v->oam+4*i;if(o[0]>=0xef)continue;
            tile(r,v,v->camera_x+o[3]-a->camera_x,v->camera_y+o[0]+1-a->camera_y,o[1],o[2],(o[2]&0x20)!=0,true);
        }
    }
    unsigned health=a->data[P_PlayerHealth],index=health?((health&0xf0)>>2)+4:0;
    for(unsigned h=0;h<(unsigned)a->data[P_PlayerMaxHealth]+2;++h)
        tile(r,a,16,49+(int)h*16,prg(SMB2_HealthBarTiles_BANK,SMB2_HealthBarTiles+index+h),1,false,false);
}
const uint32_t *smb2_coop_play_present(int *width,int *height) {
    if(!enabled||!world.started||!ram()[SMB2_AreaInitialized]||!(ram()[SMB2_StackArea]&0x80))return NULL;
    int w=640,h=world.count>2?480:240;
    if(rendered_frame!=cyc_ring_frame) {
        for(int i=0;i<w*h;++i)composite[i]=0xff000000;
        Smb2CoopRect rect[4];smb2_coop_layout(world.count,w,h,rect);
        for(unsigned p=0;p<world.count;++p) {
            render_view(p);
            for(int y=0;y<rect[p].height;++y)for(int x=0;x<rect[p].width;++x)
                composite[(rect[p].y+y)*w+rect[p].x+x]=view[(y*240/rect[p].height)*256+x*256/rect[p].width];
        }
        rendered_frame=cyc_ring_frame;
    }
    *width=w;*height=h;return composite;
}
void smb2_coop_play_debug(int id) {
    char fields[2200];size_t n=(size_t)snprintf(fields,sizeof fields,"\"started\":%s,\"rooms\":%u,\"steps\":%u,\"failures\":%u,\"actors\":[",
        world.started?"true":"false",world.rooms,world.steps,world.failures);
    for(unsigned p=0;p<world.count;++p) {
        const Actor *a=&world.actor[p];
        const Room *r=&world.room[a->room];
        n+=(size_t)snprintf(fields+n,sizeof fields-n,"%s{\"seat\":%u,\"character\":%u,\"room\":%u,\"level\":%u,\"area\":%u,\"x\":%d,\"y\":%d,\"state\":%u,\"health\":%u,\"buttons\":%u,\"lock\":%u,\"collision\":%u,\"transition\":%u,\"page\":%u,\"holding\":%u,\"carried\":%u,\"fallen\":%s}",p?",":"",p+1,a->data[P_CurrentCharacter],a->room,r->level,r->area,actor_x(a),actor_y(a),a->data[P_PlayerState],a->data[P_PlayerHealth],a->previous,a->data[P_PlayerLock],a->data[P_PlayerCollision],a->data[P_TransitionType],a->data[P_CurrentLevelPage],a->data[P_HoldingItem],a->data[P_ObjectBeingCarriedIndex],a->fallen?"true":"false");
    }
    snprintf(fields+n,sizeof fields-n,"]");cyc_tcp_ok(id,fields);
}
void smb2_coop_play_cheat(int id,const char *line) {
#ifdef NESRECOMP_NET
    if(nes_netplay_active()) {cyc_tcp_err(id,"QA actor changes are unavailable during online play");return;}
#endif
    long seat=0,x=0,y=0,state=0,invulnerability=0;
    cyc_tcp_long(line,"player",&seat);
    bool has_x=cyc_tcp_long(line,"x",&x),has_y=cyc_tcp_long(line,"y",&y);
    bool has_state=cyc_tcp_long(line,"state",&state),has_invuln=cyc_tcp_long(line,"invulnerability",&invulnerability);
    if(!world.started||seat<1||seat>world.count||(has_x&&(x<0||x>2559))||
       (has_y&&(y< -256||y>2559))||(has_state&&(state<0||state>8))||
       (has_invuln&&(invulnerability<0||invulnerability>255))) {
        cyc_tcp_err(id,"invalid co-op actor or coordinates");return;
    }
    Actor *a=&world.actor[seat-1];
    if(has_x) {a->data[P_PlayerXHi]=(uint8_t)(x>>8);a->data[P_PlayerXLo]=(uint8_t)x;a->data[P_PlayerXVelocity]=0;a->data[P_PlayerXAcceleration]=0;}
    if(has_y) {a->data[P_PlayerYHi]=(uint8_t)(y>>8);a->data[P_PlayerYLo]=(uint8_t)y;a->data[P_PlayerYVelocity]=0;a->data[P_PlayerYAcceleration]=0;}
    if(has_state) {a->data[P_PlayerState]=(uint8_t)state;a->data[P_PlayerStateTimer]=0;}
    if(has_invuln)a->data[P_DamageInvulnTime]=(uint8_t)invulnerability;
    if(seat==1) {
        for(unsigned i=0;i<PLAYER_BYTES;++i)poke(player_address[i],a->data[i]);
        if(has_x||has_y) {camera(a,&world.room[a->room]);push_camera(a);poke(SMB2_NeedsScroll,0);}
    }
    rendered_frame=UINT64_MAX;cyc_tcp_ok(id,NULL);
}
void smb2_coop_play_room_debug(int id,const char *line) {
    long index=-1,address=0,length=0;
    cyc_tcp_long(line,"room",&index);cyc_tcp_long(line,"addr",&address);cyc_tcp_long(line,"len",&length);
    if(index<0||index>=world.rooms||length<1||length>2400||
       !((address>=0&&address+length<=2048)||(address>=0x6000&&address+length<=0x8000))) {
        cyc_tcp_err(id,"invalid room memory range");return;
    }
    const Room *r=&world.room[index];
    const uint8_t *bytes=address<2048?r->ram+address:r->work+address-0x6000;
    char fields[4860];int n=snprintf(fields,sizeof fields,"\"room\":%ld,\"addr\":%ld,\"hex\":\"",index,address);
    static const char digits[]="0123456789abcdef";
    for(long i=0;i<length;++i) {fields[n++]=digits[bytes[i]>>4];fields[n++]=digits[bytes[i]&15];}
    fields[n++]='"';fields[n]=0;cyc_tcp_ok(id,fields);
}
static int save(uint8_t *out,int cap) {
    size_t size=offsetof(World,room)+world.rooms*sizeof(Room);
    if(size>(size_t)cap)return -1;memcpy(out,&world,size);return (int)size;
}
static int validate(const uint8_t *in,int length) {
    if(!in||length<(int)offsetof(World,room))return 0;
    World *v=malloc(sizeof *v);if(!v)return 0;
    memset(v,0,sizeof *v);memcpy(v,in,offsetof(World,room));
    bool ok=v->version==4&&v->started<=1&&v->count<=4&&v->rooms<=MAX_ROOMS&&v->team_retry<=1&&
        (size_t)length==offsetof(World,room)+v->rooms*sizeof(Room)&&
        (v->started?(v->count>=2&&v->count==smb2_coop_configured_players()&&v->rooms>0):
                    (!v->count&&!v->rooms&&!v->team_retry));
    unsigned characters=0;
    for(unsigned p=0;ok&&p<v->count;++p) {
        const Actor *a=&v->actor[p];unsigned c=a->data[P_CurrentCharacter];
        ok=a->room<v->rooms&&a->fallen<=1&&c<4&&!(characters&(1u<<c))&&
           a->data[P_PlayerCurrentSize]<=1&&a->data[P_PlayerMaxHealth]<=2&&
           a->camera_x>=0&&a->camera_x<=2559&&a->camera_y>=0&&a->camera_y<=2559;
        if(ok)characters|=1u<<c;
    }
    const ObjectContext *ctx=&v->object_binding;
    if(ok)ok=ctx->active<=1&&(!ctx->active||(ctx->room<v->rooms&&ctx->slot<9&&
        ctx->seat<v->count&&ctx->anchor<v->count&&ctx->previous.data[P_CurrentCharacter]<4&&
        ctx->previous.data[P_PlayerCurrentSize]<=1&&ctx->previous.data[P_PlayerMaxHealth]<=2));
    if(ok) {
        memcpy(v->room,in+offsetof(World,room),v->rooms*sizeof(Room));
        for(unsigned r=0;ok&&r<v->rooms;++r) {
            if(v->room[r].ram[SMB2_CurrentLevelPages]>=10||v->room[r].ram[SMB2_IsHorizontalLevel]>1)ok=false;
            for(unsigned i=0;i<9;++i)if(v->room[r].object[i].count>64)ok=false;
        }
    }
    free(v);return ok;
}
static int load(const uint8_t *in,int length) {
    if(!validate(in,length))return 0;memset(&world,0,sizeof world);memcpy(&world,in,(size_t)length);
    rendered_frame=UINT64_MAX;return 1;
}
NES_MOD_CONSTRUCTOR(register_coop_play) {
    nes_mod_register_function_entry_plugin(PREFIX "frame",SMB2_RunFrame_Common,frame);
    nes_mod_register_function_entry_plugin(PREFIX "area-reset",SMB2_DoAreaReset,area_reset);
    nes_mod_register_function_entry_plugin(PREFIX "object",SMB2_HandleEnemyState,object_entry);
    nes_mod_register_function_entry_plugin(PREFIX "lose-life",SMB2_LoseALife,lose_life);
    nes_mod_register_savestate_hook(PREFIX "world",save,load);
    nes_mod_register_savestate_validator(PREFIX "world",validate);
}
