#pragma once
#include <stdbool.h>
#include <stdint.h>
void smb2_coop_play_init(bool enabled);
bool smb2_coop_play_view_arg(const char *value);
bool smb2_coop_play_active(void);
void smb2_coop_play_frame_end(void);
void smb2_coop_play_audio_frame(void);
void smb2_coop_play_prepare_stage(void);
const uint32_t *smb2_coop_play_present(int *width, int *height);
void smb2_coop_play_debug(int id);
void smb2_coop_play_view_debug(int id);
void smb2_coop_play_room_debug(int id,const char *line);
void smb2_coop_play_objects_debug(int id,const char *line);
void smb2_coop_play_object_cheat(int id,const char *line);
void smb2_coop_play_physics_check(int id);
void smb2_coop_play_cheat(int id,const char *line);
