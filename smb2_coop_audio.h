#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
typedef struct {
    uint16_t key; /* stage in the high byte, persistent room in the low byte */
    uint8_t music,queue[6];
} Smb2CoopAudioRoom;
void smb2_coop_audio_init(const uint8_t *verified_cart);
void smb2_coop_audio_frame(const Smb2CoopAudioRoom *rooms,unsigned count);
void smb2_coop_audio_mix(int16_t *samples,size_t count);
void smb2_coop_audio_debug(int id);
