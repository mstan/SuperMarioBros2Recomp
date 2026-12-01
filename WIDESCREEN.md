# SMB2 USA widescreen

This mod targets USA PRG0, payload CRC32 `57AC67AF`. Fit and the fixed presets use
the engine's square-pixel presentation: widths 426, 560 and 854 at 240 lines.
The camera anchors at the stage's edges by default (**Anchor to stage edges**):
the wide view stops at the ends of horizontal rooms, so nothing outside the
level shows, without changing the guest camera or player movement. **Keep native
view centered** keeps the native 256-pixel view in the middle instead. Anything
outside the room (a room narrower than the view, the sides of a vertical room)
is drawn black, as around a 4:3 picture, in single-player and in co-op.

## Rendering and gameplay

SMB2 decodes the full area into SRAM at `$6000`, as 240-byte pages of 16-by-15
metatiles. The renderer reads that live map, the original tile-quad tables,
mapped CHR and palette. Collision and rendering therefore share the game's
terrain, including changes made during play. Horizontal nametable parity is
inverted by `ResetPPUScrollHi`; the renderer unwraps the captured pixel scroll
against the absolute camera instead of treating nametable parity as world parity.

The original PPU pass continues running for guest-visible PPU behavior. Titles,
transitions, jars and Subspace use a centered native fallback. Ordinary vertical
rooms render their original 256-pixel width with black outside it.
The health sprites can be placed at the actual left screen edge.

Pause and other static cards use the original centered PPU image. The game
replaces the level graphics and palette for these screens; its `StackArea`
rendering mode selects the fallback even while the decoded level remains loaded.
Widescreen residents remain intact for unpausing and saving inside the pause card.

Potion-door Subspace creates a single mirrored screen in `$0700`, with its own
movement bounds and object creation. It intentionally remains at its original
width. The wider scenery experiment was removed because the extra scenery was
outside that playable room.

Camera anchoring uses the authored horizontal room length. The view stops at
either edge; rooms narrower than the selected viewport are centered. Vertical
rooms, jars and Subspace keep their existing placement. Terrain and sprites
share the same presentation offset, while health placement is independent of
that offset. Viewport spawning and despawning follow the shifted visible range.

Viewport loading scans authored enemy records across the visible horizontal
range with a small buffer. Native initialization retains object identity,
position, facing and type-specific setup. The original despawn checks use the
wider horizontal range while retaining their vertical and special-object rules.

Shyguys, Tweeters and Porcupos can move into a pool of 64 distant residents.
They run the original walker routines against the live collision map on isolated
guest state, without advancing emulated clocks. Nearby enemies transfer back to
the original interaction slots. Carried/thrown objects and native projectile
slots stay with the game. Distant residents do not perform player contact;
promotion restores the game's ordinary interactions near the player.

Original graphics routines produce independent world-positioned sprite packets
for the margins. The native sprite clipping remains intact, preventing wrapped
8-bit sprite coordinates from creating ghosts in the center. Temporary camera
projections and widened culling bounds cannot be interrupted by a vblank or save.
Presentation packets and resident state are included in mod savestates.

## Validation of this first pass

- The pinned disassembly assembles to a byte-identical USA PRG/CHR payload.
- Stock scripted route: 204/204 frame hashes match the untouched executable.
  The engine upgrade changes some intermediate machine-boundary hashes; this is
  a framebuffer parity result, not a claim of cycle-exact old-engine identity.
- With original enemy loading selected, the vertical entrance and horizontal
  1-1 route match stock RAM and native pixels at eight checkpoints, apart from
  health relocation and the original leftmost-eight-pixel display mask.
- Live terrain opacity agrees with the native PPU across 57,600 checked pixels
  per checkpoint on the entrance/1-1 route. A 256-pixel initial offset was found
  and fixed through this comparison.
- 16:9, 21:9, 32:9 and Fit complete the route without dispatch misses. Saving,
  advancing, loading and repeating produces matching RAM and screenshots.
- Live Fit resizing covers 426, 560, 854 and 256-pixel output.
- The 32:9 sample contains seven distant residents plus a native enemy, exceeding
  the original five ordinary spawn slots.
- Room-edge anchoring preserves guest RAM and the native view's pixels with
  original enemy loading, apart from the independently placed health display.
  F2's left edge and a synthetic final-page return were checked at all presets.
- The centered mode matches the previous binary's screenshots and RAM through
  the owner's F1 Subspace entry, timeout exit and F2 route. Subspace remains
  narrow. Both camera modes replay saves identically, and the saved Mods camera
  option activates correctly.

`tests/widescreen_probe.py` runs the route in an isolated directory with a
TRACE-enabled executable. It records screenshots, guest RAM, object positions
and `smb2_ws_state` diagnostics, then checks save/load determinism. Example:

```powershell
python tests/widescreen_probe.py --exe build_release/SuperMarioBros2Recomp.exe `
  --rom smb2.nes --out build/ws/check --aspect 32:9
```

`tests/widescreen_rooms_probe.py` accepts the owner's potion-door F1 and
horizontal-entrance F2 fixtures. It compares centered mode with the prior binary,
then checks native pixels and RAM with camera anchoring, Subspace entry/exit and
replay, aspect presets, live Fit resizing, and the saved mod option. The right-edge
case uses debug return coordinates followed by the original game's Subspace-exit
redraw; it is a rendering check, not a playthrough to the stage exit.

`tests/widescreen_pause_probe.py` reproduces Start from an owner gameplay save.
It checks native pause-card pixels and black margins, frozen resident updates,
unpause state, and paused-save replay across all fixed aspects and both camera
policies. The 32:9 unpaused scene and RAM match the pre-fix binary.

## Experimental limits

This is an opening-area experiment, not a full-game certification. Bosses,
generators, linked/special actors, vertical wrapping, jars and Subspace still
need broader playtesting. Only the basic walker family has extra resident
capacity; other types retain the native slot limits. Distant residents do not
simulate contact with each other. Their terrain collision and movement continue.
The original crowd and OAM behavior can still affect actors in the native view.

Old savestates are not promised compatible across mod versions. User ROMs and
saves remain local. No new engine source changes are required by this experiment.
