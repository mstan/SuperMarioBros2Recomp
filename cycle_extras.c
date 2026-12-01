#include "cyc_host_extras.h"
#include "cyc_tcp.h"
#include "cycle_bridge.h"
#include "game_widescreen.h"
#include "cyc_ring.h"
#include "smb2_coop.h"
#include "smb2_coop_play.h"
#include "smb2_coop_audio.h"
#ifdef NESRECOMP_NET
#include "nes_netplay.h"
#endif
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static FILE *stats_file;
static void close_stats(void) {if(stats_file)fclose(stats_file);stats_file=NULL;}
static void power_on(void *ctx) {(void)ctx;smb2_cycle_init();game_widescreen_init();smb2_coop_init();}
static void frame_begin(void *ctx) {(void)ctx;smb2_cycle_sync();}
static void frame_end(void *ctx) {(void)ctx;smb2_coop_play_frame_end();smb2_coop_play_audio_frame();smb2_cycle_sync();int w,h;cyc_render_present(&w,&h);if(stats_file)game_widescreen_cycle_stats(stats_file,cyc_ring_frame);}
static const uint32_t *present(void *ctx,int *w,int *h) {(void)ctx;return smb2_coop_play_present(w,h);}
static void audio_mix(void *ctx,int16_t *samples,size_t count) {(void)ctx;smb2_coop_audio_mix(samples,count);}
static bool option(void *ctx,const char *key,const char *value) {
    (void)ctx;
#ifdef NESRECOMP_NET
    if(!strcmp(key,"--coop-local-players")) {
        if(!value||value[0]<'1'||value[0]>'3'||value[1])return false;
        nes_netplay_set_local_players(value[0]-'0');return true;
    }
#endif
    if(!strcmp(key,"--coop-players")) {
        return value && value[0]>='1' && value[0]<='4' && !value[1] && smb2_coop_configure((unsigned)(value[0]-'0'));
    }
    if(!strcmp(key,"--coop-view"))return smb2_coop_play_view_arg(value);
    if(!strcmp(key,"--smb2-frame-stats")) {
        stats_file=fopen(value,"w");if(!stats_file)return false;
        fputs("frame,width,horizontal,subarea,terrain_samples,terrain_errors,residents,extra_spawns,resident_updates,mod_calls,mod_failures,latches\n",stats_file);
        atexit(close_stats);return true;
    }
    if(!strcmp(key,"--widescreen")) {
        NesAspectMode mode;if(strcmp(value,"off")&&(!nes_video_aspect_from_name(value,&mode)||mode==NES_ASPECT_STOCK))return false;
    } else if(!strcmp(key,"--widescreen-hud")) {if(strcmp(value,"edges")&&strcmp(value,"center"))return false;}
    else if(!strcmp(key,"--widescreen-enemies")) {if(strcmp(value,"viewport")&&strcmp(value,"native"))return false;}
    else if(!strcmp(key,"--widescreen-camera")) {if(strcmp(value,"center")&&strcmp(value,"room-edges"))return false;}
    else return false;
    return game_widescreen_arg(key,value)!=0;
}
void debug_server_send_fmt(const char *format,...) {
    char raw[2048];va_list args;va_start(args,format);vsnprintf(raw,sizeof raw,format,args);va_end(args);
    int id=0;if(sscanf(raw,"{\"id\":%d",&id)!=1)return;char *fields=strchr(raw,',');char *end=strrchr(raw,'}');if(!fields||!end)return;
    *end=0;cyc_tcp_ok(id,fields+1);
}
static void tcp_state(int id,const char *line) {(void)line;smb2_cycle_sync();int w,h;cyc_render_present(&w,&h);game_widescreen_debug("smb2_ws_state",id);}
static void tcp_coop(int id,const char *line) {(void)line;smb2_coop_debug(id);}
static void tcp_world(int id,const char *line) {(void)line;smb2_coop_play_debug(id);}
static void tcp_view(int id,const char *line) {(void)line;smb2_coop_play_view_debug(id);}
static void tcp_audio(int id,const char *line) {(void)line;smb2_coop_audio_debug(id);}
static void tcp_actor(int id,const char *line) {smb2_coop_play_cheat(id,line);}
static void tcp_room(int id,const char *line) {smb2_coop_play_room_debug(id,line);}
static void tcp_objects(int id,const char *line) {smb2_coop_play_objects_debug(id,line);}
static void tcp_object_cheat(int id,const char *line) {smb2_coop_play_object_cheat(id,line);}
static void tcp_physics(int id,const char *line) {(void)line;smb2_coop_play_physics_check(id);}
static void tcp_setup(void *ctx) {
    (void)ctx;
    cyc_tcp_register("smb2_ws_state","widescreen terrain, viewport and resident diagnostics",tcp_state);
    cyc_tcp_register("smb2_coop_state","co-op roster and selection state",tcp_coop);
    cyc_tcp_register("smb2_coop_world","co-op actors, team resources and campaign handoff",tcp_world);
    cyc_tcp_register("smb2_coop_view","co-op camera positions, targets and party travel",tcp_view);
    cyc_tcp_register("smb2_coop_audio","local room music and deduplicated native effect voices",tcp_audio);
    cyc_tcp_register("smb2_coop_actor","offline QA actor: player, x, y, state, invulnerability, area (secondary seats)",tcp_actor);
    cyc_tcp_register("smb2_coop_room","read cached room memory: room, addr, len",tcp_room);
    cyc_tcp_register("smb2_coop_objects","shared native object identities and update counts: room",tcp_objects);
    cyc_tcp_register("smb2_coop_object","offline QA native object: room, slot, health, state, carry_by",tcp_object_cheat);
    cyc_tcp_register("smb2_coop_physics_check","offline native object-physics arithmetic qualification",tcp_physics);
}
const CycHostExtras *cyc_host_extras(void) {
    static const CycHostOption options[]={
        {"--coop-players",true,"1|2|3|4: co-op roster"},
        {"--coop-view",true,"shared|split: offline co-op camera"},
#ifdef NESRECOMP_NET
        {"--coop-local-players",true,"1|2|3: local players on this online machine"},
#endif
        {"--widescreen",true,"fit|16:9|21:9|32:9|off"},
        {"--widescreen-hud",true,"edges|center"},
        {"--widescreen-enemies",true,"viewport|native"},
        {"--widescreen-camera",true,"center|room-edges"}
        ,{"--smb2-frame-stats",true,"FILE: terrain and isolated guest-call diagnostics"}
    };
    static const CycHostExtras extras={.present=present,.power_on=power_on,.frame_begin=frame_begin,.frame_end=frame_end,.audio_rate=48000,.audio_mix=audio_mix,.initial_fit_width=426,
        .options=options,.option_count=sizeof options/sizeof options[0],.option=option,.tcp_setup=tcp_setup};return &extras;
}
