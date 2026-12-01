# Cycle CPU migration

The default backend is `cycle`. Supply the original USA PRG0 ROM, payload
CRC32 `57ac67af`; no ROM is distributed. The former backend remains available
with `-DNESRECOMP_BACKEND=legacy` in a separate build directory.

```sh
cmake -S . -B build-cycle -DNESRECOMP_ROM="/path/to/Super Mario Bros. 2 (USA).nes"
cmake --build build-cycle --config Release
python tools/cycle_probe.py --exe build-cycle/Release/SuperMarioBros2Recomp.exe --rom "/path/to/Super Mario Bros. 2 (USA).nes" --out cycle-evidence/regression
```

Fresh profiles enable adaptive Fit widescreen in the launcher's Mods page;
saved enable/aspect choices take precedence. The live decoded map,
mapped CHR, health placement, camera anchoring and original enemy loader are
retained. Graphics capture and distant basic walkers run the game's routines
in isolated cycle-machine snapshots. Speculative work advances no PPU, APU or
mapper clocks. Only intended RAM effects are committed through the cycle
memory interface. Enemy bounds retain the original native sprite clipping;
wide packets present sprites beyond the native viewport. Packet latching occurs
after the interrupt prologue and before NMI transfers OAM. Vertical presentation
uses the scroll the PPU rendered, preserving its 240-line nametable wrap.

Stock mode uses the original hardware picture and game logic. Jars, Subspace,
pause cards and static screens retain a centered native fallback. As before,
additional resident capacity covers basic walkers only; other enemy families
retain their original limits. See WIDESCREEN.md for the existing experiment's
scope. These original single-player widescreen checks are separate from the
co-op campaign checks documented in README.md. The offline shared co-op camera
fits the window, and independent co-op views keep their full 4:3 layout.

Cycle F8/F9 save/load includes owned sprite packets, resident state and validated
presentation options. Incompatible configurations are refused before restoring
guest state. Old backend binary states cannot transfer. `--no-save` disables
battery loading and writes. Existing old states remain inputs for the explicit
legacy backend; migration checks use fresh cycle states.

Developer options: `--widescreen fit|16:9|21:9|32:9|off`,
`--widescreen-hud edges|center`, `--widescreen-enemies viewport|native`, and
`--widescreen-camera center|room-edges`. `--smb2-frame-stats FILE` records
terrain coverage and isolated-call diagnostics. TCP is opt-in with `--tcp PORT`;
`smb2_ws_state` exposes the existing widescreen diagnostics.

Branch validation covers an opening-area route at 3,000 frames in stock,
presentation-only 32:9, viewport 16:9 and room-anchored 32:9. Native/interpreter
hashes, pictures, sprite/resident state and 300-frame fresh-process continuation
match exactly. Stock CPU/trace/memory match independent TriCNES at all four NTSC
alignments. The terrain coverage check passes during the vertical fall and
horizontal play; resident spawning, updates and per-frame NMI latching are
asserted. Native-enemy widescreen leaves the stock hardware hashes unchanged.

`tools/cycle_pause_probe.py --exe EXE --rom ROM --out DIRECTORY` reproduces NES
pause using real inputs from a quiet opening state. Native/interpreter results
and 210-frame continuation from a paused save match in stock, 16:9 and 32:9;
distant residents stay frozen and the pause card uses the original picture.
Fresh relocated Windows packages restore pictures exactly, reject incompatible
presentation states atomically, and expose the actual launcher Mod/options.
Fit resizing follows 426, 560, 854 and 256 pixels. The explicit legacy backend
compiles. Linux packaging receives a verified ROM and a writable Mods root;
subsequent co-op work also qualifies native Linux gameplay, current-build
state/history, audio continuation and online sessions. Packaged fresh defaults
and saved choices have a separate release check in `tests/release_catalog_probe.py`.

The earlier opening-route checks are retained alongside the later campaign
checks. Build and delivery instructions are in README.md.
