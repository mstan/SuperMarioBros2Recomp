/* Hooks are verified against USA PRG0 in game-cycle.toml. The ROM continues
 * to own the selection screen, animation, music and the final confirmation. */
#include "smb2_coop.h"
#include "smb2_coop_play.h"
#include "smb2_symbols.h"
#include "cyc_mod.h"
#include "cyc_tcp.h"
#include "logical_input.h"
#include "mod_runtime.h"
#include "mod_function_hooks.h"
#include "mod_savestate.h"
#ifdef NESRECOMP_NET
#include "nes_netplay.h"
#endif
#include <stdio.h>
#include <string.h>

#define PREFIX "super-mario-bros-2.coop."
static unsigned configured = 1;
static unsigned command_line_players;
static bool configure(unsigned count);
static void activate(void);
#ifdef NESRECOMP_NET
static unsigned offline_configured;
static int session_get(char *out,int cap) {return snprintf(out,(size_t)cap,"%u",configured);}
static int session_offer(char *out,int cap) {
    unsigned count=command_line_players;
    if(!count)count=nes_mod_feature_selected("super-mario-bros-2.coop","coop")?
        (unsigned)nes_mod_get_option_int("super-mario-bros-2.coop","coop","players",4):1;
    configure(count);return session_get(out,cap);
}
static int session_apply(const char *value) {
    if(!value||value[0]<'1'||value[0]>'4'||value[1])return 0;
    if(!offline_configured)offline_configured=configured;
    configure((unsigned)(value[0]-'0'));smb2_coop_init();return 1;
}
static void session_restore(void) {
    if(offline_configured){configure(offline_configured);offline_configured=0;smb2_coop_init();}
}
#endif
static struct {
    uint8_t version, enabled, in_select;
    Smb2CoopRoster roster;
} state;
_Static_assert(sizeof state == 3 + sizeof(Smb2CoopRoster), "Snapshot must have no padding");

static uint8_t read_ram(unsigned a) { return cyc_mod_peek((uint16_t)a); }
static void write_ram(unsigned a, unsigned v) { cyc_mod_poke((uint16_t)a, (uint8_t)v); }

const Smb2CoopRoster *smb2_coop_current_roster(void) {
    return state.enabled && state.roster.complete ? &state.roster : NULL;
}
unsigned smb2_coop_configured_players(void) {return configured;}

static bool configure(unsigned count) {
    if (count < 1 || count > 4) return false;
    configured = count;
#ifdef NESRECOMP_NET
    nes_netplay_enable_local_seats(count>1);
#endif
    return true;
}
bool smb2_coop_configure(unsigned count) {
    if(!configure(count))return false;
    command_line_players=count;return true;
}

void smb2_coop_init(void) {
    memset(&state, 0, sizeof state);
    state.version = 1;
    state.enabled = configured > 1;
    smb2_coop_roster_init(&state.roster, configured);
    smb2_coop_play_init(state.enabled);
#ifdef NESRECOMP_NET
    nes_netplay_require_player_count(state.enabled?(int)configured:0);
    nes_netplay_require_capabilities(state.enabled);
#endif
    nes_mod_lock_feature("super-mario-bros-2.coop", "coop");
    const char *hooks[] = {PREFIX "selection", PREFIX "selection-draw", PREFIX "selection-input", PREFIX "selection-end", PREFIX "new-campaign"};
    for (unsigned i = 0; i < sizeof hooks / sizeof hooks[0]; ++i)
        nes_mod_set_function_hook_enabled(hooks[i], state.enabled);
}
static int new_campaign(uint16_t address) {
    (void)address;
    if(state.enabled)smb2_coop_init();
    return 0; /* Native start/retry begins a genuinely new roster. */
}

static int selection(uint16_t address) {
    (void)address;
    if (!state.enabled) return 0;
    if (state.roster.complete) {
        smb2_coop_play_prepare_stage();
        write_ram(SMB2_CurrentCharacter, state.roster.character[0]);
        return 1;
    }
    state.in_select = 1;
    write_ram(SMB2_CurrentCharacter, state.roster.cursor);
    return 0;
}

static int selection_end(uint16_t address) {
    (void)address;
    if (state.enabled && state.roster.complete)
        write_ram(SMB2_CurrentCharacter, state.roster.character[0]);
    return 0;
}

static int selection_input(uint16_t address) {
    (void)address;
    if (!state.enabled || !state.in_select) return 0;
    uint8_t buttons[4];
    for (unsigned p = 0; p < 4; ++p) buttons[p] = nes_input_seat((int)p + 1);
    unsigned old_cursor = state.roster.cursor, old_seat = state.roster.selecting;
    bool done = smb2_coop_roster_input(&state.roster, buttons);
    if (done) {
        /* The last confirmation runs the original sound and blink sequence. */
        write_ram(SMB2_CurrentCharacter, state.roster.character[state.roster.count - 1]);
        write_ram(SMB2_Player1JoypadPress, 0x80);
        state.in_select = 0;
    } else if (old_cursor != state.roster.cursor || old_seat != state.roster.selecting) {
        /* Let the native right-arrow handler redraw the new legal cursor. */
        write_ram(SMB2_CurrentCharacter, (state.roster.cursor + 1) & 3);
        write_ram(SMB2_Player1JoypadPress, 1);
        if (old_seat != state.roster.selecting) write_ram(SMB2_SoundEffectQueue1, 4);
    } else write_ram(SMB2_Player1JoypadPress, 0);
    return 0;
}

