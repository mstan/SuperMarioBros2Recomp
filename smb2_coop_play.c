/* One native world, multiple native character controllers. Room caches contain
 * game memory, never a second CPU, PPU, clock or emulator instance. */
#include "smb2_coop_play.h"
#include "smb2_coop.h"
#include "smb2_coop_audio.h"
#include "smb2_symbols.h"
#include "cyc_mod.h"
#include "cyc_core.h"
#include "cyc_ring.h"
#include "cyc_render.h"
#include "cyc_tcp.h"
#include "cyc_video.h"
#include "cyc_replay.h"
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
#include "smb2_object_views.h"

#define PREFIX "super-mario-bros-2.coop."
#define MAX_ROOMS 64
#define OBJECTS 127 /* Object/player collision indices must stay below signed $80. */
#define WORLD_VERSION 18
#define VIEW_HEIGHT 240
#define INDEPENDENT_WIDTH 256
#define FOLLOW_DELAY 150 /* NTSC gameplay steps, about 2.5 seconds. */
#define OBJECT_ENUM(n) O_##n,
enum {SMB2_OBJECT_FIELDS(OBJECT_ENUM) OBJECT_FIELDS};
#define OBJECT_ADDRESS(n) SMB2_##n,
static const uint16_t object_address[]={SMB2_OBJECT_FIELDS(OBJECT_ADDRESS)};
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
 X(byte_RAM_4EB) /* Native quicksand entry-height bit, private to this player. */ \
 X(StarInvincibilityTimer) X(GroundSlipperiness) X(PlayerCurrentSize) \
 X(DoorAnimationTimer) X(CurrentLevelPage) X(CurrentLevelPageX) \
 X(TransitionType) X(DoAreaTransition) X(InJarType) X(InSubspaceOrJar) \
 X(SubspaceTimer) X(SubspaceDoorTimer) X(SubspaceCoins) X(CurrentLevelAreaCopy) \
 X(PlayerXHi_Backup) X(PlayerYHi_Backup) X(PlayerXLo_Backup) X(PlayerYLo_Backup) \
 X(ScreenYHi_Backup) X(ScreenYLo_Backup) X(ScreenBoundaryLeftHi_Backup)
#define ADDRESS(n) SMB2_##n,
static const uint16_t player_address[] = {PLAYER_FIELDS(ADDRESS)};
#define ENUM(n) P_##n,
enum {PLAYER_FIELDS(ENUM) PLAYER_BYTES};

typedef struct {
    uint8_t data[PLAYER_BYTES], previous, pressed, room, fallen;
    uint8_t return_room; /* Main-room ID plus one; each visit keeps its own origin. */
    uint8_t standing_on, held_by, carrying;
    uint8_t exit_page_valid,exit_page; /* Authored Hawkmouth pointer pending transition. */
    uint32_t released_step;
    uint8_t transferring, transfer[OBJECT_FIELDS];
    uint8_t transfer_owner;
    uint16_t transfer_key;
    int16_t camera_x, camera_y;
    uint8_t oam[256]; /* Native character art packet, in this player's view. */
} Actor;
typedef struct {int16_t x,y;uint8_t tile,attr;} Sprite;
typedef struct {uint8_t count;Sprite sprite[64];} Packet;
typedef struct {
    uint8_t level, area, subarea, jar;
    uint8_t parent; /* Main-room ID plus one for generated subareas. */
    int16_t origin_x, origin_y;
    uint8_t ram[2048], work[8192];
    uint8_t palette[32];
    uint8_t extra[OBJECTS-9][OBJECT_FIELDS];
    uint8_t door_owner[OBJECTS]; /* One native animation belongs to one entrant. */
    uint8_t exit_owner[OBJECTS];
    uint8_t carpet_rider[OBJECTS];
    uint8_t passenger[OBJECTS], friendly[OBJECTS];
    uint16_t key_id[OBJECTS], phanto_key[OBJECTS];
    uint8_t phanto_timer[OBJECTS], phanto_owner[OBJECTS];
    uint32_t phanto_step[OBJECTS];
    uint32_t object_updates[OBJECTS];
    uint8_t sound[6]; /* Original gameplay requests, consumed once each video frame. */
    uint8_t hawkmouth_cleared; /* The room's native boss passage was entered. */
    Packet object[OBJECTS];
} Room;
typedef struct {
    uint8_t active,stack,slot,room,seat,anchor;
    uint8_t held,pressed,oam[256];
    Actor previous;
} ObjectContext;
typedef struct {
    uint32_t version, failures, steps;
    uint8_t started, count, rooms, level, team_retry, primary_binding, primary_stack;
    uint8_t progressing, finisher, pending_mode, pending_seat;
    uint8_t lives, continues, coins;
    uint8_t mushroom[2], oneup, visits;
    uint8_t primary_ran; /* Only the native campaign's first gameplay frame. */
    uint8_t key_used;
    uint16_t next_key;
    uint8_t follow_seat, follow_source, follow_ticks;
    Actor actor[4];
    ObjectContext object_binding; /* A native update may straddle a video-frame save. */
    Room room[MAX_ROOMS];
} World;
static World world;
#define object_context (world.object_binding)
static bool enabled;
static bool actor_scope;
static bool world_scope;
static bool contacts_active;
static unsigned world_owner;
static unsigned actor_owner;
static uint8_t native_timers_done;
static uint8_t assets[0x40000]; /* Verified loaded PRG + CHR; never serialized. */
static uint8_t owned[2048];
static uint8_t object_operand[0x20000];
static uint32_t composite[640*480], view[CYC_VIDEO_MAX_WIDTH*VIEW_HEIGHT];
static uint8_t opaque[CYC_VIDEO_MAX_WIDTH*VIEW_HEIGHT];
static uint64_t rendered_frame = UINT64_MAX;
static unsigned rendered_views;
static int rendered_width;
static bool rendered_shared;
static int view_argument = -1;
static bool split_offline;
static uint8_t room_object(const Room *r,unsigned field,unsigned slot);
static void capture_exit_page(unsigned seat);

static uint8_t prg(unsigned bank, unsigned address) {
    return assets[bank * 0x4000 + (address & 0x3fff)];
}
static const uint8_t *ram(void) { return cyc_cpu_ram(); }
static void poke(unsigned address, unsigned value) { cyc_mod_poke((uint16_t)address, (uint8_t)value); }
static void put_bytes(unsigned address, const uint8_t *bytes, unsigned length) {
    for (unsigned i = 0; i < length; ++i) if (cyc_mod_peek((uint16_t)(address+i)) != bytes[i])
        poke(address+i, bytes[i]);
}
static int memory_room(void) {
    if(world_scope)return world.actor[world_owner].room;
    if(actor_scope)return world.actor[actor_owner].room;
    return world.primary_binding?world.actor[0].room:-1;
}
static void item_tags(Room *r,unsigned slot,unsigned field,uint8_t value) {
    if((field==O_EnemyState&&!value)||(field==O_ObjectType&&value!=0x41))r->carpet_rider[slot]=0;
    if((field==O_EnemyState&&!value)||(field==O_ObjectType&&value!=0x3d))r->key_id[slot]=0;
    if((field==O_EnemyState&&!value)||(field==O_ObjectType&&value!=0x17)) {
        r->phanto_key[slot]=0;r->phanto_timer[slot]=r->phanto_owner[slot]=0;r->phanto_step[slot]=UINT32_MAX;
    }
}
static uint16_t key_identity(unsigned index,unsigned slot) {
    Room *r=&world.room[index];
    if(!r->key_id[slot]) {
        if(world.next_key==UINT16_MAX){++world.failures;return 0;}
        r->key_id[slot]=world.next_key++;
    }
    return r->key_id[slot];
}
static void migrate_phantos(uint16_t key,const Actor *a);
static void unlock_cached_doors(unsigned current) {
    /* The original game decodes visited rooms again after KeyUsed changes.
     * Keep its native unlocked doorway tiles in our persistent room caches. */
    for(unsigned index=0;index<world.rooms;++index) {
        Room *r=&world.room[index];
        if(r->level!=world.level)continue;
        for(unsigned at=0;at<2400;++at)if(r->work[at]==0x50) {
            r->work[at]=0x83;
            if(index==current)poke(0x6000+at,0x83);
            if(at>=16&&r->work[at-16]==0x4f) {
                r->work[at-16]=0x83;
                if(index==current)poke(0x6000+at-16,0x83);
            }
        }
    }
}
static uint8_t *team_cell(unsigned address) {
    switch(address) {
    case SMB2_ExtraLives:return &world.lives;
    case SMB2_Continues:return &world.continues;
    case SMB2_SlotMachineCoins:return &world.coins;
    case SMB2_Mushroom1Pulled:return &world.mushroom[0];
    case SMB2_Mushroom2Pulled:return &world.mushroom[1];
    case SMB2_Mushroom1upPulled:return &world.oneup;
    case SMB2_SubspaceVisits:return &world.visits;
    case SMB2_KeyUsed:return &world.key_used;
    default:return NULL;
    }
}
static void sync_team(void) {
    poke(SMB2_ExtraLives,world.lives);poke(SMB2_Continues,world.continues);poke(SMB2_SlotMachineCoins,world.coins);
    poke(SMB2_Mushroom1Pulled,world.mushroom[0]);poke(SMB2_Mushroom2Pulled,world.mushroom[1]);
    poke(SMB2_Mushroom1upPulled,world.oneup);poke(SMB2_SubspaceVisits,world.visits);
    poke(SMB2_KeyUsed,world.key_used);
}
static void progression(unsigned seat,unsigned mode) {
    if(!world.started||world.progressing||seat>=world.count||(mode!=3&&mode!=4))return;
    if(!world.pending_mode||seat<world.pending_seat) {
        world.pending_mode=(uint8_t)mode;world.pending_seat=(uint8_t)seat;
    }
}
static uint8_t object_value(unsigned field,unsigned slot) {
    if(slot<9)return ram()[object_address[field]+slot];
    int r=memory_room();
    return r>=0&&r<world.rooms&&slot<OBJECTS?world.room[r].extra[slot-9][field]:0;
}
static void object_store(unsigned field,unsigned slot,uint8_t value) {
    int r=memory_room();
    if(r>=0&&r<world.rooms&&slot<OBJECTS)item_tags(&world.room[r],slot,field,value);
    if(field==O_EnemyState&&!value&&r>=0&&r<world.rooms&&slot<OBJECTS)
        world.room[r].friendly[slot]=0;
    if(slot<9)poke(object_address[field]+slot,value);
    else if(r>=0&&r<world.rooms&&slot<OBJECTS)world.room[r].extra[slot-9][field]=value;
}
#define OBJ(n,i) object_value(O_##n,i)
#define SET_OBJ(n,i,v) object_store(O_##n,i,(uint8_t)(v))
static uint8_t *operand_cell(int room,size_t offset,uint16_t address) {
    if(offset>=sizeof object_operand)return NULL;
    unsigned code=object_operand[offset];if(!code)return NULL;
    unsigned field=(code&0x7f)-1;
    unsigned slot=(address-object_address[field])&((code&0x80)?255:65535);
    return slot>=9&&slot<OBJECTS?&world.room[room].extra[slot-9][field]:NULL;
}
static uint8_t object_read(uint16_t pc,uint16_t address,uint8_t value) {
    /* Keep the physical P1 loop running; generated room memory is already
     * prepared below. The original outer loader would replace live rooms. */
    if(world.started&&!world.progressing&&pc==SMB2_HorizontalLevel_CheckSubArea&&address==SMB2_InSubspaceOrJar)return 0;
    int room=memory_room();if(room<0||room>=world.rooms)return value;
    size_t offset=cyc_mod_prg_offset(pc);
    uint8_t *mapped=operand_cell(room,offset,address);
    /* Extended indexed arrays may numerically cross global RAM addresses.
     * The verified instruction operand identifies the actual storage first. */
    if(!mapped&&world.started&&!world.progressing) {uint8_t *cell=team_cell(address);if(cell)return *cell;}
    if(!mapped&&object_context.active&&address==SMB2_PhantoActivateTimer&&
       world.room[room].phanto_key[object_context.slot]&&OBJ(ObjectType,object_context.slot)==0x17)
        return world.room[room].phanto_timer[object_context.slot];
    if(!mapped&&object_context.active&&address==SMB2_DoorAnimationTimer&&
       OBJ(ObjectType,object_context.slot)==0x3c&&world.room[room].door_owner[object_context.slot]!=object_context.seat+1&&
       offset>=SMB2_EnemyBehavior_SubspaceDoor_BANK*0x4000+(SMB2_EnemyBehavior_SubspaceDoor&0x3fff)&&
       offset<SMB2_loc_BANK2_9805_BANK*0x4000+(SMB2_loc_BANK2_9805&0x3fff))
        return 0; /* An idle portal cannot advance another door's animation. */
    if(offset==SMB2_COOP_SITE_mushroom_identity&&object_context.active)
        return object_value(O_EnemyVariable,object_context.slot);
    if(offset==SMB2_COOP_SITE_door_cleanup||offset==SMB2_COOP_SITE_door_cleanup_copy)
        return 0; /* Creating a door cannot erase another player's door. */
    if((ram()[SMB2_Player1JoypadPress]&8)&&
       (offset==SMB2_COOP_SITE_carried_door_type||offset==SMB2_COOP_SITE_carried_subspace_door_type)) {
        CycModRegs regs;cyc_mod_regs(&regs);
        if(offset==SMB2_COOP_SITE_carried_subspace_door_type||
           regs.a==0x50||regs.a==0x51||regs.a==0x52||regs.a==0x56||regs.a==0x83)
            return 0x3d; /* Lift the entry restriction; locked doors still test the actual key. */
    }
    return mapped?*mapped:value;
}
static bool object_write(uint16_t pc,uint16_t address,uint8_t value) {
    int room=memory_room();if(room<0||room>=world.rooms)return false;
    size_t offset=cyc_mod_prg_offset(pc);
    uint8_t *mapped=operand_cell(room,offset,address);
    if(!mapped&&world.started&&!world.progressing&&value&&address>=0x600&&address<=0x605&&
       (offset<2*0x4000||offset>=3*0x4000)) {
        /* The original sound engine shifts and clears these queues; those
         * writes are not new gameplay events. Indexed NPC aliases are not
         * sound writes either. Keep an individually fallen seat's last BGM. */
        if(address!=SMB2_MusicQueue2||(value!=8&&value!=0x80))world.room[room].sound[address-0x600]=value;
    }
    if(!mapped&&object_context.active&&address==SMB2_PhantoActivateTimer&&
       world.room[room].phanto_key[object_context.slot]&&OBJ(ObjectType,object_context.slot)==0x17) {
        world.room[room].phanto_timer[object_context.slot]=value;return true;
    }
    if(!mapped&&world.started&&!world.progressing) {
        uint8_t *cell=team_cell(address);if(cell){
            if(address==SMB2_KeyUsed&&value&&!*cell)unlock_cached_doors((unsigned)room);
            *cell=value;return false;
        }
        if(object_context.active&&address==SMB2_DoorAnimationTimer&&value&&
           OBJ(ObjectType,object_context.slot)==0x3c&&!world.room[room].door_owner[object_context.slot])
            world.room[room].door_owner[object_context.slot]=(uint8_t)(object_context.seat+1);
        if(address==SMB2_GameMode)progression(object_context.active?object_context.seat:
            actor_scope?actor_owner:world_scope?world_owner:0,value);
    }
    if(offset<sizeof object_operand) {
        unsigned code=object_operand[offset];
        if(code) {
            unsigned field=(code&0x7f)-1;
            unsigned slot=(address-object_address[field])&((code&0x80)?255:65535);
            if(slot<OBJECTS) {
                if(field==O_EnemyState&&value==5&&world.room[room].key_id[slot]) {
                    /* Native unlock consumes the key before the door finishes.
                     * Release ownership now; its smoke slot may be reused while
                     * another player keeps this room active. */
                    for(unsigned p=0;p<world.count;++p)if(world.actor[p].room==room&&
                        world.actor[p].data[P_ObjectBeingCarriedIndex]==slot)world.actor[p].data[P_HoldingItem]=0;
                    if(ram()[SMB2_ObjectBeingCarriedIndex]==slot)poke(SMB2_HoldingItem,0);
                    if(object_context.active&&object_context.previous.room==room&&
                       object_context.previous.data[P_ObjectBeingCarriedIndex]==slot)object_context.previous.data[P_HoldingItem]=0;
                }
                item_tags(&world.room[room],slot,field,value);
                if(field==O_EnemyState&&!value)world.room[room].friendly[slot]=0;
                if(field==O_ObjectProjectileTimer&&value&&actor_scope&&ram()[SMB2_ObjectBeingCarriedIndex]==slot)
                    world.room[room].friendly[slot]=(uint8_t)(actor_owner+1);
                if(field==O_EnemyState&&!value)world.room[room].exit_owner[slot]=0;
                if(field==O_ObjectType&&value!=0x42&&value!=0x43&&value!=0x2d)world.room[room].exit_owner[slot]=0;
                if((field==O_EnemyState&&!value)||(field==O_ObjectType&&value!=0x3c))world.room[room].door_owner[slot]=0;
                if(offset==SMB2_COOP_SITE_door_created||offset==SMB2_COOP_SITE_door_created_copy)
                    world.room[room].door_owner[slot]=(uint8_t)((object_context.active?object_context.seat:
                        actor_scope?actor_owner:world_scope?world_owner:0)+1);
            }
        }
    }
    if(!mapped)return false;*mapped=value;return true;
}
static uint8_t add8(uint8_t a,uint8_t b,unsigned carry,uint8_t *status) {
    unsigned sum=a+b+carry;uint8_t value=(uint8_t)sum;
    *status=(uint8_t)((*status&~0x41)|(sum>255)|((~(a^b)&(a^value)&0x80)>>1));
    return value;
}
/* The original routines encode the axis by adding ten to the object index.
 * Use distinct fields instead: larger native IDs must never alias player RAM.
 * Retain both original variants' arithmetic, scratch bytes and return flags. */
