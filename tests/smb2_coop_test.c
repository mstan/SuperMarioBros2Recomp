#include "smb2_coop.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static void release(Smb2CoopRoster *r) {
    const uint8_t none[4] = {0};
    assert(!smb2_coop_roster_input(r, none));
}
static void permutations(unsigned count, unsigned depth, unsigned mask, uint8_t choices[4]) {
    if (depth != count) {
        for (unsigned c = 0; c < 4; ++c) if (!(mask & (1u << c))) {
            choices[depth] = (uint8_t)c;
            permutations(count, depth + 1, mask | (1u << c), choices);
        }
        return;
    }
    Smb2CoopRoster r;
    smb2_coop_roster_init(&r, count);
    for (unsigned seat = 0; seat < count; ++seat) {
        assert(r.selecting == seat && smb2_coop_roster_valid(&r));
        for (unsigned other = 0; other < 4; ++other) if (other != seat) {
            uint8_t b[4] = {0}; b[other] = 0x83;
            unsigned cursor = r.cursor;
            assert(!smb2_coop_roster_input(&r, b));
            assert(r.selecting == seat && r.cursor == cursor);
            release(&r);
        }
        for (unsigned moves = 0; r.cursor != choices[seat]; ++moves) {
            assert(moves < 4);
            uint8_t b[4] = {0}; b[seat] = 1;
            assert(!smb2_coop_roster_input(&r, b));
            assert(!(r.claimed & (1u << r.cursor)));
            release(&r);
        }
        uint8_t b[4] = {0}; b[seat] = 0x80;
        assert(smb2_coop_roster_input(&r, b) == (seat + 1 == count));
        assert(r.character[seat] == choices[seat]);
        assert(smb2_coop_roster_valid(&r));
        release(&r);
    }
    Smb2CoopRoster locked = r;
    const uint8_t held[4] = {0x83,0x83,0x83,0x83};
    assert(!smb2_coop_roster_input(&r, held));
    assert(!memcmp(r.character, locked.character, 4));
    r.character[1] = r.character[0];
    assert(!smb2_coop_roster_valid(&r));
}

static void held_confirmation(void) {
    Smb2CoopRoster r;
    smb2_coop_roster_init(&r, 4);
    const uint8_t all[4] = {0x80,0x80,0x80,0x80};
    assert(!smb2_coop_roster_input(&r, all));
    for (int i = 0; i < 100; ++i) assert(!smb2_coop_roster_input(&r, all));
    assert(r.selecting == 1); /* P2 must release and press, even if already held. */
    assert(r.cursor == 3); /* Luigi is first available on screen, despite ROM ID 3. */
    release(&r);
    assert(!smb2_coop_roster_input(&r, all));
    assert(r.selecting == 2);
    assert(r.cursor == 2);
}

static void layouts(void) {
    const int sizes[][2] = {{1920,1080},{1280,720},{800,1200},{641,479},{320,240}};
    for (unsigned s = 0; s < sizeof sizes / sizeof sizes[0]; ++s)
        for (unsigned n = 1; n <= 4; ++n) {
            Smb2CoopRect v[4]; int w = sizes[s][0], h = sizes[s][1];
            assert(smb2_coop_layout(n,w,h,v));
            for (unsigned p = 0; p < n; ++p) {
                assert(v[p].width * 3 == v[p].height * 4);
                assert(v[p].width == v[0].width && v[p].height == v[0].height);
                assert(v[p].x >= 0 && v[p].y >= 0);
                assert(v[p].x + v[p].width <= w && v[p].y + v[p].height <= h);
                for (unsigned q = 0; q < p; ++q)
                    assert(v[p].x >= v[q].x + v[q].width || v[q].x >= v[p].x + v[p].width ||
                           v[p].y >= v[q].y + v[q].height || v[q].y >= v[p].y + v[p].height);
            }
            if (n == 3) assert(v[2].x == (w-v[2].width)/2);
        }
}
int main(void) {
    uint8_t choices[4];
    for (unsigned n = 1; n <= 4; ++n) permutations(n,0,0,choices);
    held_confirmation(); layouts();
    puts("SMB2 co-op: all 64 roster permutations, input isolation, held confirmation and 4:3 layouts passed");
    return 0;
}
