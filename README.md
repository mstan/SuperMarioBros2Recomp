# Super Mario Bros. 2 Recompiled

> [!WARNING]
> **Early preview — playtesters wanted**
>
> This game boots and appears to run well, but hasn’t been fully tested from start to finish.
>
> Co-op and netplay have not been tested.
>
> Build from source or [join RAID](https://discord.gg/Ad9BwSzctP) to request a playtest build.

Play *Super Mario Bros. 2* as a native PC game, alone or with up to four
players. Mario, Luigi, Toad and Princess can all play at once, on one screen,
in split screen or online. Adaptive widescreen, save states, rewind and full
keyboard and controller support come built in. You supply your own copy of
the game.

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/coop-select.png" width="426" alt="Four players choosing Mario, Luigi, Toad and Princess on the character select screen">
      <br><strong>Four-player co-op</strong><br>Every player picks a different character.
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/coop-shared-camera.png" width="426" alt="All four characters together at a door in World 1-1 on one shared screen">
      <br><strong>Shared camera</strong><br>The whole party on one widescreen view.
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/coop-split-screen.png" width="426" alt="Four-way split screen, each player in a different part of World 1-1">
      <br><strong>Split screen</strong><br>Each player gets a full 4:3 view and can explore on their own.
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/coop-polish/teammate-carry.png" width="426" alt="One player carrying a teammate overhead">
      <br><strong>Carry your teammates</strong><br>Lift, carry and throw other players, with no friendly damage.
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <img src="docs/screenshots/widescreen.png" width="426" alt="Mario climbing a hill in World 1-1 in 16:9 widescreen">
      <br><strong>Adaptive widescreen</strong><br>Single-player World 1-1 in 16:9.
    </td>
  </tr>
</table>

All screenshots are captures of this build.

## Features

Checked boxes indicate available features. Optional features are in the
launcher's **Mods** page.

| Available | Feature | What it adds |
|:---------:|---------|--------------|
| &#9745; | **Co-op for 2–4 players** | Each player picks a unique character and keeps their own controls, health and abilities. Players share enemies, items, coins, lives and stage progress. Off by default. |
| &#9745; | **Shared camera or split screen** | **Shared camera** keeps the party on one screen and brings teammates through doors after a short delay. **Split screen** gives each player their own view and lets them explore different rooms. |
| &#9745; | **Online co-op** | Play co-op over the internet, one player per PC, from the launcher's **Netplay** page. |
| &#9745; | **Adaptive widescreen** | Shows more of each room. Choose **Fit to screen**, 16:9, 21:9 or 32:9. On by default; turn it off for the original 4:3 picture. |
| &#9745; | **Widescreen options** | Health display at the screen edge or its original position, enemy loading across the wide view or the original range, and a camera that stops at stage edges. |
| &#9745; | **Save states and rewind** | A save-state browser with preview pictures, and rewind to undo a mistake. |
| &#9745; | **Keyboard and controller support** | Remap every button for keyboard or controller in the launcher, for each player. |
| &#9745; | **Display options** | Fullscreen, VSync, and Nearest, Linear or Sharp scaling. |
| &#9745; | **Fast-forward** | Hold to speed up play. |
| &#9745; | **Replay capture** | Keeps a rolling recording of recent offline play on your computer, so a bug can be reproduced exactly. On by default. |

## Getting started

Build the game from source with your original cartridge image.

1. Install [Git](https://git-scm.com/), [Python 3.11 or newer](https://www.python.org/downloads/)
   and [CMake](https://cmake.org/download/). On Windows, also install
   [MSYS2](https://www.msys2.org/) with its MinGW-w64 GCC and Ninja packages
   (`pacman -S mingw-w64-x86_64-gcc mingw-w64-x86_64-ninja`). Visual Studio 2022
   also works.
2. Clone the repository with its submodules:

   ```sh
   git clone --recurse-submodules https://github.com/mstan/SuperMarioBros2Recomp.git
   cd SuperMarioBros2Recomp
   ```

3. Build with your ROM. On Windows, from PowerShell:

   ```powershell
   powershell -ExecutionPolicy Bypass -File nesrecomp\tools\build_cycle_windows.ps1 `
     -ProjectRoot . -Rom "..\Super Mario Bros. 2 (USA).nes" -BuildDir build -BuildProfile release
   ```

   The game is `build\SuperMarioBros2Recomp.exe` (`build\Release\` with Visual Studio).
4. Open the game. The launcher asks for your ROM and checks it. Set up your
   keyboard or controller in **Controls**, choose features in **Mods**, then
   select **Play**.

On Linux, install CMake, Ninja, GCC/G++, Python 3.11+, `libsdl2-dev` and
`libgl1-mesa-dev`, then:

```sh
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DNESRECOMP_BUILD_PROFILE=release \
  -DNESRECOMP_ROM="/path/to/Super Mario Bros. 2 (USA).nes"
cmake --build build
```

### Playing co-op

1. In **Mods**, enable **Co-Op**, then choose **Party size** (2, 3 or 4
   players) and **Camera** (**Shared camera** or **Split screen**).
2. In the launcher's input settings, give each player their own keyboard or
   controller.
3. Start a new game. Player 1 picks first, then each player's cursor appears
   in turn; Left and Right skip characters that are already taken.

A fallen player waits for the next stage; if everyone falls, the team spends
one shared life and retries. Any player finishing a stage advances the whole
team. Changing the party size needs a restart.

For online play, set the party size in **Mods**, then host or join from
**Netplay**. Each PC plays one player and shows that player's own view. The
host's party size is used.

### Which ROM?

Use the original USA cartridge, first revision (PRG0). The launcher checks the
game data without the 16-byte iNES header, and accepts both iNES and NES 2.0
headers.

| No-Intro name | PRG+CHR CRC32 (without header) |
|---|---|
| Super Mario Bros. 2 (USA) | `57AC67AF` |

## Controls

Change any of these in the launcher's **Controls** page. Player 1 starts on
the keyboard and the first controller; other players use the next controllers.

| Action | Keyboard | Controller |
|---|---|---|
| D-pad | Arrow keys | D-pad |
| A / B | Z / X | A / X |
| Start / Select | Enter / Backslash | Start / Back |
| Menu | Esc | Right bumper |
| Fast-forward | Tab | Right trigger |
| Save-state browser | F7 | Back + left stick click |
| Rewind | F8 | Back + right stick click |
| Fullscreen | F11 | |
| Screenshot | F12 | |

Save states and rewind are not available during online play.

## Reporting problems

[Open an issue](https://github.com/mstan/SuperMarioBros2Recomp/issues) with
the commit you built, your enabled mods (including co-op party size and
camera), and steps to reproduce the problem. For gameplay bugs, **Replay
capture** helps most: quit the game, then zip the newest `*-replay-*` files
from the `diagnostics` folder beside the program, together with the session
`.log`. For online problems, include the session logs from every player.
Leave your ROM out of the attachment.

<details>
<summary>Building from source and technical details</summary>

## Build details

The build reads your ROM and translates the game's 6502 code into C inside
the build folder. Nothing from the ROM is stored in this repository. The
pinned [nesrecomp](https://github.com/mstan/nesrecomp) engine provides the
recompiler, runtime and build scripts, and
[recomp-ui](https://github.com/RetroPortingToolKit/recomp-ui) provides the
launcher. The pinned [SMB2 disassembly](https://github.com/Xkeeper0/smb2)
documents the game's addresses.

- `-BuildProfile release` is the optimized player build. Leave it out for the
  faster-compiling `quick` profile used during development.
- `tools\make_release.ps1 -Rom <ROM>` builds and packages a Windows ZIP without
  the ROM (`-SkipBuild` reuses a build). On Linux,
  `bash tools/build-linux.sh --rom <ROM>` builds an AppImage; it also needs
  `curl`, `file` and `patchelf`.
- `--widescreen off|fit|16:9|21:9|32:9`, `--widescreen-hud edges|center`,
  `--widescreen-enemies viewport|native` and
  `--widescreen-camera center|room-edges` override the Widescreen settings
  for one run.

Behavior and limits are described in [WIDESCREEN.md](WIDESCREEN.md). The
co-op and widescreen check scripts are in `tests/`.

## Repository layout

| Path | Purpose |
|------|---------|
| `game.toml`, `game-cycle.toml`, `cyc_seeds.txt` | Recompiler settings for this game |
| `smb2_coop*.c` | Co-op: roster, shared world, split views and audio |
| `game_widescreen.c` | Widescreen rendering |
| `mods/` | Co-op and Widescreen options |
| `tests/` | Co-op and widescreen check scripts |
| `tools/` | Packaging and symbol tools |
| `disasm/smb2/` | Pinned SMB2 disassembly |
| `nesrecomp/` | Pinned engine submodule |
| `recomp-ui/` | Pinned launcher submodule |

</details>

## License

For this project's code covered by the [PolyForm Noncommercial License](LICENSE),
[PERMISSIONS.md](PERMISSIONS.md) grants standing permission for voluntary
donations, sponsorships, and advertising revenue, including support for broader
development initiatives. Payment must not buy access to the software, games
built with it, or their updates, features, or game content, including early access.

Third-party components and code explicitly licensed under other terms retain those terms.

The *Super Mario Bros. 2* ROM and any data extracted from it are **not** in
this repository and are not licensed for redistribution.

---

<p align="center">
  <sub><b>R.A.I.D. — Retro AI Development</b> · a Discord for AI-assisted retro reverse-engineering, decomp &amp; recomp</sub>
</p>

<p align="center">
  <a href="https://discord.gg/Ad9BwSzctP"><img src=".github/raid-discord.png" alt="Join the Retro AI Development (R.A.I.D.) Discord" width="200"></a>
</p>
