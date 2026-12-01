#include "cyc_widescreen.h"
#include "mod_runtime.h"
#include "game_widescreen.h"
static void reset(void) {game_widescreen_enable(0);}
static void activate(void) {
    const char *package="nesrecomp.widescreen";
    char aspect[32]="fit",hud[32]="edges",enemies[32]="viewport";
    char camera[32]="room-edges";
    nes_mod_option_value(package,"widescreen","aspect",aspect,sizeof aspect);
    nes_mod_option_value(package,"widescreen","hud",hud,sizeof hud);
    nes_mod_option_value(package,"widescreen","enemy_activation",enemies,sizeof enemies);
    nes_mod_option_value(package,"widescreen","camera",camera,sizeof camera);
    game_widescreen_configure(aspect,hud,enemies,camera);game_widescreen_enable(1);
}
/* The engine owns the Widescreen mod (cyc_widescreen.h); this is the hook. */
static void apply(void *ctx,bool on,const char *aspect){(void)ctx;(void)aspect;if(on)activate();else reset();}
static const CycWidescreen s_widescreen={apply,NULL};
NES_MOD_CONSTRUCTOR(register_widescreen_plugin) {
    cyc_widescreen_register(&s_widescreen);
}
