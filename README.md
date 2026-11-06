# Super Mario Bros. 2 USA — NESRecomp

Native recompilation of **Super Mario Bros. 2 (USA)**, the Doki Doki Panic-derived
game. Supply your own USA PRG0 ROM (payload CRC32 `57AC67AF`). ROMs are not included.

## Downloads

Get Windows x64 ZIPs and the Linux x86_64 AppImage from
[Releases](https://github.com/mstan/SuperMarioBros2Recomp/releases/latest).
The standard packages start with stock play; enable **Widescreen (Experimental)**
in the shared launcher’s **Mods** screen. The separate widescreen Windows ZIP
starts at 16:9 with viewport enemy loading and room-edge camera placement.

The Linux build targets Ubuntu 24.04 or a compatible newer distribution. Mark
the AppImage executable with `chmod +x`, then run it. Without FUSE, use
`--appimage-extract-and-run`. Keep it in a writable folder for portable settings.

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
then use `setup.bat` or `setup.sh`. Cycle CPU is now the source default:

```sh
cmake -S . -B build-cycle -DNESRECOMP_ROM="/path/to/Super Mario Bros. 2 (USA).nes"
cmake --build build-cycle --config Release
```

CMake verifies the ROM and generates cycle C from `game-cycle.toml` and the
interpreter seed file. Do not edit generated C. The former backend is available
with `-DNESRECOMP_BACKEND=legacy` and its existing `game.toml`/generated sources.
See [CYCLE-MIGRATION.md](CYCLE-MIGRATION.md) for validation and save-state changes.

The pinned [SMB2 disassembly](https://github.com/Xkeeper0/smb2) documents the USA
addresses. On Windows, `python tools/gen_widescreen_symbols.py --rom smb2.nes`
assembles and verifies its PRG/CHR payload against the ROM before refreshing
`smb2_symbols.h`.

Local unpublished cycle preview packages use `tools/make_release.ps1 -Rom
"path/to/stock.nes"` on Windows (Python 3.11+), or
`bash tools/build-linux.sh --rom "/path/to/stock.nes" --version 1.0.0` on Linux.
The Windows script also supports `-SkipBuild` for a verified Release build.
Packages stage the shared launcher and pristine Mods catalog and exclude ROMs,
saves and local settings. Windows includes a separate authored widescreen preset.
TCP diagnostics start only when requested with `--tcp`. Linux prerequisites are
CMake, Ninja, GCC/G++, Python 3.11+, `libsdl2-dev`, `libgl1-mesa-dev`, `curl`,
`file` and `patchelf`. Use a fresh output directory for each packaging run.

This repository uses the [PolyForm Noncommercial License 1.0.0](LICENSE).

## License

For this project's code covered by the [PolyForm Noncommercial License](LICENSE),
[PERMISSIONS.md](PERMISSIONS.md) grants standing permission for voluntary
donations, sponsorships, and advertising revenue, including support for broader
development initiatives. Payment must not buy access to the software, games
built with it, or their updates, features, or game content, including early access.

Matthew Stanley has authority from the relevant copyright holders to grant
these permissions for the project's PolyForm-covered code. Third-party
components and code explicitly licensed under other terms retain those terms.
