#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum { SMB2_COOP_PLAYERS = 4, SMB2_COOP_NONE = 255 };
/* Character IDs are the ROM's IDs: Mario, Princess, Toad, Luigi. */
typedef struct {
    uint8_t count, selecting, cursor, claimed;
    uint8_t character[SMB2_COOP_PLAYERS];
    uint8_t previous[SMB2_COOP_PLAYERS];
    uint8_t complete;
} Smb2CoopRoster;

void smb2_coop_roster_init(Smb2CoopRoster *r, unsigned count);
/* NES button bits; returns true only on the frame the whole roster locks. */
bool smb2_coop_roster_input(Smb2CoopRoster *r, const uint8_t buttons[4]);
bool smb2_coop_roster_valid(const Smb2CoopRoster *r);
const Smb2CoopRoster *smb2_coop_current_roster(void);
unsigned smb2_coop_configured_players(void);

typedef struct { int x, y, width, height; } Smb2CoopRect;
/* Equal-sized, complete 4:3 pictures in the available rectangle. */
bool smb2_coop_layout(unsigned count, int width, int height, Smb2CoopRect views[4]);

/* Native adapter, linked only by the cycle game. */
void smb2_coop_init(void);
bool smb2_coop_configure(unsigned count);
int smb2_coop_debug(int id);
