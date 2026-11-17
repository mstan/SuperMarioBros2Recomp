/* The original USA sound driver, isolated from gameplay. Local audio context
 * is a MOUT continuation; only room sound requests belong to shared World.
 * The first room supplies music. Each other distinct local room contributes
 * its original effect-owned channels, never another background song. */
#include "smb2_coop_audio.h"
#include "smb2_symbols.h"
#include "cyc_apu_voice.h"
#include "cyc_core.h"
#include "cyc_mod.h"
#include "cyc_tcp.h"
#include "mod_runtime.h"
#include "mod_savestate.h"
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

enum {RATE=48000,VOICES=4,EMPTY=65535};
typedef struct {
    uint16_t key;uint8_t channels,reserved;
    uint32_t secondary_frames;
    uint8_t secondary_effects[4],ram[2048];
    CycApuVoice *voice;
} LocalRoom;
typedef struct {
    uint32_t version,failures,frames,underruns;
    uint64_t cycle;
    uint16_t music;
    uint8_t active,count;
} AudioHeader;
static AudioHeader state;
static LocalRoom local[VOICES];
static const uint8_t *cart;
static CycApuWrite writes[512];
static unsigned write_count;
static bool write_overflow;

static uint8_t sample_read(void *ctx,uint16_t address) {
    (void)ctx;
    /* SMB2's DPCM samples reside in the original fixed final PRG bank. */
    return cart&&address>=0xc000?cart[7*0x4000+(address&0x3fff)]:0;
}
static void clear_rooms(void) {
    for(unsigned i=0;i<VOICES;i++) {
        cyc_apu_voice_free(local[i].voice);memset(&local[i],0,sizeof local[i]);local[i].key=EMPTY;
    }
    state.count=state.active=0;state.music=EMPTY;
}
void smb2_coop_audio_init(const uint8_t *verified_cart) {
    clear_rooms();memset(&state,0,sizeof state);state.version=1;state.music=EMPTY;cart=verified_cart;
}
static void observe(uint16_t address,uint8_t value,uint64_t cycle) {
    if(write_count==512||cycle>65536){write_overflow=true;return;}
    writes[write_count++]=(CycApuWrite){(uint32_t)cycle,address,value};
}
static bool driver(LocalRoom *room,const Smb2CoopAudioRoom *request,unsigned cycles,bool music) {
    static const uint8_t start[]={0xa9,0xff,0x8d,0x17,0x40};
    if(!cart||memcmp(cart+2*0x4000,start,sizeof start)||!cyc_mod_isolate_begin())return false;
    for(unsigned i=0;i<2048;i++)cyc_mod_poke((uint16_t)i,room->ram[i]);
    cyc_mod_poke(0x100,0x80); /* Native gameplay stack mode, never the pause mode. */
    for(unsigned i=0;i<6;i++)if(request->queue[i])cyc_mod_poke((uint16_t)(0x600+i),request->queue[i]);
    CycModRegs regs={2,0,0,0xf0,0x24,0};
    bool ok=cyc_mod_call(SMB2_ChangeMappedPRGBank,&regs);
    for(unsigned i=0;ok&&i<sizeof start;i++)ok=cyc_mod_peek((uint16_t)(0x8000+i))==start[i];
    write_count=0;write_overflow=false;
    if(ok)ok=cyc_mod_set_apu_write_hook(observe)&&cyc_mod_call(0x8000,&regs);
    if(ok)memcpy(room->ram,cyc_cpu_ram(),2048);
    cyc_mod_isolate_end();
    if(!ok||write_overflow)return false;
    /* Queue2 -> square1, Queue1 -> square2, Queue3 -> noise. DPCM
     * $02/$20 are background percussion; the other native requests are FX. */
    room->channels=music?31:(uint8_t)((room->ram[0x60d]?1:0)|(room->ram[0x607]?2:0)|
        (room->ram[0x60e]?8:0)|((room->ram[0x608]&~0x22)?16:0));
    if(!music&&room->channels) {
        static const unsigned field[]={0x607,0x60d,0x60e,0x608},channel[]={2,1,8,16};
        ++room->secondary_frames;
        for(unsigned i=0;i<4;i++)if(room->channels&channel[i])room->secondary_effects[i]=room->ram[field[i]];
    }
    return cyc_apu_voice_run(room->voice,writes,write_count,cycles,room->channels);
}
void smb2_coop_audio_frame(const Smb2CoopAudioRoom *rooms,unsigned count) {
    uint64_t now=cyc_cycle_count();
    if(!rooms||!count||count>VOICES){clear_rooms();state.cycle=now;return;}
    unsigned cycles=(unsigned)(now-state.cycle);
    if(!state.cycle||now<=state.cycle||now-state.cycle>65536)
        cycles=(unsigned)(cyc_cpu_hz()*cyc_frame_seconds()+0.5);
    state.cycle=now;state.music=rooms[0].key;state.active=1;++state.frames;
    for(unsigned i=0;i<VOICES;i++)if(local[i].voice) {
        bool wanted=false;for(unsigned r=0;r<count;r++)wanted|=local[i].key==rooms[r].key;
        if(!wanted){cyc_apu_voice_free(local[i].voice);memset(&local[i],0,sizeof local[i]);local[i].key=EMPTY;}
    }
    state.count=0;
    for(unsigned r=0;r<count;r++) {
        unsigned slot=VOICES;
        for(unsigned i=0;i<VOICES;i++)if(local[i].key==rooms[r].key){slot=i;break;}
        if(slot==VOICES)for(unsigned i=0;i<VOICES;i++)if(!local[i].voice){slot=i;break;}
        if(slot==VOICES){++state.failures;clear_rooms();return;}
        LocalRoom *v=&local[slot];
        if(!v->voice) {
            memset(v,0,sizeof *v);v->key=rooms[r].key;v->voice=cyc_apu_voice_new(RATE,sample_read,NULL);
            v->ram[0x600]=rooms[r].music;
        }
        if(!v->voice||!driver(v,&rooms[r],cycles,r==0)){++state.failures;clear_rooms();return;}
        ++state.count;
    }
}
void smb2_coop_audio_mix(int16_t *samples,size_t count) {
    if(!state.active)return;
    while(count) {
        size_t n=count>2048?2048:count;int32_t sum[2048]={0};int16_t pcm[2048];
        for(unsigned i=0;i<VOICES;i++)if(local[i].voice) {
            size_t got=cyc_apu_voice_read(local[i].voice,pcm,n);
            if(got<n)++state.underruns;
            if(local[i].channels)for(size_t s=0;s<got;s++)sum[s]+=pcm[s];
        }
        for(size_t s=0;s<n;s++)samples[s]=(int16_t)(sum[s]<-32768?-32768:sum[s]>32767?32767:sum[s]);
        samples+=n;count-=n;
    }
}
static int save(uint8_t *out,int capacity) {
    size_t at=sizeof state,voice=cyc_apu_voice_state_size();
    if(capacity<0||at>(size_t)capacity)return -1;memcpy(out,&state,at);
    for(unsigned i=0;i<VOICES;i++)if(local[i].voice) {
        size_t prefix=offsetof(LocalRoom,voice);
        if(prefix+voice>(size_t)capacity-at)return -1;
        memcpy(out+at,&local[i],prefix);at+=prefix;
        if(!cyc_apu_voice_state_get(local[i].voice,out+at,voice))return -1;at+=voice;
    }
    return (int)at;
}
static int validate(const uint8_t *in,int length) {
    if(!in||length<(int)sizeof(AudioHeader))return 0;
    AudioHeader h;memcpy(&h,in,sizeof h);
    size_t voice=cyc_apu_voice_state_size(),prefix=offsetof(LocalRoom,voice),stride=prefix+voice;
    if(h.version!=1||h.active>1||h.count>VOICES||
       (size_t)length!=sizeof h+h.count*stride||(!h.count&&h.active))return 0;
    if(!h.count)return h.music==EMPTY;
    CycApuVoice *probe=cyc_apu_voice_new(RATE,sample_read,NULL);if(!probe)return 0;
    uint16_t keys[VOICES];bool music=false,ok=true;
    for(unsigned i=0;ok&&i<h.count;i++) {
        LocalRoom slot;memset(&slot,0,sizeof slot);memcpy(&slot,in+sizeof h+i*stride,prefix);
        keys[i]=slot.key;ok=(slot.key&255)<64&&(slot.key>>8)<=20&&slot.channels<=31&&!slot.reserved;
        for(unsigned j=0;j<i;j++)if(keys[j]==slot.key)ok=false;
        music|=slot.key==h.music;
        if(ok)ok=cyc_apu_voice_state_valid(probe,in+sizeof h+i*stride+prefix,voice);
    }
    cyc_apu_voice_free(probe);return ok&&(!h.active||music);
}
static int load(const uint8_t *in,int length) {
    if(!validate(in,length))return 0;
    AudioHeader h;memcpy(&h,in,sizeof h);
    size_t voice=cyc_apu_voice_state_size(),prefix=offsetof(LocalRoom,voice),stride=prefix+voice;
    LocalRoom next[VOICES];memset(next,0,sizeof next);
    for(unsigned i=0;i<VOICES;i++)next[i].key=EMPTY;
    for(unsigned i=0;i<h.count;i++) {
        memcpy(&next[i],in+sizeof h+i*stride,prefix);next[i].voice=cyc_apu_voice_new(RATE,sample_read,NULL);
        if(!next[i].voice||!cyc_apu_voice_state_set(next[i].voice,in+sizeof h+i*stride+prefix,voice)) {
            for(unsigned j=0;j<=i;j++)cyc_apu_voice_free(next[j].voice);return 0;
        }
    }
    clear_rooms();state=h;memcpy(local,next,sizeof local);return 1;
}
void smb2_coop_audio_debug(int id) {
    char fields[1200];size_t n=(size_t)snprintf(fields,sizeof fields,
        "\"active\":%s,\"music_room\":%u,\"rooms\":%u,\"frames\":%u,\"failures\":%u,\"underruns\":%u,\"voices\":[",
        state.active?"true":"false",state.music,state.count,state.frames,state.failures,state.underruns);
    bool first=true;
    for(unsigned i=0;i<VOICES;i++)if(local[i].voice) {
        n+=(size_t)snprintf(fields+n,sizeof fields-n,
            "%s{\"room\":%u,\"music\":%u,\"fanfare\":%u,\"channels\":%u,\"effects\":[%u,%u,%u,%u],\"secondary_frames\":%u,\"secondary_effects\":[%u,%u,%u,%u]}",
            first?"":",",local[i].key,local[i].ram[0x609],local[i].ram[0x606],local[i].channels,
            local[i].ram[0x607],local[i].ram[0x60d],local[i].ram[0x60e],local[i].ram[0x608],
            local[i].secondary_frames,local[i].secondary_effects[0],local[i].secondary_effects[1],
            local[i].secondary_effects[2],local[i].secondary_effects[3]);first=false;
    }
    snprintf(fields+n,sizeof fields-n,"]");
    cyc_tcp_ok(id,fields);
}
NES_MOD_CONSTRUCTOR(register_coop_audio) {
    state.version=1;state.music=EMPTY;
    for(unsigned i=0;i<VOICES;i++)local[i].key=EMPTY;
    nes_mod_register_presentation_savestate_hook("super-mario-bros-2.coop.audio",save,load);
    nes_mod_register_savestate_validator("super-mario-bros-2.coop.audio",validate);
}
