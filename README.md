# Super Mario Bros. 2 USA — NESRecomp

Native recompilation of **Super Mario Bros. 2 (USA)**, the Doki Doki Panic-derived
game. Supply your own USA PRG0 ROM (payload CRC32 `57AC67AF`). ROMs are not included.

## Experimental widescreen mod

In **Mods**, enable **Super Mario Bros. 2 USA Widescreen (Experimental)**.
Choose Fit window, 16:9, 21:9 or 32:9, and place the health display at the screen
edge or its native position. Enemy loading can follow the wide viewport or use
the original screen range. The mod is disabled by default.

The custom renderer reads the game's live decoded area, including terrain edits.
The native view stays centered by default. The optional **Camera placement →
Anchor to room edges (experimental)** setting avoids empty space at horizontal
room ends. Vertical rooms keep their authored width; unused space takes the
scene's backdrop color. Jars and potion-door Subspace keep their original width.
Stock play uses the original renderer and game logic.

See [WIDESCREEN.md](WIDESCREEN.md) for behavior, validation and experimental limits.

Command-line preview:

```powershell
.\SuperMarioBros2Recomp.exe ..\smb2.nes --widescreen 32:9
```

Additional options: `--widescreen off`, `--widescreen-hud edges|center`, and
`--widescreen-enemies viewport|native`, and `--widescreen-camera center|room-edges`.

## Building

Initialize the pinned dependencies with `git submodule update --init --recursive`,
then use `setup.bat` or `setup.sh`. The generated game C is derived from the owner
ROM and `game.toml`; do not edit it manually. Regenerate it whenever hooks change.

The pinned [SMB2 disassembly](https://github.com/Xkeeper0/smb2) documents the USA
addresses. On Windows, `python tools/gen_widescreen_symbols.py --rom smb2.nes`
assembles and verifies its PRG/CHR payload against the ROM before refreshing
`smb2_symbols.h`.

This repository uses the [PolyForm Noncommercial License 1.0.0](LICENSE).
