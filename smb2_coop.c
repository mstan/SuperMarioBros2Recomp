#include "smb2_coop.h"
#include <string.h>

void smb2_coop_roster_init(Smb2CoopRoster *r, unsigned count) {
    memset(r, 0, sizeof *r);
    r->count = (uint8_t)(count >= 1 && count <= 4 ? count : 1);
    memset(r->character, SMB2_COOP_NONE, sizeof r->character);
}

static unsigned available(const Smb2CoopRoster *r, unsigned from, int direction) {
    for (unsigned n = 0; n < 4; ++n) {
        from = (from + (direction > 0 ? 1u : 3u)) & 3u;
        if (!(r->claimed & (1u << from))) return from;
    }
    return r->cursor;
}

bool smb2_coop_roster_input(Smb2CoopRoster *r, const uint8_t buttons[4]) {
    uint8_t press = buttons[r->selecting < 4 ? r->selecting : 0] &
                    (uint8_t)~r->previous[r->selecting < 4 ? r->selecting : 0];
    memcpy(r->previous, buttons, sizeof r->previous);
    if (r->complete) return false;
    /* Native screen runs in reverse character-ID order from left to right. */
    if ((press & 3) == 1) r->cursor = (uint8_t)available(r, r->cursor, -1);
    if ((press & 3) == 2) r->cursor = (uint8_t)available(r, r->cursor, 1);
    if (!(press & 0x80)) return false;
    r->character[r->selecting++] = r->cursor;
    r->claimed |= (uint8_t)(1u << r->cursor);
    if (r->selecting == r->count) {
        r->complete = 1;
        return true;
    }
    /* The screen is Mario, Luigi, Toad, Princess, rather than ROM ID order. */
    static const uint8_t screen_order[4] = {0, 3, 2, 1};
    for (unsigned i = 0; i < 4; ++i) if (!(r->claimed & (1u << screen_order[i]))) {
        r->cursor = screen_order[i];
        break;
    }
    return false;
}

bool smb2_coop_roster_valid(const Smb2CoopRoster *r) {
    if (r->count < 1 || r->count > 4 || r->selecting > r->count ||
        r->cursor > 3 || r->complete > 1 ||
        r->complete != (r->selecting == r->count)) return false;
    unsigned mask = 0;
    for (unsigned p = 0; p < 4; ++p) {
        if (p >= r->selecting) {
            if (r->character[p] != SMB2_COOP_NONE) return false;
        } else {
            if (r->character[p] > 3 || (mask & (1u << r->character[p]))) return false;
            mask |= 1u << r->character[p];
        }
    }
    return mask == r->claimed && (r->complete || !(mask & (1u << r->cursor)));
}

bool smb2_coop_layout(unsigned count, int width, int height, Smb2CoopRect views[4]) {
    memset(views, 0, 4 * sizeof *views);
    if (count < 1 || count > 4 || width < 4 || height < 3) return false;
    int cols = count == 1 ? 1 : 2, rows = count <= 2 ? 1 : 2;
    int unit = width / (4 * cols);
    if (unit > height / (3 * rows)) unit = height / (3 * rows);
    if (!unit) return false;
    int w = 4 * unit, h = 3 * unit;
    int x = (width - w * cols) / 2, y = (height - h * rows) / 2;
    for (unsigned p = 0; p < count; ++p) {
        views[p] = (Smb2CoopRect){x + (int)(p % cols) * w,
                                 y + (int)(p / cols) * h, w, h};
    }
    if (count == 3) views[2].x = (width - w) / 2;
    return true;
}