static int object_physics(uint16_t address) {
    if(!enabled)return 0;
    CycModRegs regs;cyc_mod_regs(&regs);unsigned slot=regs.x;if(slot>=OBJECTS)return 0;
    bool vertical=address==SMB2_ApplyObjectPhysicsY||address==SMB2_ApplyObjectPhysicsY_Bank1;
    bool copy=address==SMB2_ApplyObjectPhysicsX_Bank1||address==SMB2_ApplyObjectPhysicsY_Bank1;
    unsigned velocity=vertical?O_ObjectYVelocity:O_ObjectXVelocity;
    unsigned acceleration=vertical?O_ObjectYAcceleration:O_ObjectXAcceleration;
    unsigned subpixel=vertical?O_ObjectYSubpixel:O_ObjectXSubpixel;
    unsigned lo=vertical?O_ObjectYLo:O_ObjectXLo,hi=vertical?O_ObjectYHi:O_ObjectXHi;
    uint8_t speed=(uint8_t)(object_value(velocity,slot)+object_value(acceleration,slot));
    uint8_t fraction=(uint8_t)(speed<<4),whole=(uint8_t)((speed>>4)|((speed&0x80)?0xf0:0));
    uint8_t direction=(speed&0x80)?0xff:0;
    uint8_t sub=add8(object_value(subpixel,slot),fraction,0,&regs.p);
    object_store(subpixel,slot,sub);
    uint8_t low=add8(object_value(lo,slot),whole,regs.p&1,&regs.p);
    object_store(lo,slot,low);
    unsigned low_carry=regs.p&1;
    poke(0,whole);poke(2,direction);regs.y=direction;
    uint8_t scratch=copy?fraction:(uint8_t)((fraction<<1)|low_carry);
    bool high=true;
    if(!copy&&!vertical) {
        SET_OBJ(ObjectNonSticky,slot,0);
        regs.a=OBJ(ObjectType,slot);
        if(regs.a!=0x1b&&regs.a!=0x0f&&regs.a!=0x10) {
            regs.p=(uint8_t)((regs.p&~1)|(regs.a>=0x10));
            regs.y=ram()[SMB2_IsHorizontalLevel];high=regs.y!=0;
        }
    }
    if(high) {
        unsigned carry=scratch&1;scratch>>=1;
        regs.a=add8(object_value(hi,slot),direction,carry,&regs.p);
        object_store(hi,slot,regs.a);
    }
    poke(1,scratch);
    regs.x=ram()[0x12];
    regs.p=(uint8_t)((regs.p&~0x82)|(regs.x&0x80)|(!regs.x?2:0));
    cyc_mod_set_regs(&regs);return 1;
}
static void object_limits(bool active) {
    for(unsigned i=0;i<sizeof smb2_object_limits/sizeof smb2_object_limits[0];++i) {
        const Smb2ObjectLimit *p=&smb2_object_limits[i];
        if(active) {
            if(!cyc_mod_set_prg_read_override(p->offset,p->original,(uint8_t)(p->count?OBJECTS:OBJECTS-1)))++world.failures;
        } else cyc_mod_remove_prg_read_override(p->offset);
    }
}
static int controller_entry(uint16_t address) {
    (void)address;
    if(!enabled||actor_scope||world_scope)return 0;
    if(!world.started||world.progressing||world.team_retry) {world.primary_ran=1;return 0;}
    return 1; /* All four native controllers execute once in their own room below. */
}
static int player_screen(uint16_t address) {
    (void)address;
    return enabled&&world.started&&!world.progressing&&!world.team_retry&&!actor_scope&&!world_scope;
}
static int subarea_enemies(uint16_t address) {
    (void)address;
    /* The native regular-jar exit normally overwrites its enemy table with the
     * main area's table. Both cached rooms already retain their own records. */
    return enabled&&world.started&&actor_scope&&world.room[world.actor[actor_owner].room].subarea==1&&
           !ram()[SMB2_InSubspaceOrJar];
}
static int player_damage(uint16_t address) {
    (void)address;
    if(!enabled||!object_context.active)return 0;
    const Room *r=&world.room[object_context.room];
    return r->friendly[object_context.slot]&&
        (OBJ(ObjectProjectileTimer,object_context.slot)||OBJ(EnemyState,object_context.slot)==4);
}
static void pull(Actor *a) {
    for (unsigned i = 0; i < PLAYER_BYTES; ++i) a->data[i] = ram()[player_address[i]];
}
static void character_stats(unsigned c) {
    unsigned off = prg(SMB2_StatOffsets_BANK, SMB2_StatOffsets+c);
    const uint8_t *stats = assets + SMB2_CharacterStats_BANK*0x4000 + (SMB2_CharacterStats&0x3fff) + off;
    put_bytes(SMB2_CharacterStatsRAM, stats, 23);
    for (unsigned i = 0; i < 4; ++i)
        poke(SMB2_RestorePlayerPalette0+i, prg(SMB2_CharacterPalette_BANK, SMB2_CharacterPalette+4*c+i));
    /* AreaInitialization's four character-specific final carry heights. */
    const unsigned row[]={0,2,1,3}; /* RAM: big lo, small lo, big hi, small hi. */
    for (unsigned i = 0; i < 4; ++i) poke(SMB2_ItemCarryYOffsetsRAM+7*i, prg(1,0x8000+4*row[i]+c));
}
static void push(const Actor *a) {
    for (unsigned i = 0; i < PLAYER_BYTES; ++i) poke(player_address[i], a->data[i]);
    character_stats(a->data[P_CurrentCharacter]);
}
static int actor_x(const Actor *a) { return a->data[P_PlayerXHi]*256+a->data[P_PlayerXLo]; }
static int actor_y(const Actor *a) { return (int16_t)(a->data[P_PlayerYHi]*256+a->data[P_PlayerYLo]); }
static int clamp(int n, int lo, int hi) { return n < lo ? lo : n > hi ? hi : n; }
static bool alive(const Actor *actor) {
    return !actor->fallen && actor->data[P_PlayerState]!=7;
}
static bool shared_camera(void) {
#ifdef NESRECOMP_NET
    if(nes_netplay_active())return false;
#endif
    return !split_offline;
}
bool smb2_coop_play_view_arg(const char *value) {
    if(!value)return false;
    if(!strcmp(value,"shared"))view_argument=0;
    else if(!strcmp(value,"split"))view_argument=1;
    else return false;
    return true;
}
static int shared_width(void) {
    int width,height;
    cyc_video_drawable_size(&width,&height);
    return width && height ? nes_video_geometry_width_for(NES_VIDEO_FIT,width,height) : 426;
}
static unsigned first_living(void) {
    for(unsigned seat=0;seat<world.count;++seat)
        if(alive(&world.actor[seat]))return seat;
    return world.count;
}
static unsigned shared_room(void) {
    if(world.follow_ticks) {
        for(unsigned seat=0;seat<world.count;++seat)
            if(alive(&world.actor[seat]) && world.actor[seat].room==world.follow_source)
                return world.follow_source;
    }
    unsigned seat=first_living();
    return world.actor[seat<world.count?seat:0].room;
}
static int shared_left(unsigned index,int width) {
    const Room *room=&world.room[index];
    if(room->subarea || !room->ram[SMB2_IsHorizontalLevel])
        return (room->subarea?2560:0)+(INDEPENDENT_WIDTH-width)/2;
    int left=INT16_MAX,right=0;
    for(unsigned seat=0;seat<world.count;++seat) {
        const Actor *actor=&world.actor[seat];
        if(actor->room!=index || !alive(actor))continue;
        int x=actor_x(actor);
        if(x<left)left=x;
        if(x>right)right=x;
    }
    int room_width=(room->ram[SMB2_CurrentLevelPages]+1)*INDEPENDENT_WIDTH;
    if(width>room_width)return (room_width-width)/2;
    if(left==INT16_MAX)return 0;
    return clamp((left+right+16-width)/2,0,room_width-width);
}
static void camera(Actor *a, const Room *r) {
    if(a->fallen||a->data[P_PlayerState]==7)return; /* Death falls out of the last live view. */
    if(r->subarea) {a->camera_x=2560;a->camera_y=0;return;}
    if (r->ram[SMB2_IsHorizontalLevel]) {
        a->camera_x = (int16_t)clamp(actor_x(a)-120,0,r->ram[SMB2_CurrentLevelPages]*256);
        a->camera_y = 0;
    } else {
        a->camera_x = 0;
        a->camera_y = (int16_t)clamp(actor_y(a)-120,0,r->ram[SMB2_CurrentLevelPages]*240);
    }
}
static void limit_shared_movement(const int old_x[4],const int old_y[4],const uint8_t old_room[4]) {
    if(!shared_camera())return;
    int width=shared_width();
    int x[4],y[4],dx[4]={0},dy[4]={0};
    for(unsigned seat=0;seat<world.count;++seat) {
        x[seat]=actor_x(&world.actor[seat]);
        y[seat]=actor_y(&world.actor[seat]);
    }
    for(unsigned seat=0;seat<world.count;++seat) {
        const Actor *actor=&world.actor[seat];
        const Room *room=&world.room[actor->room];
        unsigned state=actor->data[P_PlayerState];
        if(!alive(actor)||actor->held_by||actor->room!=old_room[seat]||room->subarea||
           actor->data[P_PlayerLock]||actor->data[P_PlayerRidingCarpet]||actor->data[P_PlayerInRocket])continue;
        for(unsigned other=0;other<world.count;++other) {
            const Actor *peer=&world.actor[other];
            if(other==seat||!alive(peer)||peer->held_by||peer->room!=actor->room||peer->room!=old_room[other])continue;
            if(room->ram[SMB2_IsHorizontalLevel] && state==0) {
                int span=width-32;
                /* Stop outward movement at the edge. If the window shrinks,
                 * never snap a player backward to enforce the new limit. */
                int low=clamp(x[other]-span,0,old_x[seat]);
                int high=x[other]+span;
                if(high<old_x[seat])high=old_x[seat];
                x[seat]=clamp(x[seat],low,high);
            } else if(!room->ram[SMB2_IsHorizontalLevel] && state==1) {
                /* Limit deliberate vine climbing only. Gravity and native
                 * pit deaths stay active even when the party separates. */
                int low=y[other]-(VIEW_HEIGHT-48),high=y[other]+(VIEW_HEIGHT-48);
                if(low>old_y[seat])low=old_y[seat];
                if(high<old_y[seat])high=old_y[seat];
                y[seat]=clamp(y[seat],low,high);
            }
        }
        dx[seat]=x[seat]-actor_x(actor);
        dy[seat]=y[seat]-actor_y(actor);
    }
    for(unsigned seat=0;seat<world.count;++seat) {
        Actor *actor=&world.actor[seat];
        unsigned root=seat;
        while(world.actor[root].held_by)root=world.actor[root].held_by-1;
        if(!dx[root]&&!dy[root])continue;
        int x_now=actor_x(actor)+dx[root],y_now=actor_y(actor)+dy[root];
        actor->data[P_PlayerXHi]=(uint8_t)(x_now>>8);actor->data[P_PlayerXLo]=(uint8_t)x_now;
        actor->data[P_PlayerYHi]=(uint8_t)(y_now>>8);actor->data[P_PlayerYLo]=(uint8_t)y_now;
        if(dx[root])actor->data[P_PlayerXVelocity]=actor->data[P_PlayerXAcceleration]=actor->data[P_PlayerXSubpixel]=0;
        if(dy[root])actor->data[P_PlayerYVelocity]=actor->data[P_PlayerYAcceleration]=actor->data[P_PlayerYSubpixel]=0;
        camera(actor,&world.room[actor->room]);
    }
}
static void push_camera(const Actor *a) {
    poke(SMB2_ScreenBoundaryLeftLo,a->camera_x);
    poke(SMB2_ScreenBoundaryLeftHi,a->camera_x>>8);
    poke(SMB2_ScreenBoundaryRightLo,a->camera_x+255);
    poke(SMB2_ScreenBoundaryRightHi,(a->camera_x+255)>>8);
    poke(SMB2_ScreenYLo,a->camera_y); poke(SMB2_ScreenYHi,a->camera_y>>8);
    poke(SMB2_PlayerScreenX,actor_x(a)-a->camera_x);
    /* SetPlayerScreenPosition deliberately uses CLC/SBC, so screen Y is one
     * less than the world/camera difference. Native downward vine transitions
     * align world Y to odd pixels and test the even screen-Y exit exactly. */
    int y = actor_y(a)-a->camera_y-1;
    poke(SMB2_PlayerScreenYLo,y); poke(SMB2_PlayerScreenYHi,y>>8);
}
static void capture(Room *r) {
    memcpy(r->ram,ram(),sizeof r->ram);
    size_t length; const uint8_t *work = cyc_cart_ram(&length);
    if (length >= sizeof r->work) memcpy(r->work,work,sizeof r->work);
}
static void room_palette(Room *r) {
    /* Consume the original NMI command format without tying room colors to
     * P1's physical PPU. The map renderer already owns terrain presentation. */
    const uint8_t *q=ram()+0x301;unsigned at=0;
    while(at+3<255&&q[at]) {
        unsigned address=q[at]*256+q[at+1],count=q[at+2];
        /* RAM $0301 uses UpdatePPUFromBufferNMI's plain length format.
         * The separate static-buffer uploader has repeat/vertical flags. */
        if(!count||at+3+count>255)break;
        for(unsigned i=0;i<count;++i,++address)if((address&0x3f00)==0x3f00) {
            unsigned index=address&31;if(index>=16&&!(index&3))index-=16;
            r->palette[index]=q[at+3+i]&63;
            if(!(index&3))r->palette[index+16]=r->palette[index];
        }
        at+=3+count;
    }
    poke(0x300,0);poke(0x301,0);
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
static bool receive_carried(Actor *a,CycModRegs *regs) {
    if(!a->transferring)return true;
    /* AreaInitialization's fixed slot five would overwrite an existing item
     * in a visited room. Move the same object's complete state instead. */
    unsigned slot;
    for(slot=OBJECTS;slot>0;--slot)if(!OBJ(EnemyState,slot-1))break;
    if(!slot){++world.failures;return false;}
    --slot;
    for(unsigned field=0;field<OBJECT_FIELDS;++field)object_store(field,slot,a->transfer[field]);
    world.room[a->room].passenger[slot]=a->carrying;
    world.room[a->room].friendly[slot]=a->transfer_owner;
    world.room[a->room].key_id[slot]=a->transfer_key;
    SET_OBJ(EnemyRawDataOffset,slot,0xff); /* Its original room retains consumption. */
    poke(SMB2_ObjectCarriedOver,0);poke(0x12,slot);
    if(!bank(SMB2_CarryObject_BANK,regs))return false;
    regs->x=(uint8_t)slot;
    if(a->transfer[O_ObjectType]==0x38&&ram()[SMB2_TransitionType]==5) {
        /* AreaInitialization_Rocket creates an arriving vehicle, rather than
         * a held item in its takeoff phase. Use its original placement and
         * phase stores in our free slot; the original rocket AI performs
         * the flight, passenger drop and departure. */
        SET_OBJ(ObjectBeingCarriedTimer,slot,0);
        SET_OBJ(EnemyArray_B1,slot,0x38);SET_OBJ(EnemyArray_477,slot,0x38);
        SET_OBJ(ObjectXHi,slot,0);SET_OBJ(ObjectYHi,slot,0);
        SET_OBJ(ObjectXLo,slot,0x78);SET_OBJ(ObjectYLo,slot,0xe0);
        SET_OBJ(ObjectYVelocity,slot,0xf0);
        poke(SMB2_HoldingItem,0);poke(SMB2_PlayerInRocket,1);
        if(!call(SMB2_SetEnemyAttributes,regs))return false;
    } else {
        SET_OBJ(ObjectBeingCarriedTimer,slot,1);
        poke(SMB2_HoldingItem,1);poke(SMB2_ObjectBeingCarriedIndex,slot);
        if(!call(SMB2_CarryObject,regs))return false;
    }
    uint16_t key=a->transfer_key;
    a->transferring=0;a->transfer_key=0;memset(a->transfer,0,sizeof a->transfer);
    pull(a);
    migrate_phantos(key,a);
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
static bool enter_area(Actor *a,CycModRegs *regs) {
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
        poke(SMB2_InSubspaceOrJar,0); /* Pointer-jar entry retains this actor's native jar type. */
        for(unsigned i=0;i<9;++i)poke(SMB2_EnemyState+i,0);
        poke(SMB2_AreaInitialized,0);poke(SMB2_DoAreaTransition,0);poke(SMB2_NeedsScroll,0);
        if(!call(SMB2_LoadWorldCHRBanks,regs)||!bank(0,regs)||!call(SMB2_ApplyAreaTransition,regs))return false;
        dest=current_room();a->room=(uint8_t)dest;pull(a);camera(a,&world.room[dest]);push_camera(a);
        if(!bank(1,regs))return false;
        regs->a=0; /* AreaMainRoutine enters this initializer with A == 0. */
        if(a->transferring)poke(SMB2_ObjectCarriedOver,0);
        if(!call(SMB2_AreaInitialization,regs))return false;
        if(!receive_carried(a,regs))return false;
        capture(&world.room[dest]);memcpy(world.room[dest].palette,palette,32);
    } else {
        load_room(&world.room[dest]);push(a);
        poke(SMB2_CurrentLevelEntryPage,entry);poke(SMB2_TransitionType,type);
        poke(SMB2_DoAreaTransition,0);
        if(!bank(0,regs)||!call(SMB2_ApplyAreaTransition,regs))return false;
        a->room=(uint8_t)dest;pull(a);camera(a,&world.room[dest]);push_camera(a);
        if(!receive_carried(a,regs))return false;
    }
    return true;
}
static bool transition_actor(Actor *a,CycModRegs *regs) {
    /* The original controller has requested a real authored area pointer. */
    if(a->exit_page_valid)poke(SMB2_CurrentLevelPage,a->exit_page);
    else if(!call(SMB2_SetAreaStartPage,regs))return false;
    if(!call(SMB2_FollowCurrentAreaPointer,regs))return false;
    a->exit_page_valid=a->exit_page=0;
    return enter_area(a,regs);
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
static bool subarea_pending(const Actor *a) {
    return !a->fallen&&!a->held_by&&world.room[a->room].subarea!=a->data[P_InSubspaceOrJar];
}
static uint8_t room_object(const Room *r,unsigned field,unsigned slot);
static void cache_object(Room *r,unsigned field,unsigned slot,uint8_t value) {
    item_tags(r,slot,field,value);
    if(slot<9)r->ram[object_address[field]+slot]=value;else r->extra[slot-9][field]=value;
}
static void migrate_phantos(uint16_t key,const Actor *a) {
    if(!key||world.room[a->room].subarea)return;
    Room *dest=&world.room[a->room];
    for(unsigned from=0;from<world.rooms;++from)if(from!=a->room) {
        Room *r=&world.room[from];
        for(unsigned old=0;old<OBJECTS;++old)if(r->phanto_key[old]==key&&
            room_object(r,O_EnemyState,old)==1&&room_object(r,O_ObjectType,old)==0x17) {
            unsigned slot=OBJECTS;
            for(unsigned i=OBJECTS;i>0;--i)if(!OBJ(EnemyState,i-1)){slot=i-1;break;}
            if(slot==OBJECTS){++world.failures;return;}
            uint8_t fields[OBJECT_FIELDS];
            for(unsigned f=0;f<OBJECT_FIELDS;++f)fields[f]=room_object(r,f,old);
            int old_x=(int16_t)(fields[O_ObjectXHi]*256+fields[O_ObjectXLo]);
            int old_y=(int16_t)(fields[O_ObjectYHi]*256+fields[O_ObjectYLo]);
            Packet packet=r->object[old];
            uint32_t stamp=r->phanto_step[old],updates=r->object_updates[old];
            uint8_t owner=r->phanto_owner[old];
            cache_object(r,O_EnemyState,old,0);r->object[old].count=0;
            for(unsigned f=0;f<OBJECT_FIELDS;++f)object_store(f,slot,fields[f]);
            SET_OBJ(EnemyRawDataOffset,slot,0xff);
            /* Match the native key carry-over entry placement and immediate
             * activation, while moving the existing actor instead of cloning it. */
            SET_OBJ(ObjectXHi,slot,a->camera_x>>8);SET_OBJ(ObjectXLo,slot,a->camera_x);
            SET_OBJ(ObjectYHi,slot,a->camera_y>>8);SET_OBJ(ObjectYLo,slot,a->camera_y);
            dest->phanto_key[slot]=key;dest->phanto_timer[slot]=0;
            dest->phanto_owner[slot]=owner;dest->phanto_step[slot]=stamp;
            dest->object_updates[slot]=updates;
            for(unsigned i=0;i<packet.count;++i) {
                packet.sprite[i].x+=(int16_t)(a->camera_x-old_x);
                packet.sprite[i].y+=(int16_t)(a->camera_y-old_y);
            }
            dest->object[slot]=packet;
        }
    }
}
static unsigned passenger_slot(void) {
    for(unsigned i=OBJECTS;i>9;--i)if(!OBJ(EnemyState,i-1))return i-1;
    return OBJECTS;
}
static void lift_passenger(unsigned seat) {
    Actor *a=&world.actor[seat];unsigned below=a->standing_on;
    if(!(a->pressed&0x40)||a->data[P_PlayerState]!=0||a->data[P_PlayerLock]||
       a->data[P_HoldingItem]||a->held_by||!below||below>world.count)return;
    Actor *v=&world.actor[below-1];
    if(v->fallen||v->held_by||v->room!=a->room||v->data[P_PlayerState]!=0)return;
    unsigned slot=passenger_slot();if(slot==OBJECTS)return;
    for(unsigned f=0;f<OBJECT_FIELDS;++f)object_store(f,slot,0);
    SET_OBJ(EnemyState,slot,1);SET_OBJ(ObjectType,slot,0x33);
    SET_OBJ(EnemyRawDataOffset,slot,0xff);SET_OBJ(EnemyArray_46E,slot,4);
    SET_OBJ(ObjectHitbox,slot,4);SET_OBJ(ObjectBeingCarriedTimer,slot,7);
    world.room[a->room].passenger[slot]=(uint8_t)below;
    world.room[a->room].friendly[slot]=(uint8_t)(seat+1);
    a->carrying=(uint8_t)below;a->standing_on=0;v->held_by=(uint8_t)(seat+1);v->standing_on=0;
    poke(SMB2_ObjectBeingCarriedIndex,slot);poke(SMB2_HoldingItem,1);
    poke(SMB2_PlayerState,2);poke(SMB2_PlayerStateTimer,6);poke(SMB2_PlayerAnimationFrame,8);
    poke(SMB2_Player1JoypadPress,a->pressed&~0x40);
    pull(a);
}
static void release_passenger(unsigned seat,unsigned slot,bool thrown) {
    Actor *a=&world.actor[seat];if(!a->carrying||a->carrying>world.count)return;
    Actor *v=&world.actor[a->carrying-1];Room *r=&world.room[a->room];
    if(slot<OBJECTS) {
        int x=room_object(r,O_ObjectXHi,slot)*256+room_object(r,O_ObjectXLo,slot);
        int y=(int16_t)(room_object(r,O_ObjectYHi,slot)*256+room_object(r,O_ObjectYLo,slot))-16;
        v->data[P_PlayerXHi]=(uint8_t)(x>>8);v->data[P_PlayerXLo]=(uint8_t)x;
        v->data[P_PlayerYHi]=(uint8_t)(y>>8);v->data[P_PlayerYLo]=(uint8_t)y;
        v->data[P_PlayerXVelocity]=thrown?room_object(r,O_ObjectXVelocity,slot):0;
        v->data[P_PlayerYVelocity]=thrown?room_object(r,O_ObjectYVelocity,slot):0;
        cache_object(r,O_EnemyState,slot,0);r->passenger[slot]=r->friendly[slot]=0;r->object[slot].count=0;
        if(memory_room()==a->room)SET_OBJ(EnemyState,slot,0);
    }
    v->held_by=0;v->standing_on=0;v->released_step=world.steps;
    v->data[P_PlayerInAir]=1;v->data[P_PlayerDucking]=0;
    if(!v->fallen&&v->data[P_PlayerState]!=7&&v->data[P_PlayerState]!=8)v->data[P_PlayerState]=0;
    v->data[P_PlayerXAcceleration]=v->data[P_PlayerYAcceleration]=0;
    a->carrying=0;a->data[P_HoldingItem]=0;
}
static bool sync_passenger(unsigned seat,CycModRegs *regs,unsigned depth) {
    Actor *a=&world.actor[seat];if(!a->carrying)return true;
    if(depth>=world.count||a->carrying>world.count){++world.failures;return false;}
    unsigned slot=a->data[P_ObjectBeingCarriedIndex];Actor *v=&world.actor[a->carrying-1];
    bool dying=a->data[P_PlayerState]==7||v->data[P_PlayerState]==7;
    if(a->fallen||v->fallen||dying||!a->data[P_HoldingItem]) {
        /* Native throw velocities and position were just written in this room. */
        if(slot<OBJECTS)for(unsigned f=0;f<OBJECT_FIELDS;++f)cache_object(&world.room[a->room],f,slot,object_value(f,slot));
        release_passenger(seat,slot,!a->fallen&&!v->fallen&&!dying);return true;
    }
    uint16_t moved_key=0;
    if(v->room!=a->room&&v->data[P_HoldingItem]) {
        Room *source=&world.room[v->room];unsigned old=v->data[P_ObjectBeingCarriedIndex],dest=passenger_slot();
        if(old>=OBJECTS||dest==OBJECTS){++world.failures;return false;}
        if(room_object(source,O_ObjectType,old)==0x3d)moved_key=key_identity(v->room,old);
        for(unsigned f=0;f<OBJECT_FIELDS;++f)object_store(f,dest,room_object(source,f,old));
        SET_OBJ(EnemyRawDataOffset,dest,0xff);
        world.room[a->room].passenger[dest]=v->carrying;
        world.room[a->room].friendly[dest]=source->friendly[old];
        world.room[a->room].key_id[dest]=moved_key;
        cache_object(source,O_EnemyState,old,0);source->passenger[old]=source->friendly[old]=0;source->object[old].count=0;
        v->data[P_ObjectBeingCarriedIndex]=(uint8_t)dest;
    }
    push(a);push_camera(a);poke(0x12,slot);regs->x=(uint8_t)slot;
    if(!bank(SMB2_CarryObject_BANK,regs)||!call(SMB2_CarryObject,regs))return false;
    int x=OBJ(ObjectXHi,slot)*256+OBJ(ObjectXLo,slot);
    int y=(int16_t)(OBJ(ObjectYHi,slot)*256+OBJ(ObjectYLo,slot))-16;
    bool changed_room=v->room!=a->room;
    v->room=a->room;v->return_room=a->return_room;
    v->data[P_InSubspaceOrJar]=a->data[P_InSubspaceOrJar];v->data[P_InJarType]=a->data[P_InJarType];
    v->data[P_CurrentLevelAreaCopy]=a->data[P_CurrentLevelAreaCopy];
    v->data[P_SubspaceTimer]=a->data[P_SubspaceTimer];
    if(changed_room) {
        /* A released passenger must retain a complete native return context,
         * including its own timed portal, rather than depend on its carrier. */
        for(unsigned f=P_PlayerXHi_Backup;f<PLAYER_BYTES;++f)v->data[f]=a->data[f];
        v->data[P_TransitionType]=a->data[P_TransitionType];
    }
    v->data[P_PlayerXHi]=(uint8_t)(x>>8);v->data[P_PlayerXLo]=(uint8_t)x;
    v->data[P_PlayerYHi]=(uint8_t)(y>>8);v->data[P_PlayerYLo]=(uint8_t)y;
    v->data[P_PlayerXVelocity]=v->data[P_PlayerYVelocity]=0;
    camera(v,&world.room[v->room]);
    migrate_phantos(moved_key,v);
    if(changed_room&&world.room[v->room].subarea==2) {
        unsigned previous_owner=actor_owner;actor_owner=(unsigned)(v-world.actor);
        push(v);push_camera(v);
        bool ok=bank(SMB2_DoorAnimation_Unlocked_BANK,regs)&&call(SMB2_DoorAnimation_Unlocked,regs);
        if(ok)pull(v);
        actor_owner=previous_owner;
        if(!ok){push(a);push_camera(a);return false;}
    }
    bool ok=sync_passenger((unsigned)(v-world.actor),regs,depth+1);
    push(a);push_camera(a);return ok;
}

static bool follow_actor(unsigned seat,const Actor *leader) {
    Actor *actor=&world.actor[seat];
    Room *source=&world.room[actor->room],*destination=&world.room[leader->room];
    unsigned item=actor->data[P_ObjectBeingCarriedIndex];
    bool carrying=actor->data[P_HoldingItem]&&item<OBJECTS&&room_object(source,O_EnemyState,item)==1;
    if(carrying) {
        unsigned free_slot=0;
        while(free_slot<OBJECTS&&room_object(destination,O_EnemyState,free_slot))++free_slot;
        if(free_slot==OBJECTS)return false;
    }

    CycModRegs regs;cyc_mod_regs(&regs);
    if(!cyc_mod_isolate_begin()){++world.failures;return false;}
    if(carrying) {
        for(unsigned field=0;field<OBJECT_FIELDS;++field)actor->transfer[field]=room_object(source,field,item);
        actor->transfer_owner=source->friendly[item];actor->transfer_key=source->key_id[item];
        actor->transferring=1;
        cache_object(source,O_EnemyState,item,0);source->object[item].count=0;
        source->passenger[item]=source->friendly[item]=0;
    }
    actor->data[P_HoldingItem]=carrying;
    static const unsigned location[]={P_PlayerXHi,P_PlayerXLo,P_PlayerYHi,P_PlayerYLo,
        P_CurrentLevelPage,P_CurrentLevelPageX,P_InSubspaceOrJar,P_InJarType,
        P_CurrentLevelAreaCopy,P_SubspaceTimer,P_TransitionType};
    for(unsigned index=0;index<sizeof location/sizeof *location;++index)
        actor->data[location[index]]=leader->data[location[index]];
    for(unsigned field=P_PlayerXHi_Backup;field<PLAYER_BYTES;++field)
        actor->data[field]=leader->data[field];
    actor->room=leader->room;actor->return_room=leader->return_room;
    actor->standing_on=actor->exit_page_valid=0;
    static const unsigned transient[]={P_PlayerXVelocity,P_PlayerYVelocity,P_PlayerXSubpixel,P_PlayerYSubpixel,
        P_PlayerXAcceleration,P_PlayerYAcceleration,P_PlayerCollision,P_PlayerRidingTimer,P_PlayerDucking,
        P_PlayerRidingCarpet,P_PlayerInRocket,P_PlayerLock,P_DoorAnimationTimer,P_DoAreaTransition,
        P_SubspaceDoorTimer,P_SubspaceCoins,P_QuicksandDepth,P_byte_RAM_4EB,P_JumpFloatTimer,P_CrouchJumpTimer};
    for(unsigned index=0;index<sizeof transient/sizeof *transient;++index)
        actor->data[transient[index]]=0;
    if(actor->data[P_PlayerState]!=8) {
        actor->data[P_PlayerState]=actor->data[P_PlayerStateTimer]=actor->data[P_PlayerAnimationFrame]=0;
    }
    actor->data[P_PlayerInAir]=1;

    load_room(destination);camera(actor,destination);push(actor);push_camera(actor);
    actor_scope=true;actor_owner=seat;object_limits(true);
    cyc_mod_allow_isolated_hooks(true);
    /* A follower joins the loaded room at the leader's position. Moving an
     * owned item or passenger uses the same native transfer as a door. */
    bool ok=receive_carried(actor,&regs)&&sync_passenger(seat,&regs,0)&&graphics(actor,&regs);
    if(ok)capture(destination);
    cyc_mod_isolate_end();actor_scope=false;object_limits(world.primary_binding!=0);
    const Room *primary=&world.room[world.actor[0].room];
    if(ok&&(primary==source||primary==destination))commit_world(primary->ram,primary->work);
    return ok;
}

static void follow_shared_party(const uint8_t old_room[4]) {
    if(!shared_camera()||world.pending_mode||world.team_retry) {
        world.follow_ticks=world.follow_seat=0;
        return;
    }
    unsigned first=first_living();
    if(first>=world.count)return;
    bool separated=false;
    for(unsigned seat=0;seat<world.count;++seat)
        if(alive(&world.actor[seat])&&world.actor[seat].room!=world.actor[first].room)separated=true;
    if(!separated) {world.follow_ticks=world.follow_seat=0;return;}

    if(!world.follow_ticks||!alive(&world.actor[world.follow_seat-1])) {
        unsigned leader=first;
        for(unsigned seat=0;seat<world.count;++seat) {
            if(alive(&world.actor[seat])&&world.actor[seat].room!=old_room[seat]) {leader=seat;break;}
        }
        world.follow_seat=(uint8_t)(leader+1);
        world.follow_source=old_room[leader];
        world.follow_ticks=FOLLOW_DELAY;
        return;
    }
    if(--world.follow_ticks)return;
    const Actor *leader=&world.actor[world.follow_seat-1];
    for(unsigned seat=0;seat<world.count;++seat) {
        Actor *actor=&world.actor[seat];
        if(alive(actor)&&!actor->held_by&&actor->room!=leader->room)
            follow_actor(seat,leader);
    }
    world.follow_seat=0;
}

static void support_players(const int *old_y,const uint8_t *old_room) {
    for(unsigned p=0;p<world.count;++p) {
        Actor *a=&world.actor[p];a->standing_on=0;
        if(a->fallen||a->held_by||a->room!=old_room[p]||a->data[P_PlayerState]!=0||(int8_t)a->data[P_PlayerYVelocity]<0)continue;
        int x=actor_x(a),y=actor_y(a);
        int head=32767;unsigned best=0;
        for(unsigned q=0;q<world.count;++q)if(q!=p) {
            const Actor *v=&world.actor[q];
            if(v->fallen||v->held_by||v->data[P_PlayerState]==7||v->room!=a->room||old_room[q]!=old_room[p])continue;
            int offset=(v->data[P_PlayerDucking]||v->data[P_PlayerCurrentSize])?16:0;
            int top=actor_y(v)+offset;
            if(abs(x-actor_x(v))<13&&old_y[p]+32<=old_y[q]+offset+4&&y+32>=top&&top<head) {head=top;best=q+1;}
        }
        if(best) {
            /* A teammate provides a landing surface only while the two bodies
             * overlap. The player on top keeps their own horizontal motion. */
            y=head-32;a->standing_on=(uint8_t)best;a->data[P_PlayerInAir]=0;
            a->data[P_PlayerYVelocity]=a->data[P_PlayerYAcceleration]=0;a->data[P_PlayerCollision]|=4;
            a->data[P_PlayerYHi]=(uint8_t)(y>>8);a->data[P_PlayerYLo]=(uint8_t)y;
            camera(a,&world.room[a->room]);
        }
    }
}
static bool teammate_on_top(unsigned seat) {
    const Actor *support=&world.actor[seat];
    if(support->data[P_PlayerState]!=0)return false;
    for(unsigned i=0;i<world.count;++i) {
        const Actor *upper=&world.actor[i];
        if(upper->standing_on==seat+1&&alive(upper)&&!upper->held_by&&upper->room==support->room&&
           abs(actor_x(upper)-actor_x(support))<13)return true;
    }
    return false;
}
static void step_subarea(unsigned seat) {
    Actor *a=&world.actor[seat];if(!subarea_pending(a)||world.pending_mode)return;
    unsigned source=a->room,kind=a->data[P_InSubspaceOrJar];Room *r=&world.room[source];
    if(kind>2 || (kind&&r->subarea) || (!kind&&(!a->return_room||a->return_room>world.rooms))) {
        ++world.failures;return;
    }
    CycModRegs regs;cyc_mod_regs(&regs);
    if(!cyc_mod_isolate_begin()){++world.failures;return;}
    load_room(r);push(a);push_camera(a);sync_team();
    actor_scope=true;actor_owner=seat;object_limits(true);cyc_mod_allow_isolated_hooks(true);
    bool ok=true;
    if(!kind) {
        unsigned dest=a->return_room-1;
        if(r->subarea==2&&a->data[P_SubspaceCoins])++world.visits;
        a->room=(uint8_t)dest;
        load_room(&world.room[dest]);push(a);sync_team();
        poke(SMB2_CurrentLevelArea,world.room[dest].area);
        poke(SMB2_InSubspaceOrJar,0);poke(SMB2_InJarType,0);
        ok=bank(0,&regs)&&call(SMB2_RestorePlayerPosition,&regs);
        if(ok){a->return_room=0;pull(a);}
    } else {
        int origin_x=kind==2?(a->camera_x+8)&~15:actor_x(a)&~15;
        int origin_y=kind==2?0:actor_y(a)&~15;
        unsigned dest=world.rooms;
        for(unsigned i=0;i<world.rooms;++i) {
            const Room *v=&world.room[i];
            if(v->parent==source+1&&v->subarea==kind&&v->origin_x==origin_x&&v->origin_y==origin_y) {dest=i;break;}
        }
        bool fresh=dest==world.rooms;
        if(fresh&&world.rooms==MAX_ROOMS){++world.failures;ok=false;}
        if(ok) {
            a->return_room=(uint8_t)(source+1);
            if(fresh) {
                Room *v=&world.room[world.rooms++];
                memset(v,0,sizeof *v);memcpy(v->ram,r->ram,2048);memcpy(v->work,r->work,8192);memcpy(v->palette,r->palette,32);
                v->level=r->level;v->area=kind==1?4:r->area;v->subarea=(uint8_t)kind;v->jar=a->data[P_InJarType];
                v->parent=(uint8_t)(source+1);v->origin_x=(int16_t)origin_x;v->origin_y=(int16_t)origin_y;
            } else {load_room(&world.room[dest]);push(a);push_camera(a);sync_team();}
            a->room=(uint8_t)dest;
            poke(SMB2_SubspaceCoins,0);poke(SMB2_CurrentLevelAreaCopy,r->area);
            if(fresh) {
                for(unsigned field=0;field<OBJECT_FIELDS;++field)
                    for(unsigned slot=0;slot<9;++slot)object_store(field,slot,0);
                if(kind==2) {
                    ok=bank(3,&regs)&&call(SMB2_GenerateSubspaceArea,&regs);
                    if(ok){room_palette(&world.room[dest]);poke(SMB2_CurrentMusicIndex,4);poke(SMB2_MusicQueue1,0x20);}
                } else {
                    ok=bank(4,&regs)&&call(SMB2_CopyJarDataToMemory,&regs)&&call(SMB2_CopyEnemyDataToMemory,&regs)&&
                       bank(3,&regs)&&call(SMB2_ClearSubAreaTileLayout,&regs)&&call(SMB2_LoadCurrentPalette,&regs);
                    if(ok){room_palette(&world.room[dest]);poke(SMB2_CurrentMusicIndex,1);poke(SMB2_MusicQueue1,4);}
                }
            } else poke(SMB2_MoveCameraX,(uint8_t)(origin_x-a->camera_x));
            if(ok)ok=bank(0,&regs)&&call(SMB2_UseSubareaScreenBoundaries,&regs);
            if(ok){pull(a);camera(a,&world.room[dest]);push_camera(a);}
        }
    }
    if(ok)ok=receive_carried(a,&regs)&&sync_passenger(seat,&regs,0);
    if(ok) {
        camera(a,&world.room[a->room]);push_camera(a);ok=graphics(a,&regs);
        if(ok){room_palette(&world.room[a->room]);capture(&world.room[a->room]);}
    }
    cyc_mod_isolate_end();actor_scope=false;object_limits(world.primary_binding!=0);
    if(ok&&a->room==world.actor[0].room) {
        commit_world(world.room[a->room].ram,world.room[a->room].work);sync_team();
    }
}
static void step_actor(unsigned seat) {
    Actor *a = &world.actor[seat];
    if (a->fallen) return;
    bool held=a->held_by!=0;
    bool resizing=a->data[P_PlayerState]==8 ||
        (a->data[P_PlayerState]==0&&a->data[P_PlayerCurrentSize]!=(a->data[P_PlayerHealth]<=0x10));
    if((held&&!resizing)||a->released_step==world.steps) {a->previous=nes_input_seat((int)seat+1);a->pressed=0;return;}
    unsigned source=a->room;
    Room *r = &world.room[a->room];
    uint8_t after[2048], work[8192];
    CycModRegs regs;
    cyc_mod_regs(&regs);
    uint8_t frame_counter=ram()[0x10];
    if (!cyc_mod_isolate_begin()) { ++world.failures; return; }
    if (a->room != world.actor[0].room) load_room(r);
    poke(0x10,frame_counter);
    push(a); camera(a,r); push_camera(a);
    uint8_t sampled=nes_input_seat((int)seat+1),buttons=held?0:sampled;
    /* Held bodies still run their native shrink/grow handler, including its
     * keyframes and CHR changes. Their controls remain with the carrier. */
    if(teammate_on_top(seat))buttons&=(uint8_t)~0x80;
    a->pressed=held?0:buttons & (uint8_t)~a->previous;
    poke(SMB2_Player1JoypadHeld,buttons);
    poke(SMB2_Player1JoypadPress,a->pressed);
    a->previous = sampled;
    /* Normal controllers run directly. Running their camera/upload scheduler
     * as well would overwrite the primary room's in-flight scroll work. Jar
     * handlers that return nonlocally retain the real enclosing JSR frame. */
    actor_scope=true;actor_owner=seat;object_limits(true);sync_team();
    cyc_mod_allow_isolated_hooks(true);
    lift_passenger(seat);
    bool nonlocal=a->data[P_PlayerState]==4 || (a->data[P_InJarType] && actor_y(a)<-16);
    bool ok = call(SMB2_SetAreaStartPage,&regs) && bank(0,&regs) &&
        call(nonlocal?(r->ram[SMB2_IsHorizontalLevel]?SMB2_RunFrame_Horizontal:SMB2_RunFrame_Vertical):SMB2_HandlePlayerState,&regs);
    if (ok) {
        pull(a);
        if(subarea_pending(a))poke(SMB2_CurrentLevelArea,r->area);
        if(ram()[SMB2_DoAreaTransition]&&!world.pending_mode)ok=transition_actor(a,&regs);
        if(ok)ok=sync_passenger(seat,&regs,0);
        r=&world.room[a->room];
        camera(a,r);
        if(ok&&!nonlocal&&!world.pending_mode&&!subarea_pending(a)) {push_camera(a);ok=call(SMB2_SetPlayerScreenPosition,&regs);if(ok)pull(a);}
        if (ok) ok = graphics(a,&regs);
        if (ok) {
            memcpy(after,ram(),2048);
            size_t n; const uint8_t *w = cyc_cart_ram(&n);
            if (n >= 8192) memcpy(work,w,8192); else ok=false;
        }
    }
    cyc_mod_isolate_end();
    actor_scope=false;object_limits(world.primary_binding!=0);
    if (!ok) return;
    if(source!=a->room&&source==world.actor[0].room)
        commit_world(world.room[source].ram,world.room[source].work);
    if(!seat) {
        /* P1 can enter a different room too. Preserve its decoded scene before
         * restoring the physical loop's actor/camera projection. */
        memcpy(r->ram,after,2048);memcpy(r->work,work,8192);commit_world(after,work);
    } else if (a->room == world.actor[0].room) {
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
static void share_health_upgrade(const Actor *a) {
    uint8_t cap=a->data[P_PlayerMaxHealth],health=a->data[P_PlayerHealth];
    for(unsigned p=0;p<world.count;++p) {
        world.actor[p].data[P_PlayerMaxHealth]=cap;
        world.actor[p].data[P_PlayerHealth]=health;
    }
    object_context.previous.data[P_PlayerMaxHealth]=cap;
    object_context.previous.data[P_PlayerHealth]=health;
}
static int player_contacts(uint16_t address) {
    (void)address;
    if(!enabled||!object_context.active||contacts_active||!cyc_mod_isolated())return 0;
    CycModRegs incoming;cyc_mod_regs(&incoming);
    if(incoming.x)return 0; /* The original loop still checks NPC pairs once. */
    unsigned bound=object_context.seat,slot=object_context.slot,index=object_context.room;
    Actor *original=&world.actor[bound];uint8_t original_cap=original->data[P_PlayerMaxHealth];
    pull(original);
    if(original->data[P_PlayerMaxHealth]>original_cap)share_health_upgrade(original);
    uint8_t entry[0x14],result[0x14],clipping[2],result_clipping[2];
    memcpy(entry,ram(),sizeof entry);memcpy(result,entry,sizeof result);
    clipping[0]=result_clipping[0]=ram()[0xee];clipping[1]=result_clipping[1]=ram()[0xef];
    uint8_t held=ram()[SMB2_Player1JoypadHeld],pressed=ram()[SMB2_Player1JoypadPress];
    CycModRegs returned=incoming;returned.x=(uint8_t)slot;
    returned.p=(uint8_t)((returned.p&~0x82)|(slot?0:2));
    bool carpet=OBJ(ObjectType,slot)==0x41;
    uint8_t carpet_contacts[4]={0},carpet_base=OBJ(EnemyCollision,slot)&(uint8_t)~0x60;
    contacts_active=true;
    /* Only the native player tail repeats. AI, motion, timers, NPC collisions
     * and rendering stay in the one original object update. */
    for(unsigned p=0;p<world.count;++p) {
        Actor *a=&world.actor[p];
        if(a->fallen||a->room!=index)continue;
        unsigned state=OBJ(EnemyState,slot);
        if(!state||state==2||state==5||OBJ(ObjectBeingCarriedTimer,slot)||(OBJ(EnemyCollision,slot)&0x80))break;
        if(OBJ(ObjectType,slot)==0x3c&&world.room[index].door_owner[slot]&&
           world.room[index].door_owner[slot]!=p+1)continue;
        put_bytes(0,entry,sizeof entry);push(a);push_camera(a);
        poke(SMB2_Player1JoypadHeld,a->previous);poke(SMB2_Player1JoypadPress,a->pressed);
        int x=OBJ(ObjectXHi,slot)*256+OBJ(ObjectXLo,slot);
        unsigned mask=0;
        for(unsigned i=0;i<4;++i)if(x+(int)i*8-a->camera_x<0||x+(int)i*8-a->camera_x>255)mask|=8u>>i;
        poke(0xee,mask);poke(0xef,clipping[1]);
        object_context.seat=(uint8_t)p;
        uint8_t cap=a->data[P_PlayerMaxHealth];
        CycModRegs regs=incoming;
        /* A carpet's on-top/inside flags belong to the tested player. Without
         * this reset a later contact inherits the previous player's landing. */
        if(carpet)SET_OBJ(EnemyCollision,slot,carpet_base);
        bool ok=call(SMB2_CheckObjectCollision_Loop,&regs);
        if(carpet) {
            carpet_contacts[p]=OBJ(EnemyCollision,slot)&0x60;
            carpet_base=OBJ(EnemyCollision,slot)&(uint8_t)~0x60;
        }
        pull(a);
        if(a->data[P_PlayerMaxHealth]>cap)share_health_upgrade(a);
        if(p==object_context.anchor)memcpy(object_context.previous.data,a->data,PLAYER_BYTES);
        if(p==bound) {
            memcpy(result,ram(),sizeof result);
            result_clipping[0]=ram()[0xee];result_clipping[1]=ram()[0xef];
            held=ram()[SMB2_Player1JoypadHeld];pressed=ram()[SMB2_Player1JoypadPress];returned=regs;
        }
        if(!ok)break;
    }
    if(carpet) {
        Room *r=&world.room[index];unsigned rider=r->carpet_rider[slot];
        if(!rider||rider>world.count||!(carpet_contacts[rider-1]&0x20)) {
            if(rider&&rider<=world.count) {
                world.actor[rider-1].data[P_PlayerRidingCarpet]=0;
                if(rider-1==object_context.anchor)object_context.previous.data[P_PlayerRidingCarpet]=0;
            }
            rider=0;
            for(unsigned p=0;p<world.count;++p)if(carpet_contacts[p]&0x20) {
                bool already_riding=false;
                for(unsigned other=0;other<OBJECTS;++other)
                    if(other!=slot&&r->carpet_rider[other]==p+1){already_riding=true;break;}
                if(!already_riding){rider=p+1;break;}
            }
        }
        r->carpet_rider[slot]=(uint8_t)rider;
        SET_OBJ(EnemyCollision,slot,carpet_base|(rider?carpet_contacts[rider-1]:0));
    }
    contacts_active=false;object_context.seat=(uint8_t)bound;
    push(original);push_camera(original);
    put_bytes(0,result,sizeof result);poke(0xee,result_clipping[0]);poke(0xef,result_clipping[1]);
    poke(SMB2_Player1JoypadHeld,held);poke(SMB2_Player1JoypadPress,pressed);
    returned.s=incoming.s;cyc_mod_set_regs(&returned);
    return 1;
}
static int object_entry(uint16_t address) {
    (void)address;
    if(!enabled||!world.started||actor_scope||object_context.active)return 0;
    CycModRegs regs;cyc_mod_regs(&regs);
    if(regs.x>=OBJECTS)return 0;
    unsigned anchor=world_scope?world_owner:0,index=world.actor[anchor].room,slot=regs.x;
    Room *r=&world.room[index];
    unsigned type=OBJ(ObjectType,slot);
    if(type==0x3d&&OBJ(EnemyState,slot))key_identity(index,slot);
    if(type==0x17&&OBJ(EnemyState,slot)&&!r->phanto_key[slot]) {
        for(unsigned i=0;i<OBJECTS;++i)if(OBJ(EnemyState,i)==1&&OBJ(ObjectType,i)==0x3d) {
            r->phanto_key[slot]=key_identity(index,i);
            r->phanto_timer[slot]=ram()[SMB2_PhantoActivateTimer];
            r->phanto_step[slot]=UINT32_MAX;break;
        }
    }
    if(type==0x17&&r->phanto_key[slot]&&r->phanto_step[slot]==world.steps)return 1;
    Packet *packet=&r->object[slot];packet->count=0;
    if(world.room[index].passenger[slot])return 1; /* Real character art/physics stays in Actor. */
    if(!OBJ(EnemyState,slot))return 0;
    if(OBJ(ObjectType,slot)==0x3f&&OBJ(EnemyState,slot)==1&&world.mushroom[OBJ(EnemyVariable,slot)&1]) {
        SET_OBJ(EnemyState,slot,0);
        for(unsigned p=0;p<world.count;++p)if(world.actor[p].room==index&&world.actor[p].data[P_HoldingItem]&&
            world.actor[p].data[P_ObjectBeingCarriedIndex]==slot) {
            world.actor[p].data[P_HoldingItem]=0;if(p==anchor)poke(SMB2_HoldingItem,0);
        }
        return 1; /* Another copy of the same authored upgrade was consumed. */
    }
    /* Native object behaviors read a single player structure. Bind that view
     * to the actual carrier, otherwise the nearest living player in this room.
     * The native object loop still visits this object exactly once. */
    pull(&world.actor[anchor]);
    unsigned seat=anchor;int distance=0x7fffffff;
    int x=OBJ(ObjectXHi,slot)*256+OBJ(ObjectXLo,slot);
    int y=(int16_t)(OBJ(ObjectYHi,slot)*256+OBJ(ObjectYLo,slot));
    bool relevant=false;
    if(shared_camera()&&index==shared_room()&&!r->subarea&&r->ram[SMB2_IsHorizontalLevel]) {
        int width=shared_width(),left=shared_left(index,width);
        relevant=x>=left-64&&x<left+width+64;
    }
    for(unsigned p=0;p<world.count;++p) {
        const Actor *a=&world.actor[p];if(a->room!=index||a->fallen)continue;
        if(a->data[P_HoldingItem]&&a->data[P_ObjectBeingCarriedIndex]==slot) {
            seat=p;relevant=true;world.room[index].friendly[slot]=(uint8_t)(p+1);break;
        }
        if(x>=a->camera_x-64&&x<a->camera_x+320&&y>=a->camera_y-64&&y<a->camera_y+304)relevant=true;
        int d=abs(actor_x(a)-x)+abs(actor_y(a)-y);
        if(d<distance) {distance=d;seat=p;}
    }
    if(type==0x17&&r->phanto_key[slot]) {
        for(unsigned p=0;p<world.count;++p) {
            const Actor *a=&world.actor[p];unsigned carried=a->data[P_ObjectBeingCarriedIndex];
            if(a->room==index&&!a->fallen&&a->data[P_HoldingItem]&&carried<OBJECTS&&
               OBJ(EnemyState,carried)==1&&OBJ(ObjectType,carried)==0x3d&&
               r->key_id[carried]==r->phanto_key[slot]) {
                r->phanto_owner[slot]=(uint8_t)(p+1);relevant=true;break;
            }
        }
        unsigned owner=r->phanto_owner[slot];
        if(owner&&owner<=world.count&&world.actor[owner-1].room==index&&!world.actor[owner-1].fallen)seat=owner-1;
    }
    if(!relevant) {
        /* Authored placements stay owned while inactive. Disposable generated
         * enemies/projectiles and defeated actors may retire outside the union. */
        unsigned state=OBJ(EnemyState,slot);
        /* Death and smoke finish through their native handlers: bosses create
         * their authored doors there, and the last Fryguy flame resolves here. */
        if(state!=2&&state!=5) {
            if(state>=2 || (OBJ(EnemyRawDataOffset,slot)==0xff&&type<0x32&&!r->phanto_key[slot]))SET_OBJ(EnemyState,slot,0);
            return 1;
        }
    }
    if(OBJ(ObjectType,slot)==0x3c) {
        unsigned entrant=world.room[index].door_owner[slot];
        if(world.room[index].subarea&&entrant&&entrant<=world.count&&
           (world.actor[entrant-1].room!=index||world.actor[entrant-1].fallen)) {
            SET_OBJ(EnemyState,slot,0);world.room[index].door_owner[slot]=0;return 1;
        }
        if(entrant&&entrant<=world.count&&world.actor[entrant-1].room==index&&
           !world.actor[entrant-1].fallen&&(world.room[index].subarea||world.actor[entrant-1].data[P_DoorAnimationTimer]))seat=entrant-1;
    }
    if(type==0x41) {
        unsigned rider=r->carpet_rider[slot];
        if(rider&&rider<=world.count&&world.actor[rider-1].room==index&&!world.actor[rider-1].fallen)seat=rider-1;
        else r->carpet_rider[slot]=0;
    }
    if(type==0x38&&r->friendly[slot]) {
        unsigned rider=r->friendly[slot]-1;
        if(rider<world.count&&world.actor[rider].room==index&&!world.actor[rider].fallen&&
           world.actor[rider].data[P_PlayerInRocket])seat=rider;
    }
    if(OBJ(ObjectType,slot)==0x42||OBJ(ObjectType,slot)==0x43||OBJ(ObjectType,slot)==0x2d) {
        unsigned entrant=world.room[index].exit_owner[slot];
        if(entrant&&entrant<=world.count&&world.actor[entrant-1].room==index&&!world.actor[entrant-1].fallen)seat=entrant-1;
        else if(type==0x2d&&r->hawkmouth_cleared) {
            /* The original campaign discards this room after one entrant.
             * Keep its cleared mouth available to later teammates. The native
             * contact, swallowing, closing and destination handlers still run
             * for each entrant, with their original animation timing. */
            r->exit_owner[slot]=0;
            SET_OBJ(EnemyArray_480,slot,0x30);
            SET_OBJ(EnemyArray_B1,slot,0);
            SET_OBJ(ObjectTimer2,slot,0xff);
        }
    }
    if(type==0x17&&r->phanto_key[slot])r->phanto_step[slot]=world.steps;
    ++world.room[index].object_updates[slot];
    poke(0xf4,0x40); /* Every object gets a fresh native art packet, without OAM contention. */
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
        poke(SMB2_SpriteTempScreenX,x-a->camera_x);poke(SMB2_SpriteTempScreenY,y-a->camera_y);
    }
    poke(SMB2_Player1JoypadHeld,a->previous);poke(SMB2_Player1JoypadPress,a->pressed);
    return 0;
}
static void object_return(void) {
    if(world.primary_binding&&!actor_scope&&!world_scope) {
        CycModRegs regs;cyc_mod_regs(&regs);
        if((uint8_t)(regs.s-world.primary_stack)<128) {world.primary_binding=0;object_limits(false);}
    }
    if(!object_context.active)return;
    CycModRegs regs;cyc_mod_regs(&regs);
    /* Includes the original door handler's deliberate nonlocal return. */
    if((uint8_t)(regs.s-object_context.stack)>=128)return;
    unsigned slot=object_context.slot,seat=object_context.seat,anchor=object_context.anchor;
    Actor *a=&world.actor[seat];uint8_t max_health=a->data[P_PlayerMaxHealth],door_timer=a->data[P_DoorAnimationTimer];pull(a);
    if(OBJ(ObjectType,slot)==0x3c&&!door_timer&&a->data[P_DoorAnimationTimer])
        world.room[object_context.room].door_owner[slot]=(uint8_t)(seat+1);
    if((OBJ(ObjectType,slot)==0x42||OBJ(ObjectType,slot)==0x43||OBJ(ObjectType,slot)==0x2d)&&
       a->data[P_PlayerState]==6&&!world.room[object_context.room].exit_owner[slot])
        world.room[object_context.room].exit_owner[slot]=(uint8_t)(seat+1);
    if(OBJ(ObjectType,slot)==0x2d&&a->data[P_PlayerState]==6)
        world.room[object_context.room].hawkmouth_cleared=1;
    Packet *packet=&world.room[object_context.room].object[slot];
    int x=OBJ(ObjectXHi,slot)*256+OBJ(ObjectXLo,slot);
    int y=(int16_t)(OBJ(ObjectYHi,slot)*256+OBJ(ObjectYLo,slot));
    int sx=x-(seat==anchor?object_context.previous.camera_x:a->camera_x);
    int sy=y-(seat==anchor?object_context.previous.camera_y:a->camera_y);
    for(unsigned i=0;i<64;++i) {
        const uint8_t *o=ram()+0x200+4*i;if(o[0]>=0xef)continue;
        Sprite *v=&packet->sprite[packet->count++];
        v->x=(int16_t)(x+(int8_t)(o[3]-sx));v->y=(int16_t)(y+(int8_t)(o[0]+1-sy));
        v->tile=o[1];v->attr=o[2];
    }
    if(a->data[P_PlayerMaxHealth]>max_health)share_health_upgrade(a);
    if(seat!=anchor) {push(&object_context.previous);push_camera(&object_context.previous);}
    put_bytes(0x200,object_context.oam,256);
    poke(SMB2_Player1JoypadHeld,object_context.held);poke(SMB2_Player1JoypadPress,object_context.pressed);
    object_context.active=false;
}
static int object_bounds(uint16_t address) {
    (void)address;
    if(!enabled||memory_room()<0)return 0;
    CycModRegs regs;cyc_mod_regs(&regs);unsigned slot=regs.x;if(slot>=OBJECTS)return 0;
    int x=OBJ(ObjectXHi,slot)*256+OBJ(ObjectXLo,slot);
    int y=(int16_t)(OBJ(ObjectYHi,slot)*256+OBJ(ObjectYLo,slot));
    int cx=ram()[SMB2_ScreenBoundaryLeftHi]*256+ram()[SMB2_ScreenBoundaryLeftLo];
    int cy=ram()[SMB2_ScreenYHi]*256+ram()[SMB2_ScreenYLo];
    int left=cx,right=cx+INDEPENDENT_WIDTH;
    unsigned index=(unsigned)memory_room();
    const Room *room=&world.room[index];
    if(shared_camera()&&index==shared_room()&&!room->subarea&&room->ram[SMB2_IsHorizontalLevel]) {
        int width=shared_width();
        left=shared_left(index,width);right=left+width;
    }
    unsigned clipping=0;
    for(unsigned i=0;i<4;++i)if(x+(int)i*8<left||x+(int)i*8>=right)clipping|=8u>>i;
    poke(0xee,clipping);
    unsigned type=OBJ(ObjectType,slot);
    poke(0xef,(y+((type==0x2c||type==0x1f)?34:16)-cy)>>8);
    if(OBJ(EnemyState,slot)==2&&(y>=cy+256||x<left-64||x>=right+64))SET_OBJ(EnemyState,slot,0);
    return 1; /* Camera clipping must never erase another player's actor. */
}
static int object_destroy(uint16_t address) {
    (void)address;
    if(!enabled||memory_room()<0)return 0;
    CycModRegs regs;cyc_mod_regs(&regs);if(regs.x>=OBJECTS)return 0;
    SET_OBJ(EnemyState,regs.x,0);
    return 1; /* Retain the authored record's consumed/activated bit. */
}
static bool activate_room(unsigned index,CycModRegs *regs) {
    if(ram()[SMB2_BossBeaten]||ram()[SMB2_InSubspaceOrJar]==2)return true;
    bool horizontal=ram()[SMB2_IsHorizontalLevel]!=0;
    if(!bank(1,regs))return false;
    if(horizontal&&shared_camera()&&index==shared_room()&&!world.room[index].subarea) {
        int width=shared_width(),left=shared_left(index,width);
        int limit=(ram()[SMB2_CurrentLevelPages]+1)*INDEPENDENT_WIDTH;
        unsigned seat=room_owner(index);
        push(&world.actor[seat]);push_camera(&world.actor[seat]);
        for(int at=clamp((left-32)&~15,0,limit),end=clamp(left+width+32,0,limit);at<end;at+=16) {
            poke(5,at);poke(6,at>>8);
            if(!call(SMB2_CheckObjectHorizontalSpawnBoundaries_InitializePage,regs))return false;
        }
    }
    for(unsigned p=0;p<world.count;++p) {
        Actor *a=&world.actor[p];if(a->room!=index||a->fallen)continue;
        push(a);push_camera(a);
        int start=(horizontal?a->camera_x:a->camera_y)-32;
        int end=start+(horizontal?320:304),limit=world.room[index].subarea?2816:(ram()[SMB2_CurrentLevelPages]+1)*256;
        start=clamp(start&~15,0,limit);end=clamp(end,0,limit);
        for(int at=start;at<end;at+=16) {
            poke(5,at);poke(6,at>>8);
            if(!call(horizontal?SMB2_CheckObjectHorizontalSpawnBoundaries_InitializePage:
                                SMB2_CheckObjectVerticalSpawnBoundaries_InitializePage,regs))return false;
        }
    }
    return true;
}
static bool controlled_world(unsigned index) {
    unsigned seat=room_owner(index);
    if(seat==world.count)return false;
    Room *r=&world.room[index]; Actor *a=&world.actor[seat];
    CycModRegs regs; cyc_mod_regs(&regs);
    uint8_t frame_counter=ram()[0x10];
    uint8_t mode=ram()[SMB2_GameMode];
    if (!cyc_mod_isolate_begin()) { ++world.failures; return false; }
    load_room(r); push(a); push_camera(a);
    poke(0x10,frame_counter);
    for (unsigned i=0;i<64;++i)poke(0x200+i*4,0xf8);
    world_scope=true;world_owner=seat;object_limits(true);
    sync_team();poke(SMB2_GameMode,mode);
    cyc_mod_allow_isolated_hooks(true);
    /* The full native caller supplies the frames that a door's nonlocal return
     * unwinds. Calling AreaMainRoutine alone would escape into a display wait. */
    bool ok=activate_room(index,&regs);
    push(a);push_camera(a);
    /* Room RAM may have been captured by another controller. Inputs belong to
     * the bound actor, including when that actor is the room's anchor. */
    poke(SMB2_Player1JoypadHeld,a->previous);poke(SMB2_Player1JoypadPress,a->pressed);
    if(ok)ok=call(SMB2_RunFrame_Common,&regs);
    if(ok) {
        pull(a);room_palette(r);capture(r);
        if(ram()[SMB2_DoAreaTransition]&&!world.pending_mode) {
            ok=transition_actor(a,&regs);
            if(ok&&seat==0) {
                /* Prime the native scroll work without waiting through a PPU
                 * room reload. All local views already render the decoded map. */
                poke(0x502,0);
                if(!bank(0,&regs)||!call(ram()[SMB2_IsHorizontalLevel]?SMB2_InitializeAreaHorizontal:SMB2_InitializeAreaVertical,&regs)||
                   !call(SMB2_RememberAreaInitialState,&regs))ok=false;
                if(ok) {pull(a);camera(a,&world.room[a->room]);room_palette(&world.room[a->room]);capture(&world.room[a->room]);}
            }
        }
        else native_timers_done|=(uint8_t)(1u<<seat);
        if(ok) {
            pull(a);
            /* A native door can finish during the room's world pass. Move a
             * passenger on that same step, before another room sees it. */
            ok=sync_passenger(seat,&regs,0);
            if(ok){camera(a,&world.room[a->room]);ok=graphics(a,&regs);}
            if(ok)capture(&world.room[a->room]);
        }
    }
    cyc_mod_isolate_end();
    world_scope=false;object_limits(world.primary_binding!=0);
    if(ok && (index==world.actor[0].room||seat==0)) {
        Room *committed=&world.room[world.actor[0].room];
        commit_world(committed->ram,committed->work);
        sync_team();poke(SMB2_GameMode,committed->ram[SMB2_GameMode]);
    }
    return ok;
}
static void step_actor_timers(unsigned seat) {
    Actor *a=&world.actor[seat];
    CycModRegs regs;cyc_mod_regs(&regs);
    uint8_t frame_counter=ram()[0x10];
    if(!cyc_mod_isolate_begin()){++world.failures;return;}
    load_room(&world.room[a->room]);push(a);poke(0x10,frame_counter);
    actor_scope=true;actor_owner=seat;
    cyc_mod_allow_isolated_hooks(true);
    /* The room anchor already ran this native tail in RunFrame_Common.
     * Other occupants need the same state timers AND the original eight-frame
     * star countdown/music restoration, without another room or enemy tick. */
    regs.x=3;
    bool ok=call(SMB2_DecrementPlayerStateTimers_Loop,&regs);
    if(ok)pull(a);
    cyc_mod_isolate_end();actor_scope=false;
    object_limits(world.primary_binding!=0);
}
static int area_reset(uint16_t address) {
    (void)address;
    if(!world_scope&&!actor_scope&&!world.primary_binding)return 0;
    Actor *a=&world.actor[object_context.active?object_context.seat:world_scope?world_owner:actor_scope?actor_owner:0];
    a->exit_page_valid=0;
    capture_exit_page((unsigned)(a-world.actor));
    unsigned carried=ram()[SMB2_ObjectBeingCarriedIndex];
    a->transfer_key=0;
    if(ram()[SMB2_HoldingItem]&&carried<OBJECTS&&OBJ(EnemyState,carried)==1) {
        for(unsigned field=0;field<OBJECT_FIELDS;++field)a->transfer[field]=object_value(field,carried);
        a->transfer_owner=world.room[a->room].friendly[carried];
        if(OBJ(ObjectType,carried)==0x3d)a->transfer_key=key_identity(a->room,carried);
        a->transferring=1;
    } else poke(SMB2_HoldingItem,0); /* A used key or destroyed item is no longer carried. */
    poke(SMB2_ObjectCarriedOver,0);
    for(unsigned i=0;i<OBJECTS;++i) {
        int x=OBJ(ObjectXHi,i)*256+OBJ(ObjectXLo,i);
        int y=OBJ(ObjectYHi,i)*256+OBJ(ObjectYLo,i);
        unsigned owner=world.room[a->room].door_owner[i];
        if(world.room[a->room].exit_owner[i]==(unsigned)(a-world.actor)+1) {
            poke(SMB2_CrystalAndHawkmouthOpenSize,0x30);poke(SMB2_HawkmouthClosing,0);
            world.room[a->room].exit_owner[i]=0;
        }
        bool door=OBJ(ObjectType,i)==0x3c&&owner==(unsigned)(a-world.actor)+1&&
            (world.room[a->room].subarea||(abs(x-actor_x(a))<32&&abs(y-actor_y(a))<64));
        if(door || (ram()[SMB2_HoldingItem]&&i==carried)) {
            SET_OBJ(EnemyState,i,0);world.room[a->room].object[i].count=0;
            world.room[a->room].passenger[i]=world.room[a->room].friendly[i]=0;
            world.room[a->room].door_owner[i]=0;
        }
    }
    poke(SMB2_SubspaceTimer,0);poke(SMB2_SubspaceDoorTimer,0);
    capture(&world.room[a->room]);
    /* Keep the room and its consumed placements. Only this actor departs. */
    return 1;
}
static int lose_life(uint16_t address) {
    (void)address;
    if(!enabled||!world.started)return 0;
    unsigned seat=object_context.active?object_context.seat:actor_scope?actor_owner:world_scope?world_owner:0;
    Actor *a=&world.actor[seat];
    a->fallen=1;
    if(ram()[SMB2_HoldingItem]) {
        unsigned item=ram()[SMB2_ObjectBeingCarriedIndex];
        if(item<OBJECTS)SET_OBJ(ObjectBeingCarriedTimer,item,0);
        poke(SMB2_HoldingItem,0);
    }
    poke(SMB2_PlayerLock,1);
    return 1; /* Individual deaths never enter the native stock/title-card path. */
}
static int campaign_input(uint16_t address) {
    (void)address;
    if(enabled&&world.progressing) {
        CycModRegs regs;cyc_mod_regs(&regs);
        if(regs.x==1)poke(SMB2_Player1JoypadPress,nes_input_seat((int)world.finisher+1));
    }
    return 0; /* Keep native polling, edge filtering and button semantics. */
}
static void capture_exit_page(unsigned seat) {
    Actor *a=&world.actor[seat];const Room *r=&world.room[a->room];
    for(unsigned s=0;s<OBJECTS;++s) {
        unsigned type=room_object(r,O_ObjectType,s);
        if(r->exit_owner[s]!=seat+1||!room_object(r,O_EnemyState,s)||
           (type!=0x42&&type!=0x43))continue;
        /* Swallowing can move a character across a page boundary. The
         * authored destination belongs to the Hawkmouth which claimed the
         * exit, not that character's subsequent animation position. The boss
         * mouth supplies its own fixed page after DoAreaReset; preserve it. */
        unsigned page=room_object(r,O_ObjectXHi,s);
        if(!r->ram[SMB2_IsHorizontalLevel])page=(room_object(r,O_ObjectYHi,s)*256+room_object(r,O_ObjectYLo,s))/240;
        a->exit_page=(uint8_t)page;a->exit_page_valid=1;return;
    }
}
static int campaign_exit_page(uint16_t address) {
    (void)address;
    /* The native campaign driver clears GameMode before Bonus Chance. The
     * recorded handoff remains pending until its original pointer is used. */
    if(!enabled||!world.progressing||ram()[SMB2_CurrentLevel]!=world.level)return 0;
    const Actor *a=&world.actor[world.finisher];
    if(a->exit_page_valid)poke(SMB2_CurrentLevelPage,a->exit_page);
    return 0; /* The original pointer lookup still executes. */
}
static int campaign_driver(uint16_t address) {
    (void)address;
    /* P1's native jar handler deliberately unwinds past RunFrame_Common.
     * Catch its actual mode boundary too, including a warp to the same world. */
    unsigned mode=ram()[SMB2_GameMode];
    if(enabled&&world.started&&!world.progressing&&!actor_scope&&!world_scope&&(mode==3||mode==4)) {
        if(mode==3)capture_exit_page(0);
        world.progressing=1;world.finisher=0;world.pending_mode=0;
        world.primary_binding=0;object_limits(false);rendered_frame=UINT64_MAX;
    }
    return 0;
}
static void handoff_progression(void) {
    unsigned seat=world.pending_seat,mode=world.pending_mode;
    Actor *a=&world.actor[seat];const Room *r=&world.room[a->room];
    if(mode==3)capture_exit_page(seat);
    /* The existing campaign driver resumes with the actual finisher's room and
     * authored exit pointers. Keep its live CPU stack and its one hardware clock. */
    put_bytes(0x14,r->ram+0x14,0xec);put_bytes(0x300,r->ram+0x300,0x500);
    put_bytes(0x6000,r->work,8192);push(a);push_camera(a);sync_team();
    poke(SMB2_GameMode,mode);poke(SMB2_DoAreaTransition,0);
    poke(SMB2_Player1JoypadHeld,nes_input_seat((int)seat+1));poke(SMB2_Player1JoypadPress,0);
    world.progressing=1;world.finisher=(uint8_t)seat;world.pending_mode=0;
    world.primary_binding=0;object_limits(false);
    rendered_frame=UINT64_MAX;
}
static int frame(uint16_t address) {
    (void)address;
    if(actor_scope)return 1; /* Controller wrapper ends here; no duplicate world pass. */
    if(world_scope)return 0;
    const Smb2CoopRoster *roster = smb2_coop_current_roster();
    if (!enabled || !roster || !ram()[SMB2_AreaInitialized]) return 0;
    bool primary_ran=world.primary_ran!=0;world.primary_ran=0;
    if (world.started && (world.level != ram()[SMB2_CurrentLevel] ||
                         ((world.team_retry||world.progressing) && !ram()[SMB2_GameMode]))) {
        uint32_t failures=world.failures;
        memset(&world,0,sizeof world);world.version=WORLD_VERSION;world.failures=failures;
    }
    unsigned room=world.started?world.actor[0].room:current_room();
    if(world.started) {
        /* RAM is canonical between steps, including native pause/resource
         * handlers and explicit QA writes. Isolated updates share the cells. */
        world.lives=ram()[SMB2_ExtraLives];world.continues=ram()[SMB2_Continues];world.coins=ram()[SMB2_SlotMachineCoins];
        world.mushroom[0]=ram()[SMB2_Mushroom1Pulled];world.mushroom[1]=ram()[SMB2_Mushroom2Pulled];
        world.oneup=ram()[SMB2_Mushroom1upPulled];world.visits=ram()[SMB2_SubspaceVisits];
        world.key_used=ram()[SMB2_KeyUsed];
    }
    capture(&world.room[room]);
    if (!world.started) {
        world.started=1; world.count=roster->count; world.level=ram()[SMB2_CurrentLevel];
        world.next_key=1;world.key_used=ram()[SMB2_KeyUsed];
        world.lives=ram()[SMB2_ExtraLives];world.continues=ram()[SMB2_Continues];world.coins=ram()[SMB2_SlotMachineCoins];
        world.mushroom[0]=ram()[SMB2_Mushroom1Pulled];world.mushroom[1]=ram()[SMB2_Mushroom2Pulled];
        world.oneup=ram()[SMB2_Mushroom1upPulled];world.visits=ram()[SMB2_SubspaceVisits];
        for(unsigned p=0;p<world.count;++p) {
            pull(&world.actor[p]);world.actor[p].room=(uint8_t)room;
            world.actor[p].released_step=UINT32_MAX;
            world.actor[p].data[P_CurrentCharacter]=roster->character[p];
            if(p)world.actor[p].data[P_PlayerLock]=0;
        }
    }
    Actor *primary=&world.actor[0];primary->room=(uint8_t)room;pull(primary);
    if(primary_ran) {primary->previous=ram()[SMB2_Player1JoypadHeld];primary->pressed=ram()[SMB2_Player1JoypadPress];}
    camera(primary,&world.room[room]);
    native_timers_done=0;
    int old_x[4],old_y[4];uint8_t old_room[4];
    for(unsigned p=0;p<world.count;++p){old_x[p]=actor_x(&world.actor[p]);old_y[p]=actor_y(&world.actor[p]);old_room[p]=world.actor[p].room;}
    step_subarea(0);
    for(unsigned p=primary_ran?1:0;p<world.count;++p) step_actor(p);
    limit_shared_movement(old_x,old_y,old_room);
    support_players(old_y,old_room);
    for(unsigned i=0;i<world.rooms;++i)if(i!=room)controlled_world(i);
    unsigned owner=room_owner(room);
    bool replaced=true;
    if(owner<world.count)controlled_world(room);
    if(world.pending_mode) {handoff_progression();++world.steps;return 1;}
    for(unsigned p=0;p<world.count;++p)step_subarea(p);
    for(unsigned p=0;p<world.count;++p) {
        Actor *a=&world.actor[p];
        if(a->carrying&&(a->fallen||world.actor[a->carrying-1].fallen||a->data[P_PlayerState]==7||
                        world.actor[a->carrying-1].data[P_PlayerState]==7))
            release_passenger(p,a->data[P_ObjectBeingCarriedIndex],false);
    }
    follow_shared_party(old_room);
    bool all_fallen=true;
    for(unsigned p=0;p<world.count;++p)if(!world.actor[p].fallen)all_fallen=false;
    if(all_fallen&&!world.team_retry) {
        --world.lives;sync_team();poke(SMB2_GameMode,world.lives?1:2);world.team_retry=1;
    }
    sync_team();
    for(unsigned p=replaced?0:1;p<world.count;++p)
        if(!(native_timers_done&(1u<<p)))step_actor_timers(p);
    if(replaced) {
        bool handoff=primary->room!=room;
        if(handoff) {
            const uint8_t *scene=world.room[primary->room].ram;
            put_bytes(0xc8,scene+0xc8,4);put_bytes(0xce,scene+0xce,0x1b);
            put_bytes(0x4be,scene+0x4be,4);put_bytes(0x500,scene+0x500,0x1d);
            poke(SMB2_AreaInitialized,1);poke(SMB2_NeedsScroll,0);
        }
        for(unsigned i=0;i<PLAYER_BYTES;++i)poke(player_address[i],primary->data[i]);
        if(handoff) {
            push_camera(primary);
            /* F146 is the tail of the native RunFrame call. Its original RTS
             * now resumes the correct room loop, with the same caller stack. */
            CycModRegs incoming;cyc_mod_regs(&incoming);
            unsigned resume=ram()[SMB2_IsHorizontalLevel]?SMB2_HorizontalLevel_CheckScroll:SMB2_VerticalLevel_CheckScroll;
            poke(0x100|(uint8_t)(incoming.s+1),resume-1);
            poke(0x100|(uint8_t)(incoming.s+2),(resume-1)>>8);
        }
        /* The original P1 scroll scheduler needs its hardware projection.
         * Feeding it the independent view's centered coordinates stops scroll
         * detection and makes an ordinary fall look like a bottomless pit. */
        int cx=ram()[SMB2_ScreenBoundaryLeftHi]*256+ram()[SMB2_ScreenBoundaryLeftLo];
        int cy=ram()[SMB2_ScreenYHi]*256+ram()[SMB2_ScreenYLo];
        int sy=actor_y(primary)-cy;
        poke(SMB2_PlayerScreenX,actor_x(primary)-cx);poke(SMB2_PlayerScreenYHi,sy>>8);poke(SMB2_PlayerScreenYLo,sy);
    }
    /* Sample final body positions, including native ducking art while held. */
    CycModRegs regs;cyc_mod_regs(&regs);
    if(cyc_mod_isolate_begin()) {
        for(unsigned p=0;p<world.count;++p) {
            Actor *a=&world.actor[p];if(a->fallen)continue;
            push(a);
            if(a->held_by){poke(SMB2_PlayerDucking,1);poke(SMB2_PlayerAnimationFrame,4);}
            graphics(a,&regs);
        }
        cyc_mod_isolate_end();
    }
    ++world.steps;
    return replaced?1:0; /* Exactly one world pass for each occupied room. */
}

void smb2_coop_play_init(bool active) {
    enabled=active; memset(&world,0,sizeof world);world.version=WORLD_VERSION;
    char offline_view[8]="shared";
    nes_mod_option_value("super-mario-bros-2.coop","coop","offline-view",offline_view,sizeof offline_view);
    split_offline=view_argument>=0?view_argument!=0:!strcmp(offline_view,"split");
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
    smb2_coop_audio_init(assets);
    memset(object_operand,0,sizeof object_operand);
    for(unsigned i=0;i<sizeof smb2_object_operands/sizeof smb2_object_operands[0];++i)
        object_operand[smb2_object_operands[i].offset]=smb2_object_operands[i].field;
    cyc_mod_set_ram_view(enabled?object_read:NULL,enabled?object_write:NULL);
    object_limits(false);
    rendered_frame=UINT64_MAX;
    nes_mod_set_function_hook_enabled(PREFIX "frame",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "area-reset",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "object",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "lose-life",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "controller",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "player-screen",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "subarea-enemies",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "player-damage",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "player-contacts",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "bounds",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "destroy",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "campaign-input",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "campaign-driver",enabled);
    nes_mod_set_function_hook_enabled(PREFIX "campaign-exit-page",enabled);
    const char *physics[]={"physics-x","physics-y","physics-x-copy","physics-y-copy"};
    for(unsigned i=0;i<4;++i) {char id[100];snprintf(id,sizeof id,PREFIX "%s",physics[i]);nes_mod_set_function_hook_enabled(id,enabled);}
}
bool smb2_coop_play_active(void) {return enabled;}
void smb2_coop_play_prepare_stage(void) {
    if(!world.progressing)return;
    world.finisher=0; /* P1 resumes input; keep the native card until gameplay. */
    character_stats(world.actor[0].data[P_CurrentCharacter]);
    poke(SMB2_Player1JoypadHeld,nes_input_seat(1));poke(SMB2_Player1JoypadPress,0);
}
void smb2_coop_play_frame_end(void) {
    if(!enabled || !world.started || world.progressing || !ram()[SMB2_AreaInitialized])return;
    unsigned i=world.actor[0].room;
    Room *r=&world.room[i];
    if(r->level!=ram()[SMB2_CurrentLevel] || r->area!=ram()[SMB2_CurrentLevelArea] ||
       r->subarea!=ram()[SMB2_InSubspaceOrJar])return;
    capture(r);
    if(!object_context.active)pull(&world.actor[0]);
    rendered_frame=UINT64_MAX;
}
void smb2_coop_play_audio_frame(void) {
    Smb2CoopAudioRoom rooms[4];unsigned count=0;
    if(enabled&&world.started&&!world.progressing&&!world.team_retry&&
       ram()[SMB2_AreaInitialized]&&(ram()[SMB2_StackArea]&0x80)) {
        unsigned indices[4];
        if(shared_camera()) {
            /* A doorway can move the entrant before the camera leaves. Keep
             * the visible room's voice until the shared view moves with them. */
            indices[count++]=shared_room();
        } else {
            unsigned mask=(1u<<world.count)-1u;
#ifdef NESRECOMP_NET
            if(nes_netplay_active()&&!nes_netplay_is_spectator())mask=nes_netplay_local_seat_mask();
#endif
            for(unsigned seat=0;seat<world.count;++seat)if(mask&(1u<<seat)) {
                unsigned index=world.actor[seat].room;
                unsigned existing=0;
                while(existing<count&&indices[existing]!=index)++existing;
                if(existing==count)indices[count++]=index;
            }
        }
        static const uint8_t music[]={1,4,8,0x40,0x20};
        for(unsigned i=0;i<count;++i) {
            unsigned index=indices[i];const Room *r=&world.room[index];
            unsigned cue=r->ram[SMB2_CompareMusicIndex];
            rooms[i].key=(uint16_t)((r->level<<8)|index);
            rooms[i].music=r->subarea==2?0x20:r->subarea==1?4:music[cue<5?cue:0];
            memcpy(rooms[i].queue,r->sound,6);
        }
    }
    smb2_coop_audio_frame(rooms,count);
    /* Consumption is identical on every peer, regardless of which rooms it
     * presents or hears. Audio driver/APU state lives only in MOUT. */
    for(unsigned r=0;r<world.rooms;r++)memset(world.room[r].sound,0,6);
}

static uint8_t chr(const Room *r, unsigned address, unsigned player_bank) {
    unsigned bank,offset;
    if(address<0x1000) {bank=address<0x400?player_bank:r->ram[SMB2_SpriteCHR1+(address>>10)];offset=address&0x3ff;}
    else {bank=r->ram[address<0x1800?SMB2_BackgroundCHR1:SMB2_BackgroundCHR2];offset=address&0x7ff;}
    unsigned index=0x20000+bank*1024+offset;
    return index<sizeof assets?assets[index]:0;
}
static unsigned character_bank(const Actor *actor) {
    return prg(SMB2_CHRBank_CharacterSize_BANK,SMB2_CHRBank_CharacterSize+
        2*actor->data[P_CurrentCharacter]+actor->data[P_PlayerCurrentSize]);
}
static unsigned sprite_row(unsigned pattern,unsigned attr,int row) {
    int y=(attr&0x80)?15-row:row;
    return (pattern&1)*0x1000+(pattern&254)*16+(y/8)*16+(y&7);
}
static bool body_bounds(const Room *room,const Actor *actor,int *top,int *bottom) {
    unsigned bank=character_bank(actor);
    *top=INT16_MAX;*bottom=INT16_MIN;
    /* RenderPlayer writes the four 8x16 body tiles at OAM $20-$2f. Its eye
     * overlay uses FindSpriteSlot and can occupy the early slots. */
    for(unsigned offset=0x20;offset<0x30;offset+=4) {
        const uint8_t *sprite=actor->oam+offset;
        if(sprite[0]>=0xef)continue;
        for(int row=0;row<16;++row) {
            unsigned address=sprite_row(sprite[1],sprite[2],row);
            if(!(chr(room,address,bank)|chr(room,address+8,bank)))continue;
            int y=actor->camera_y+sprite[0]+1+row;
            if(y<*top)*top=y;
            if(y>*bottom)*bottom=y;
        }
    }
    return *top<=*bottom;
}
static int carry_art_offset(const Room *room,const Actor *actor,unsigned depth) {
    if(!actor->held_by||depth>=world.count)return 0;
    const Actor *carrier=&world.actor[actor->held_by-1];
    unsigned slot=carrier->data[P_ObjectBeingCarriedIndex];
    if(carrier->room!=actor->room||slot>=OBJECTS||room_object(room,O_ObjectBeingCarriedTimer,slot)>1)return 0;
    int top,bottom,carrier_top,carrier_bottom;
    if(!body_bounds(room,actor,&top,&bottom))return 0;
    if(!body_bounds(room,carrier,&carrier_top,&carrier_bottom))
        carrier_top=actor_y(carrier)+((carrier->data[P_PlayerDucking]||carrier->data[P_PlayerCurrentSize])?16:0);
    /* The native carry slot positions an enemy sprite. Align the actual feet
     * of the replacement ducking player with the visible carrier's head. */
    return clamp(carrier_top-bottom-1,-16,16)+carry_art_offset(room,carrier,depth+1);
}
static void tile(const Room *r, const Actor *a, int width, int x, int y, unsigned pattern, unsigned attr,
                 bool behind, bool personal) {
    unsigned c=a->data[P_CurrentCharacter];
    unsigned charbank=character_bank(a);
    for(int row=0;row<16;++row)for(int col=0;col<8;++col) {
        int dx=x+col,dy=y+row;
        if(dx<0||dx>=width||dy<0||dy>=VIEW_HEIGHT)continue;
        int bit=(attr&0x40)?col:7-col;
        unsigned addr=sprite_row(pattern,attr,row);
        unsigned color=((chr(r,addr,charbank)>>bit)&1)|(((chr(r,addr+8,charbank)>>bit)&1)<<1);
        if(!color || (behind&&opaque[dy*width+dx]))continue;
        unsigned p=16+(attr&3)*4+color;
        unsigned value=personal && !(attr&3)?prg(SMB2_CharacterPalette_BANK,SMB2_CharacterPalette+4*c+color):r->palette[p];
        view[dy*width+dx]=cyc_render_color_value((uint8_t)value);
    }
}
static void render_view(unsigned index,int left,int top,int width,unsigned hud_mask,unsigned art_seat) {
    const Room *r=&world.room[index];
    for(int y=0;y<VIEW_HEIGHT;++y)for(int x=0;x<width;++x) {
        int wx=left+x,wy=top+y;
        int page=r->ram[SMB2_IsHorizontalLevel]?wx/256:wy/240;
        int mx=r->ram[SMB2_IsHorizontalLevel]?(wx&255)/16:wx/16;
        int my=r->ram[SMB2_IsHorizontalLevel]?wy/16:(wy%240)/16;
        unsigned color=0,group=0;
        if(!(wx>=0&&wy>=0&&page>=0&&mx<16&&my<15&&
             ((r->subarea&&page==10)||(!r->subarea&&page<=r->ram[SMB2_CurrentLevelPages]&&page<10)))) {
            /* Outside the room: never show the void past the stage's edges. */
            view[y*width+x]=0xff000000u;opaque[y*width+x]=0;continue;
        }
        {
            unsigned meta=r->subarea?r->ram[SMB2_SubAreaTileLayout+my*16+mx]:r->work[page*240+my*16+mx];group=meta>>6;
            unsigned ptr=prg(SMB2_TileQuadPointersLo_BANK,SMB2_TileQuadPointersLo+group)|
                         (prg(SMB2_TileQuadPointersHi_BANK,SMB2_TileQuadPointersHi+group)<<8);
            unsigned t=prg(7,ptr+(uint8_t)(meta*4)+((wy&8)?2:0)+((wx&8)?1:0));
            unsigned off=0x1000+t*16+(wy&7),bit=7-(wx&7);
            color=((chr(r,off,r->ram[SMB2_SpriteCHR1])>>bit)&1)|(((chr(r,off+8,r->ram[SMB2_SpriteCHR1])>>bit)&1)<<1);
        }
        view[y*width+x]=cyc_render_color_value(r->palette[color?group*4+color:0]);
        opaque[y*width+x]=(uint8_t)(color!=0);
    }
    for(int slot=OBJECTS-1;slot>=0;--slot)for(int i=(int)r->object[slot].count-1;i>=0;--i) {
        const Sprite *s=&r->object[slot].sprite[i];
        tile(r,&world.actor[art_seat],width,s->x-left,s->y-top,s->tile,s->attr,(s->attr&0x20)!=0,false);
    }
    for(unsigned p=0;p<world.count;++p) {
        const Actor *v=&world.actor[p];if(v->room!=index||v->fallen)continue;
        int carry_offset=carry_art_offset(r,v,0);
        for(int i=63;i>=0;--i) {
            const uint8_t *o=v->oam+4*i;if(o[0]>=0xef)continue;
            tile(r,v,width,v->camera_x+o[3]-left,v->camera_y+o[0]+1-top+carry_offset,o[1],o[2],(o[2]&0x20)!=0,true);
        }
    }
    int hud_x=16;
    for(unsigned p=0;p<world.count;++p)if(hud_mask&(1u<<p)) {
        const Actor *actor=&world.actor[p];
        unsigned health=alive(actor)?actor->data[P_PlayerHealth]:0;
        unsigned offset=health?((health&0xf0)>>2)+4:0;
        for(unsigned h=0;h<(unsigned)actor->data[P_PlayerMaxHealth]+2;++h)
            tile(r,actor,width,hud_x,49+(int)h*16,prg(SMB2_HealthBarTiles_BANK,SMB2_HealthBarTiles+offset+h),1,false,false);
        hud_x+=16;
    }
}
typedef struct {
    unsigned mask,count,seats[4],targets[4],room;
    int width,height,left,top;
    bool shared;
} CoopView;
static bool view_plan(CoopView *plan) {
    if(!enabled||!world.started||world.progressing||!ram()[SMB2_AreaInitialized]||!(ram()[SMB2_StackArea]&0x80))return false;
    plan->mask=(1u<<world.count)-1u;
    plan->count=0;
    plan->shared=shared_camera();
#ifdef NESRECOMP_NET
    if(nes_netplay_active()&&!nes_netplay_is_spectator())plan->mask=nes_netplay_local_seat_mask();
#endif
    unsigned survivor=first_living();
    for(unsigned seat=0;seat<world.count;++seat)if(plan->mask&(1u<<seat)) {
        unsigned view_index=plan->count++;
        plan->seats[view_index]=seat;
        plan->targets[view_index]=alive(&world.actor[seat])||survivor==world.count?seat:survivor;
    }
    if(!plan->count)return false;
    plan->width=plan->count==1?320:640;
    plan->height=plan->count>2?480:VIEW_HEIGHT;
    if(plan->shared) {
        plan->room=shared_room();
        plan->width=shared_width();plan->height=VIEW_HEIGHT;
        plan->left=shared_left(plan->room,plan->width);plan->top=0;
        const Room *room=&world.room[plan->room];
        if(!room->subarea&&!room->ram[SMB2_IsHorizontalLevel]) {
            int top=INT16_MAX,bottom=INT16_MIN;
            for(unsigned seat=0;seat<world.count;++seat) {
                const Actor *actor=&world.actor[seat];
                if(actor->room!=plan->room||!alive(actor))continue;
                int y=actor_y(actor);
                if(y<top)top=y;
                if(y+32>bottom)bottom=y+32;
            }
            if(top<=bottom) plan->top=clamp((top+bottom-VIEW_HEIGHT)/2,0,room->ram[SMB2_CurrentLevelPages]*VIEW_HEIGHT);
        }
    }
    return true;
}
const uint32_t *smb2_coop_play_present(int *width,int *height) {
    CoopView plan;
    if(!view_plan(&plan))return NULL;
    int w=plan.width,h=plan.height;
    if(rendered_frame!=cyc_ring_frame||rendered_views!=plan.mask||rendered_width!=w||rendered_shared!=plan.shared) {
        if(plan.shared) {
            unsigned seat=room_owner(plan.room);
            render_view(plan.room,plan.left,plan.top,w,plan.mask,seat<world.count?seat:0);
        }
        else {
            for(int i=0;i<w*h;++i)composite[i]=0xff000000;
            Smb2CoopRect rect[4];smb2_coop_layout(plan.count,w,h,rect);
            for(unsigned p=0;p<plan.count;++p) {
                unsigned target=plan.targets[p];
                const Actor *actor=&world.actor[target];
                render_view(actor->room,actor->camera_x,actor->camera_y,INDEPENDENT_WIDTH,1u<<target,target);
                for(int y=0;y<rect[p].height;++y)for(int x=0;x<rect[p].width;++x)
                    composite[(rect[p].y+y)*w+rect[p].x+x]=view[(y*VIEW_HEIGHT/rect[p].height)*INDEPENDENT_WIDTH+x*INDEPENDENT_WIDTH/rect[p].width];
            }
        }
        rendered_frame=cyc_ring_frame;rendered_views=plan.mask;
        rendered_width=w;rendered_shared=plan.shared;
    }
    *width=w;*height=h;return plan.shared?view:composite;
}
void smb2_coop_play_view_debug(int id) {
    CoopView plan;
    if(!view_plan(&plan)){cyc_tcp_ok(id,"\"ready\":false");return;}
    char fields[1024];
    size_t used=(size_t)snprintf(fields,sizeof fields,"\"ready\":true,\"shared\":%s,\"width\":%d,\"height\":%d,\"follow_ticks\":%u,\"follow_seat\":%u,\"views\":[",
        plan.shared?"true":"false",plan.width,plan.height,world.follow_ticks,world.follow_seat);
    for(unsigned p=0;p<(plan.shared?1:plan.count);++p) {
        unsigned seat=plan.targets[p];const Actor *target=&world.actor[seat];
        used+=(size_t)snprintf(fields+used,sizeof fields-used,"%s{\"seat\":%u,\"target\":%u,\"room\":%u,\"x\":%d,\"y\":%d}",p?",":"",
            plan.shared?0:plan.seats[p]+1,plan.shared?0:seat+1,plan.shared?plan.room:target->room,
            plan.shared?plan.left:target->camera_x,plan.shared?plan.top:target->camera_y);
    }
    snprintf(fields+used,sizeof fields-used,"]");cyc_tcp_ok(id,fields);
}
void smb2_coop_play_debug(int id) {
    bool ready=world.started&&!world.progressing&&!world.team_retry&&ram()[SMB2_AreaInitialized]&&(ram()[SMB2_StackArea]&0x80);
    char fields[4096];size_t n=(size_t)snprintf(fields,sizeof fields,"\"started\":%s,\"ready\":%s,\"rooms\":%u,\"steps\":%u,\"failures\":%u,\"progressing\":%s,\"finisher\":%u,\"lives\":%u,\"continues\":%u,\"coins\":%u,\"key_used\":%u,\"actors\":[",
        world.started?"true":"false",ready?"true":"false",world.rooms,world.steps,world.failures,world.progressing?"true":"false",world.finisher+1,
        ready?world.lives:ram()[SMB2_ExtraLives],ready?world.continues:ram()[SMB2_Continues],ready?world.coins:ram()[SMB2_SlotMachineCoins],world.key_used);
    for(unsigned p=0;p<world.count;++p) {
        const Actor *a=&world.actor[p];
        const Room *r=&world.room[a->room];
        n+=(size_t)snprintf(fields+n,sizeof fields-n,"%s{\"seat\":%u,\"character\":%u,\"room\":%u,\"level\":%u,\"area\":%u,\"subarea\":%u,\"return_room\":%u,\"x\":%d,\"y\":%d,\"state\":%u,\"health\":%u,\"max_health\":%u,\"buttons\":%u,\"lock\":%u,\"collision\":%u,\"transition\":%u,\"page\":%u,\"holding\":%u,\"carried\":%u,\"rocket\":%u,\"quicksand\":%u,\"sand_origin\":%u,\"door_timer\":%u,\"subspace_timer\":%u,\"transferring\":%s,\"fallen\":%s}",p?",":"",p+1,a->data[P_CurrentCharacter],a->room,r->level,r->area,r->subarea,a->return_room,actor_x(a),actor_y(a),a->data[P_PlayerState],a->data[P_PlayerHealth],a->data[P_PlayerMaxHealth],a->previous,a->data[P_PlayerLock],a->data[P_PlayerCollision],a->data[P_TransitionType],a->data[P_CurrentLevelPage],a->data[P_HoldingItem],a->data[P_ObjectBeingCarriedIndex],a->data[P_PlayerInRocket],a->data[P_QuicksandDepth],a->data[P_byte_RAM_4EB],a->data[P_DoorAnimationTimer],a->data[P_SubspaceTimer],a->transferring?"true":"false",a->fallen?"true":"false");
    }
    n+=(size_t)snprintf(fields+n,sizeof fields-n,"],\"links\":[");
    for(unsigned p=0;p<world.count;++p) {
        const Actor *a=&world.actor[p];
        n+=(size_t)snprintf(fields+n,sizeof fields-n,"%s{\"seat\":%u,\"standing_on\":%u,\"held_by\":%u,\"carrying\":%u,\"vx\":%d,\"vy\":%d,\"size\":%u,\"state_timer\":%u,\"exit_page_pending\":%u,\"exit_page\":%u,\"star\":%u}",
            p?",":"",p+1,a->standing_on,a->held_by,a->carrying,(int8_t)a->data[P_PlayerXVelocity],(int8_t)a->data[P_PlayerYVelocity],a->data[P_PlayerCurrentSize],a->data[P_PlayerStateTimer],a->exit_page_valid,a->exit_page,a->data[P_StarInvincibilityTimer]);
    }
    snprintf(fields+n,sizeof fields-n,"]");cyc_tcp_ok(id,fields);
}
void smb2_coop_play_cheat(int id,const char *line) {
#ifdef NESRECOMP_NET
    if(nes_netplay_active()) {cyc_tcp_err(id,"QA actor changes are unavailable during online play");return;}
#endif
    long seat=0,x=0,y=0,state=0,invulnerability=0,area=0,health=0;
    cyc_tcp_long(line,"player",&seat);
    bool has_x=cyc_tcp_long(line,"x",&x),has_y=cyc_tcp_long(line,"y",&y);
    bool has_state=cyc_tcp_long(line,"state",&state),has_invuln=cyc_tcp_long(line,"invulnerability",&invulnerability);
    bool has_area=cyc_tcp_long(line,"area",&area);
    bool has_health=cyc_tcp_long(line,"health",&health);
    if(!world.started||world.progressing||world.team_retry||!ram()[SMB2_AreaInitialized]||seat<1||seat>world.count||(has_x&&(x<0||x>2815))||
       (has_y&&(y< -256||y>2559))||(has_state&&(state<0||state>8))||
       (has_invuln&&(invulnerability<0||invulnerability>255))||
       (has_health&&(health<0||health>63))||
       (has_area&&(seat==1||area<0||area>=10||world.progressing))) {
        cyc_tcp_err(id,"invalid co-op actor or coordinates");return;
    }
    Actor *a=&world.actor[seat-1];
    /* These offline host adjustments are outside the game's input stream.
     * Carry the resulting complete world in the next diagnostic checkpoint. */
    if(has_x||has_y||has_state||has_invuln||has_area||has_health)
        cyc_replay_suspend("offline co-op actor adjustment");
    if(has_area) {
        unsigned level=world.room[a->room].level;
        unsigned index=prg(SMB2_LevelAreaStartIndexes_BANK,SMB2_LevelAreaStartIndexes+level)+(unsigned)area;
        unsigned ptr=prg(SMB2_LevelDataPointersLo_BANK,SMB2_LevelDataPointersLo+index)|
                    prg(SMB2_LevelDataPointersHi_BANK,SMB2_LevelDataPointersHi+index)*256;
        if(ptr<0x8000||ptr>=0xc000||prg(4,ptr)==0xff) {cyc_tcp_err(id,"unused native area");return;}
        unsigned source=a->room;CycModRegs regs;cyc_mod_regs(&regs);
        if(!cyc_mod_isolate_begin()){cyc_tcp_err(id,"cannot prepare native room");return;}
        load_room(&world.room[source]);push(a);actor_scope=true;actor_owner=(unsigned)seat-1;
        object_limits(true);cyc_mod_allow_isolated_hooks(true);sync_team();
        area_reset(0);poke(SMB2_CurrentLevelArea,area);poke(SMB2_CurrentLevelEntryPage,0);
        poke(SMB2_TransitionType,1);poke(SMB2_DoAreaTransition,0);
        bool ok=enter_area(a,&regs);
        if(ok){pull(a);camera(a,&world.room[a->room]);graphics(a,&regs);capture(&world.room[a->room]);}
        cyc_mod_isolate_end();actor_scope=false;object_limits(world.primary_binding!=0);
        if(source==world.actor[0].room)commit_world(world.room[source].ram,world.room[source].work);
        if(!ok){cyc_tcp_err(id,"native room preparation failed");return;}
    }
    if(has_x) {a->data[P_PlayerXHi]=(uint8_t)(x>>8);a->data[P_PlayerXLo]=(uint8_t)x;a->data[P_PlayerXVelocity]=0;a->data[P_PlayerXAcceleration]=0;}
    if(has_y) {a->data[P_PlayerYHi]=(uint8_t)(y>>8);a->data[P_PlayerYLo]=(uint8_t)y;a->data[P_PlayerYVelocity]=0;a->data[P_PlayerYAcceleration]=0;}
    if(has_state) {a->data[P_PlayerState]=(uint8_t)state;a->data[P_PlayerStateTimer]=0;}
    if(has_invuln)a->data[P_DamageInvulnTime]=(uint8_t)invulnerability;
    if(has_health)a->data[P_PlayerHealth]=(uint8_t)health;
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
static uint8_t room_object(const Room *r,unsigned field,unsigned slot) {
    return slot<9?r->ram[object_address[field]+slot]:r->extra[slot-9][field];
}
static void room_object_set(unsigned index,unsigned field,unsigned slot,uint8_t value) {
    Room *r=&world.room[index];
    item_tags(r,slot,field,value);
    if(slot<9) {
        r->ram[object_address[field]+slot]=value;
        if(index==world.actor[0].room)poke(object_address[field]+slot,value);
    } else r->extra[slot-9][field]=value;
}
void smb2_coop_play_object_cheat(int id,const char *line) {
#ifdef NESRECOMP_NET
    if(nes_netplay_active()){cyc_tcp_err(id,"offline qualification only");return;}
#endif
    long room=-1,slot=-1,hp=0,state=0,carrier=0,stun=0,x=0,y=0;
    cyc_tcp_long(line,"room",&room);cyc_tcp_long(line,"slot",&slot);
    bool has_hp=cyc_tcp_long(line,"health",&hp),has_state=cyc_tcp_long(line,"state",&state);
    bool has_carrier=cyc_tcp_long(line,"carry_by",&carrier);
    bool has_stun=cyc_tcp_long(line,"stun",&stun);
    bool has_x=cyc_tcp_long(line,"x",&x),has_y=cyc_tcp_long(line,"y",&y);
    bool damage=false;cyc_tcp_bool(line,"damage",&damage);
    if(!world.started||world.progressing||world.team_retry||!ram()[SMB2_AreaInitialized]||room<0||room>=world.rooms||slot<0||slot>=OBJECTS||
       (has_hp&&(hp<0||hp>255))||(has_state&&(state<0||state>7))||
       (has_carrier&&(carrier<1||carrier>world.count))||(has_stun&&(stun<0||stun>255))||
       (has_x&&(x<0||x>2815))||(has_y&&(y< -256||y>2559))) {cyc_tcp_err(id,"invalid native object adjustment");return;}
    if(has_hp||has_state||has_carrier||has_stun||has_x||has_y||damage)
        cyc_replay_suspend("offline co-op object adjustment");
    if(has_carrier) {
        Actor *a=&world.actor[carrier-1];
        if(a->fallen||a->room!=room||a->data[P_HoldingItem]||!room_object(&world.room[room],O_EnemyState,(unsigned)slot)) {
            cyc_tcp_err(id,"collector must be alive in the room with empty hands");return;
        }
        for(unsigned p=0;p<world.count;++p)if(world.actor[p].room==room&&world.actor[p].data[P_HoldingItem]&&
            world.actor[p].data[P_ObjectBeingCarriedIndex]==slot){cyc_tcp_err(id,"object already carried");return;}
        a->data[P_HoldingItem]=1;a->data[P_ObjectBeingCarriedIndex]=(uint8_t)slot;
        room_object_set((unsigned)room,O_ObjectBeingCarriedTimer,(unsigned)slot,1);
        if(carrier==1) {poke(SMB2_HoldingItem,1);poke(SMB2_ObjectBeingCarriedIndex,slot);}
    }
    if(has_hp)room_object_set((unsigned)room,O_EnemyHP,(unsigned)slot,(uint8_t)hp);
    if(has_stun)room_object_set((unsigned)room,O_ObjectStunTimer,(unsigned)slot,(uint8_t)stun);
    if(has_x) {
        room_object_set((unsigned)room,O_ObjectXHi,(unsigned)slot,(uint8_t)(x>>8));
        room_object_set((unsigned)room,O_ObjectXLo,(unsigned)slot,(uint8_t)x);
    }
    if(has_y) {
        room_object_set((unsigned)room,O_ObjectYHi,(unsigned)slot,(uint8_t)(y>>8));
        room_object_set((unsigned)room,O_ObjectYLo,(unsigned)slot,(uint8_t)y);
    }
    /* Force the hit prerequisite while retaining the original enemy's own
     * damaged/death/phase handler. This offline QA action is not a hit test. */
    if(damage)room_object_set((unsigned)room,O_EnemyCollision,(unsigned)slot,
        (uint8_t)(room_object(&world.room[room],O_EnemyCollision,(unsigned)slot)|0x10));
    if(has_state) {
        room_object_set((unsigned)room,O_EnemyState,(unsigned)slot,(uint8_t)state);
        if(!state){world.room[room].object[slot].count=0;world.room[room].door_owner[slot]=0;world.room[room].exit_owner[slot]=0;}
    }
    rendered_frame=UINT64_MAX;cyc_tcp_ok(id,NULL);
}
void smb2_coop_play_objects_debug(int id,const char *line) {
    long index=-1;cyc_tcp_long(line,"room",&index);
    if(index<0||index>=world.rooms){cyc_tcp_err(id,"invalid co-op room");return;}
    enum {CAP=65536};
    const Room *r=&world.room[index];char *fields=malloc(CAP);if(!fields){cyc_tcp_err(id,"out of memory");return;}
    size_t n=(size_t)snprintf(fields,CAP,"\"room\":%ld,\"capacity\":%u,\"hawkmouth_cleared\":%u,\"objects\":[",index,OBJECTS,r->hawkmouth_cleared);
    unsigned count=0;
    for(unsigned s=0;s<OBJECTS;++s) {
        unsigned state=room_object(r,O_EnemyState,s);if(!state)continue;
        int x=room_object(r,O_ObjectXHi,s)*256+room_object(r,O_ObjectXLo,s);
        int y=(int16_t)(room_object(r,O_ObjectYHi,s)*256+room_object(r,O_ObjectYLo,s));
        n+=(size_t)snprintf(fields+n,CAP-n,"%s{\"slot\":%u,\"state\":%u,\"type\":%u,\"source\":%u,\"x\":%d,\"y\":%d,\"carried\":%u,\"health\":%u,\"door_owner\":%u,\"updates\":%u,\"sprites\":%u,\"friendly\":%u,\"projectile\":%u,\"timer\":%u,\"key\":%u,\"pursuing\":%u,\"target\":%u,\"activation\":%u,\"phase\":%u,\"phase_timer\":%u,\"phase_mode\":%u,\"exit_owner\":%u,\"collision\":%u,\"rider\":%u}",
            count++?",":"",s,state,room_object(r,O_ObjectType,s),room_object(r,O_EnemyRawDataOffset,s),x,y,
            room_object(r,O_ObjectBeingCarriedTimer,s),room_object(r,O_EnemyHP,s),r->door_owner[s],r->object_updates[s],r->object[s].count,
            r->friendly[s],room_object(r,O_ObjectProjectileTimer,s),room_object(r,O_ObjectTimer1,s),
            r->key_id[s],r->phanto_key[s],r->phanto_owner[s],r->phanto_timer[s],
            room_object(r,O_EnemyArray_480,s),room_object(r,O_ObjectTimer2,s),room_object(r,O_EnemyArray_B1,s),r->exit_owner[s],room_object(r,O_EnemyCollision,s),r->carpet_rider[s]);
        if(n>=CAP){free(fields);cyc_tcp_err(id,"object diagnostics exceed the buffer");return;}
    }
    snprintf(fields+n,CAP-n,"]");cyc_tcp_ok(id,fields);free(fields);
}
static int save(uint8_t *out,int cap) {
    size_t at=offsetof(World,room),prefix=offsetof(Room,object);
    if(cap<0||at>(size_t)cap)return -1;memcpy(out,&world,at);
    for(unsigned r=0;r<world.rooms;++r) {
        if(prefix>(size_t)cap-at)return -1;memcpy(out+at,&world.room[r],prefix);at+=prefix;
        for(unsigned s=0;s<OBJECTS;++s) {
            const Packet *p=&world.room[r].object[s];size_t bytes=p->count*sizeof(Sprite);
            if(p->count>64||at>=(size_t)cap||bytes>(size_t)cap-at-1)return -1;
            out[at++]=p->count;memcpy(out+at,p->sprite,bytes);at+=bytes;
        }
    }
    return (int)at;
}
static bool unpack(const uint8_t *in,int length,World *v) {
    size_t at=offsetof(World,room),prefix=offsetof(Room,object);
    if(!in||length<0||(size_t)length<at)return false;
    memset(v,0,sizeof *v);memcpy(v,in,at);
    if(v->rooms>MAX_ROOMS)return false;
    for(unsigned r=0;r<v->rooms;++r) {
        if(prefix>(size_t)length-at)return false;memcpy(&v->room[r],in+at,prefix);at+=prefix;
        for(unsigned s=0;s<OBJECTS;++s) {
            if(at>=(size_t)length)return false;
            Packet *p=&v->room[r].object[s];p->count=in[at++];size_t bytes=p->count*sizeof(Sprite);
            if(p->count>64||bytes>(size_t)length-at)return false;
            memcpy(p->sprite,in+at,bytes);at+=bytes;
        }
    }
    return at==(size_t)length;
}
void smb2_coop_play_physics_check(int id) {
#ifdef NESRECOMP_NET
    if(nes_netplay_active()){cyc_tcp_err(id,"offline qualification only");return;}
#endif
    if(!enabled||!world.started){cyc_tcp_err(id,"start co-op first");return;}
    int index=memory_room();
    Room *original=index>=0?malloc(sizeof *original):NULL;
    if(index>=0&&!original){cyc_tcp_err(id,"cannot preserve room for native comparison");return;}
    if(original)memcpy(original,&world.room[index],sizeof *original);
    const unsigned routine[]={SMB2_ApplyObjectPhysicsX,SMB2_ApplyObjectPhysicsY,
        SMB2_ApplyObjectPhysicsX_Bank1,SMB2_ApplyObjectPhysicsY_Bank1};
    const uint8_t velocities[]={0,1,15,16,127,128,240,255},acceleration[]={0,1,255,16,240},points[]={0,128,255};
    const uint8_t types[]={1,15,16,27};
    unsigned total=0,failures=0,first=0;
    cyc_mod_set_return_hook(NULL);cyc_mod_set_ram_view(NULL,NULL);
    for(unsigned f=0;f<4;++f)for(unsigned v=0;v<8;++v)for(unsigned a=0;a<5;++a)
    for(unsigned p=0;p<3;++p)for(unsigned s=0;s<3;++s) {
        uint8_t result[2][2048];CycModRegs returned[2];bool ok=true;
        unsigned slot=(total&1)?8:0;
        for(unsigned candidate=0;candidate<2;++candidate) {
            if(!cyc_mod_isolate_begin()){ok=false;break;}
            CycModRegs r={0x12,(uint8_t)slot,0x34,0xf0,0x65,0};
            ok=bank(f>=2?0:1,&r)&&ok;
            poke(0x12,slot);poke(SMB2_IsHorizontalLevel,(total>>1)&1);
            const unsigned fs[]={O_ObjectXVelocity,O_ObjectYVelocity,O_ObjectXAcceleration,O_ObjectYAcceleration,
                O_ObjectXLo,O_ObjectYLo,O_ObjectXSubpixel,O_ObjectYSubpixel};
            const uint8_t values[]={velocities[v],velocities[v],acceleration[a],acceleration[a],points[p],points[p],points[s],points[s]};
            for(unsigned i=0;i<8;++i)object_store(fs[i],slot,values[i]);
            SET_OBJ(ObjectXHi,slot,0x7f);SET_OBJ(ObjectYHi,slot,0x80);
            SET_OBJ(ObjectNonSticky,slot,0xff);SET_OBJ(ObjectType,slot,types[total&3]);
            r.a=0x12;r.x=(uint8_t)slot;r.y=0x34;r.p=0x65;
            cyc_mod_allow_isolated_hooks(candidate!=0);
            ok=call(routine[f],&r)&&ok;returned[candidate]=r;
            memcpy(result[candidate],ram(),2048);cyc_mod_isolate_end();
        }
        if(ok) {
            ok=!memcmp(returned,returned+1,sizeof returned[0]);
            for(unsigned i=0;ok&&i<2048;++i)if((i<0x100||i>=0x200)&&result[0][i]!=result[1][i])ok=false;
        }
        if(!ok){if(!failures)first=total;++failures;}
        ++total;
    }
    if(original){memcpy(&world.room[index],original,sizeof *original);free(original);}
    cyc_mod_set_ram_view(object_read,object_write);cyc_mod_set_return_hook(object_return);
    char fields[120];snprintf(fields,sizeof fields,"\"cases\":%u,\"failures\":%u,\"first_failure\":%u",total,failures,first);cyc_tcp_ok(id,fields);
}
static int validate(const uint8_t *in,int length) {
    if(!in||length<(int)offsetof(World,room))return 0;
    World *v=malloc(sizeof *v);if(!v)return 0;
    bool ok=unpack(in,length,v)&&v->version==WORLD_VERSION&&v->started<=1&&v->count<=4&&v->rooms<=MAX_ROOMS&&v->team_retry<=1&&
        v->progressing<=1&&(!v->progressing||(v->started&&v->finisher<v->count))&&
        (!v->pending_mode||((v->pending_mode==3||v->pending_mode==4)&&v->pending_seat<v->count))&&
        v->primary_binding<=1&&(!v->primary_binding||v->started)&&v->primary_ran<=1&&
        v->follow_ticks<=FOLLOW_DELAY&&((!v->follow_seat&&!v->follow_ticks)||
            (v->follow_ticks&&v->follow_seat<=v->count&&v->follow_seat&&v->follow_source<v->rooms))&&
        (v->started?(v->count>=2&&v->count==smb2_coop_configured_players()&&v->rooms>0&&v->next_key):
                    (!v->count&&!v->rooms&&!v->team_retry));
    unsigned characters=0;
    for(unsigned p=0;ok&&p<v->count;++p) {
        const Actor *a=&v->actor[p];unsigned c=a->data[P_CurrentCharacter];
        ok=a->room<v->rooms&&a->fallen<=1&&a->transferring<=1&&a->exit_page_valid<=1&&
           a->exit_page<10&&
           (!a->transferring||(a->transfer[O_EnemyState]>=1&&a->transfer[O_EnemyState]<=7&&
                               a->transfer[O_ObjectType]<=0x4a))&&c<4&&!(characters&(1u<<c))&&
           a->data[P_PlayerCurrentSize]<=1&&a->data[P_PlayerMaxHealth]<=2&&
           !(a->data[P_byte_RAM_4EB]&~0x10)&&
           a->return_room<=v->rooms&&(!a->return_room||!v->room[a->return_room-1].subarea)&&
           (!v->room[a->room].subarea||a->return_room==v->room[a->room].parent)&&
           a->camera_x>=0&&a->camera_x<=2560&&a->camera_y>=0&&a->camera_y<=2559;
        if(ok)ok=a->standing_on<=v->count&&a->held_by<=v->count&&a->carrying<=v->count&&a->transfer_owner<=v->count&&
            a->standing_on!=p+1&&a->held_by!=p+1&&a->carrying!=p+1&&
            (!a->held_by||v->actor[a->held_by-1].carrying==p+1)&&
            (!a->carrying||v->actor[a->carrying-1].held_by==p+1);
        if(ok)ok=(!a->transfer_key||(a->transferring&&a->transfer[O_ObjectType]==0x3d&&a->transfer_key<v->next_key));
        if(ok)characters|=1u<<c;
        unsigned chain=p;
        for(unsigned depth=0;ok&&depth<v->count&&v->actor[chain].held_by;++depth) {
            chain=v->actor[chain].held_by-1;if(chain>=v->count||chain==p)ok=false;
        }
    }
    const ObjectContext *ctx=&v->object_binding;
    if(ok)ok=ctx->active<=1&&(!ctx->active||(ctx->room<v->rooms&&ctx->slot<OBJECTS&&
        ctx->seat<v->count&&ctx->anchor<v->count&&ctx->previous.data[P_CurrentCharacter]<4&&
        ctx->previous.data[P_PlayerCurrentSize]<=1&&ctx->previous.data[P_PlayerMaxHealth]<=2));
    uint8_t keys[8192]={0};
    if(ok) {
        for(unsigned r=0;ok&&r<v->rooms;++r) {
            if(v->room[r].ram[SMB2_CurrentLevelPages]>=10||v->room[r].ram[SMB2_IsHorizontalLevel]>1||
               v->room[r].subarea>2||v->room[r].parent>v->rooms||v->room[r].hawkmouth_cleared>1||
               (v->room[r].subarea&&(!v->room[r].parent||v->room[v->room[r].parent-1].subarea||
                 v->room[v->room[r].parent-1].level!=v->room[r].level||v->room[r].origin_x<0||v->room[r].origin_x>2559||
                 v->room[r].origin_y<0||v->room[r].origin_y>2559)))ok=false;
            for(unsigned i=0;ok&&i<OBJECTS;++i) {
                if(v->room[r].object[i].count>64||v->room[r].door_owner[i]>v->count||v->room[r].exit_owner[i]>v->count||
                   v->room[r].passenger[i]>v->count||v->room[r].friendly[i]>v->count||v->room[r].carpet_rider[i]>v->count)ok=false;
                uint16_t key=v->room[r].key_id[i],pursuing=v->room[r].phanto_key[i];
                if(key) {
                    if(key>=v->next_key||(keys[key>>3]&(1u<<(key&7)))||
                       room_object(&v->room[r],O_ObjectType,i)!=0x3d||!room_object(&v->room[r],O_EnemyState,i))ok=false;
                    else keys[key>>3]|=(uint8_t)(1u<<(key&7));
                }
                if(pursuing&&(pursuing>=v->next_key||room_object(&v->room[r],O_ObjectType,i)!=0x17||
                    !room_object(&v->room[r],O_EnemyState,i)))ok=false;
                if(v->room[r].phanto_owner[i]>v->count)ok=false;
            }
        }
    }
    free(v);return ok;
}
static int load(const uint8_t *in,int length) {
    if(!validate(in,length))return 0;
    World *v=malloc(sizeof *v);if(!v)return 0;
    if(!unpack(in,length,v)){free(v);return 0;}memcpy(&world,v,sizeof world);free(v);
    object_limits(world.primary_binding!=0);
    rendered_frame=UINT64_MAX;return 1;
}
NES_MOD_CONSTRUCTOR(register_coop_play) {
    nes_mod_register_function_entry_plugin(PREFIX "frame",SMB2_RunFrame_Common,frame);
    nes_mod_register_function_entry_plugin(PREFIX "area-reset",SMB2_DoAreaReset,area_reset);
    nes_mod_register_function_entry_plugin(PREFIX "object",SMB2_HandleEnemyState,object_entry);
    nes_mod_register_function_entry_plugin(PREFIX "lose-life",SMB2_LoseALife,lose_life);
    nes_mod_register_function_entry_plugin(PREFIX "controller",SMB2_HandlePlayerState,controller_entry);
    nes_mod_register_function_entry_plugin(PREFIX "player-screen",SMB2_SetPlayerScreenPosition,player_screen);
    nes_mod_register_function_entry_plugin(PREFIX "subarea-enemies",SMB2_CopyEnemyDataToMemory,subarea_enemies);
    nes_mod_register_function_entry_plugin(PREFIX "player-damage",SMB2_DamagePlayer,player_damage);
    nes_mod_register_function_entry_plugin(PREFIX "player-contacts",SMB2_CheckObjectCollision_Loop,player_contacts);
    nes_mod_register_function_entry_plugin(PREFIX "campaign-input",SMB2_UpdateJoypads_Loop,campaign_input);
    nes_mod_register_function_entry_plugin(PREFIX "campaign-driver",SMB2_ResetAreaAndProcessGameMode,campaign_driver);
    nes_mod_register_function_entry_plugin(PREFIX "campaign-exit-page",SMB2_FollowCurrentAreaPointer,campaign_exit_page);
    nes_mod_register_function_entry_plugin(PREFIX "bounds",SMB2_HandleEnemyScreenBounds,object_bounds);
    nes_mod_register_function_entry_plugin(PREFIX "destroy",SMB2_EnemyDestroy,object_destroy);
    nes_mod_register_function_entry_plugin(PREFIX "physics-x",SMB2_ApplyObjectPhysicsX,object_physics);
    nes_mod_register_function_entry_plugin(PREFIX "physics-y",SMB2_ApplyObjectPhysicsY,object_physics);
    nes_mod_register_function_entry_plugin(PREFIX "physics-x-copy",SMB2_ApplyObjectPhysicsX_Bank1,object_physics);
    nes_mod_register_function_entry_plugin(PREFIX "physics-y-copy",SMB2_ApplyObjectPhysicsY_Bank1,object_physics);
    nes_mod_register_savestate_hook(PREFIX "world",save,load);
    nes_mod_register_savestate_validator(PREFIX "world",validate);
}
