# v1.0.0

First Windows x64 and Linux x86_64 release of Super Mario Bros. 2 (USA), with
the shared recomp-ui launcher and **Widescreen (Experimental)** in **Mods**.

- Custom rendering from the live decoded area map, including terrain edits.
- Adaptive Fit, 16:9, 21:9 and 32:9 presentation.
- Viewport enemy loading, with original 4:3 loading available as an option.
- Health display at the screen edge or its native position.
- Optional room-edge camera placement to reduce empty space in horizontal rooms.
- Native pause cards render correctly while retaining widescreen state on resume.
- Subspace and jars deliberately retain their original centered width.

| Download | Initial setting |
| --- | --- |
| `SuperMarioBros2Recomp-windows-x64.zip` | Stock; enable widescreen in Mods |
| `SuperMarioBros2Recomp-widescreen-windows-x64.zip` | Widescreen 16:9, viewport enemies, room-edge camera |
| `SuperMarioBros2Recomp-linux-1.0.0-x86_64.AppImage` | Stock; enable widescreen in Mods |

Supply your own USA PRG0 ROM, PRG+CHR payload CRC32 **57AC67AF**. No ROMs,
saves or local settings are included. The widescreen ZIP contains an authored
release preset. `SHA256SUMS.txt` covers all three downloads.

The AppImage was built and tested on **Ubuntu 24.04 x86_64**. Mark it executable
with `chmod +x` and run it; use `--appimage-extract-and-run` if FUSE is unavailable.
Keep it in a writable directory for portable settings. Older distributions may
need a newer glibc. Windows ZIPs include SDL2 and the app-local Visual C++ runtime.

Widescreen remains experimental. Some actor families retain native slot limits;
full-game playtesting is ongoing. Savestates are not guaranteed compatible across
versions. See [WIDESCREEN.md](WIDESCREEN.md) for scope and limitations.

Release validation: both production builds disable TCP tracing, stack tracking
and diagnostic rings. Clean extracted packages retain **204/204 stock route frame
hashes**. Windows and Linux match for stock, saved widescreen activation, explicit
CLI activation and the stock override, including horizontal-room and pause/replay
captures, with zero dispatch misses. The pause card matches the native layout
(excluding the blinking PAUSE label's phase); saved pause replay is deterministic.
The real shared launcher and experimental Mods checkbox were checked on both
platforms. Broader widescreen behavior was visually approved before packaging.
