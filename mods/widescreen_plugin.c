#include "mod_runtime.h"
#include "game_widescreen.h"
static void reset(void) {game_widescreen_enable(0);}
static void activate(void) {
    const char *package="super-mario-bros-2.enhancement.widescreen";
    char aspect[32]="fit",hud[32]="edges",enemies[32]="viewport";
    char camera[32]="center";
    nes_mod_option_value(package,"widescreen","aspect",aspect,sizeof aspect);
    nes_mod_option_value(package,"widescreen","hud",hud,sizeof hud);
    nes_mod_option_value(package,"widescreen","enemy_activation",enemies,sizeof enemies);
    nes_mod_option_value(package,"widescreen","camera",camera,sizeof camera);
    game_widescreen_configure(aspect,hud,enemies,camera);game_widescreen_enable(1);
}
NES_MOD_CONSTRUCTOR(register_widescreen_plugin) {
    nes_mod_register_reset_callback(reset);
    nes_mod_register_activation_plugin("super-mario-bros-2.widescreen",activate);
}