static bool append(unsigned *offset, const uint8_t *bytes, unsigned length) {
    if (*offset + length >= 0xff) return false;
    for (unsigned i = 0; i < length; ++i) write_ram(0x301 + (*offset)++, bytes[i]);
    write_ram(0x301 + *offset, 0);
    return true;
}

static int selection_draw(uint16_t address) {
    (void)address;
    if (!state.enabled || !state.in_select) return 0;
    /* Append to the native PPU command buffer, keeping its palette updates. */
    unsigned off = 0;
    while (off < 0xff && read_ram(0x301 + off)) {
        if (off + 3 >= 0xff) return 0;
        unsigned count = read_ram(0x303 + off);
        off += 3 + ((count & 0x40) ? 1 : (count & 0x3f));
    }
    if (off >= 0xff) return 0;
    for (unsigned p = 0; p < state.roster.selecting; ++p) {
        unsigned c = state.roster.character[p];
        uint8_t arrow[] = {0x21, read_ram(0xe220 + c), 2, 0xbe, 0xc0,
                           0x21, read_ram(0xe224 + c), 2, 0xbf, 0xc1};
        if (!append(&off, arrow, sizeof arrow)) return 0;
        uint8_t palette[7];
        unsigned src = 0xe0d5 + read_ram(0xe0d1 + c);
        for (unsigned i = 0; i < sizeof palette; ++i) palette[i] = read_ram(src + i);
        if (!append(&off, palette, sizeof palette)) return 0;
    }
    return 0;
}

int smb2_coop_debug(int id) {
    char fields[384];
    snprintf(fields, sizeof fields, "\"enabled\":%s,\"players\":%u,\"selecting\":%u,\"cursor\":%u,"
        "\"claimed\":%u,\"complete\":%s,\"characters\":[%u,%u,%u,%u]",
        state.enabled ? "true" : "false", state.roster.count, state.roster.selecting,
        state.roster.cursor, state.roster.claimed, state.roster.complete ? "true" : "false",
        state.roster.character[0], state.roster.character[1], state.roster.character[2], state.roster.character[3]);
    cyc_tcp_ok(id, fields);
    return 1;
}

static int save(uint8_t *out, int cap) {
    if (cap < (int)sizeof state) return -1;
    memcpy(out, &state, sizeof state);
    return sizeof state;
}
static int validate(const uint8_t *in, int len) {
    if (!in || len != sizeof state) return 0;
    /* Byte-aligned representation: no host pointers, integers or padding. */
    if (in[0] != 1 || in[1] != state.enabled || in[2] > 1) return 0;
    Smb2CoopRoster r;
    memcpy(&r, in + 3, sizeof r);
    return r.count == configured && smb2_coop_roster_valid(&r) && !(in[2] && r.complete);
}
static int load(const uint8_t *in, int len) {
    if (!validate(in, len)) return 0;
    memcpy(&state, in, sizeof state);
    return 1;
}
static void reset(void) {
    configure(1);
#ifdef NESRECOMP_NET
    nes_netplay_set_local_players(1);
#endif
    /* Online uses only the sealed native game configuration. Its empty mod
     * plan still needs this title's saved offer and local binding count. */
    if(nes_mod_feature_selected("super-mario-bros-2.coop","coop"))activate();
}
static void activate(void) {
    char players[8] = "4";
    nes_mod_option_value("super-mario-bros-2.coop", "coop", "players", players, sizeof players);
    if (players[0] >= '2' && players[0] <= '4' && !players[1]) configure(players[0] - '0');
#ifdef NESRECOMP_NET
    char local[8]="1";
    nes_mod_option_value("super-mario-bros-2.coop","coop","local-players",local,sizeof local);
    if(local[0]>='1'&&local[0]<='3'&&!local[1])nes_netplay_set_local_players(local[0]-'0');
#endif
}
NES_MOD_CONSTRUCTOR(register_coop) {
#ifdef NESRECOMP_NET
    nes_netplay_session_register("coop",session_get,session_apply,session_restore);
    nes_netplay_session_set_offer("coop",session_offer);
#endif
    nes_mod_register_reset_callback(reset);
    nes_mod_register_activation_plugin("super-mario-bros-2.coop", activate);
    nes_mod_register_function_entry_plugin(PREFIX "selection", 0xe288, selection);
    nes_mod_register_function_entry_plugin(PREFIX "new-campaign",SMB2_StartGame,new_campaign);
    nes_mod_register_function_entry_plugin(PREFIX "selection-draw", 0xe3a2, selection_draw);
    nes_mod_register_function_entry_plugin(PREFIX "selection-input", 0xe3a5, selection_input);
    nes_mod_register_function_entry_plugin(PREFIX "selection-end", 0xe3f8, selection_end);
    nes_mod_register_savestate_hook(PREFIX "state", save, load);
    nes_mod_register_savestate_validator(PREFIX "state", validate);
}
