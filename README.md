# Super Mario Bros. 2 USA — NESRecomp

Native recompilation of **Super Mario Bros. 2 (USA)**, the Doki Doki Panic-derived
game. Supply your own USA PRG0 ROM (payload CRC32 `57AC67AF`). No ROM is included.

## Four-player co-op

Enable **Co-Op** in the launcher's Mods page and choose **Party size**.
Assign each player's keyboard or controller in Input settings before starting.
Each player selects a unique character on the original character-selection screen:
P1 chooses first, then the next player's cursor appears on the first available
portrait. Left/right skips claimed characters and A confirms. Everyone spawns
together after the last confirmation. Mario, Luigi, Toad and Princess retain
their original movement, jumping, floating and lifting abilities.

Players have independent controls and health. In split screen or online, take
different doors, enter jars or Subspace independently, then meet again in the
same shared world. Nearby players share enemies, carried items, pickups and
terrain changes. Characters can stand on, lift, carry and throw teammates without
friendly damage. Standing on a teammate prevents that teammate from jumping.
The lower player can walk away while the upper player stays in place and falls
when they lose support. Keys and carried objects keep one shared identity.

Any player's stage completion or warp advances the whole team. A Subspace
mushroom upgrades and heals everyone, including waiting players; ordinary hearts
heal only their collector. Coins, extra lives and continues belong to the team.
A fallen player waits for the next stage. If everyone falls, the team spends
one shared life and retries with the same characters. The stage finisher controls
the original Bonus Chance screen. Bosses, Wart and the original ending remain.

Offline play defaults to **Shared camera (Fit to screen)** under **Offline view**.
The camera follows the group and stops scrolling when players reach opposite
edges. After one player enters a new room, the camera stays with the rest of
the party for about 2.5 seconds so they can finish what they are doing before
following. Choose **Split screen** for
independent room travel and a full 4:3 view per player. Two views sit side by
side, three put one below the first two, and four use a 2×2 grid. A fallen
player’s view follows the first living player in seat order and switches as
players fall. Selection, bonus and ending screens use the game's original layout.
Shared camera mode plays the displayed room's music, including during the door
delay. With independent views, music follows the first local player's room.
Other displayed rooms contribute gameplay effects once, even if views overlap.

For online play, set the party's total size and **Players on this PC when online**
in Mods, then use Netplay to host or join. Machines can contribute multiple local
players, with four total; assign each local player's controls separately. The
host's party size is adopted before play and each machine keeps its local count.
Seats follow peer order. Each machine displays its own local players' views.
Party-size changes require restarting the game; there is no mid-stage joining.

**Replay Capture** is a separate default-on Mods feature with its own saved
on/off choice. It records offline inputs and checkpoints for reproduction.
Capture pauses during online matches and resumes offline; online session logs
and determinism digests remain available. Recordings stay on your computer.

Qualification covers all 20 campaign stages, native stage exits and boss/ending
handlers, all 114 authored areas' terrain, and representative distinct mechanics.
Stage access, positioning, protection and boss damage are forced where useful;
the checks let native pickup, collision, phase, transition and ending handlers
produce their results. They do not establish ordinary combat difficulty or feel.
Windows and Linux checks cover current-build snapshots, rewind/replay, complete
native/interpreter world and audio continuation, local and mixed-seat sessions,
forced rollback, matching peer digests, rematches and return to offline play.
Online qualification uses a private current lobby server and loopback ICE links;
it does not establish WAN/NAT coverage. SDL virtual-controller checks exercise
saved device ownership for each local seat.


The dependency-free roster/layout tests build with
`cmake -S tests -B build-coop/tests`, followed by the normal build and CTest
commands. `tests/smb2_coop_probe.py --exe <cycle executable> --rom <USA ROM>
--out <new disposable directory>` verifies one through four seats in the built
game, native/interpreter equivalence, persisted Mods activation, exact
mid-selection save/load, and rejection of inconsistent roster snapshots. All
probes are headless and preserve player saves/settings. The local compositor
uses original character art and native HUD tiles; three players have a centered
lower 4:3 view with side bars.

`tests/smb2_coop_world_probe.py --exe <cycle executable> --rom <USA ROM>
--out <new disposable directory> --rooms` drives a hidden, muted game through
its TCP interface to verify independent movement, original-door separation and
reunion, and an exact multi-room snapshot round trip. It uses isolated settings
and requires the normal recomp-ui-enabled build for its paused snapshot check.
Add `--pickup` to exercise the original grass pull and check that the carried
vegetable follows P2 after P1 arrives. Co-op owns the explicit 4:3 split views;
the single-player widescreen simulation extensions yield while co-op is active,
without changing the saved widescreen selection.
Use `--deaths` for individual waiting and team retry; `--first-fallen 1` exercises
P1's separate native controller path. `--interp-only` and `--widescreen 16:9`
also work with these runtime scenarios.
`--transfer` extends the pickup case through three room transfers; `--doors`
checks overlapping original animations and both completed transitions.
`--progress 1|2|3|4` exercises the native first-stage exit, bonus input ownership,
another approaching player and the next stage. `--warp 1|2|3|4` forces the native
jar-entry state, then checks the original world-warp flow and party revival.
Add `--race` to `--progress 2` or `--progress 4` for simultaneous warp/stage
requests. `--game-over continue|new` checks retained or fresh roster behavior.
`tests/smb2_coop_campaign_probe.py --exe <cycle executable> --rom <USA ROM>
--out <new disposable directory> --stage <0-18>` checks an authored stage exit.
World 1-6 bosses use their original phase/death and terrain-door handlers with
forced damage prerequisites. Other stages use native B crystal collection and
Hawkmouth entry. Actual SDL action rows control the finisher's bonus and the
party's next-stage entry.
`--subspace 1|2|3|4` checks authored potion pickup, throwing, native door entry,
the mushroom handler's shared upgrade, and timed return. With `--subspace 2`,
add `--subspace-peer separate|overlap` for different windows and both upgrades,
or staggered visits to the same cached window without another upgrade.
`--jar 1|2|3|4` prepares World 1-2 and uses native Down input on its pointer jar;
add `--jar-generic` for its regular jar. `--jar-peer` with seat 1 or 2 checks
shared occupants, staggered returns and cached re-entry. Both return paths are
saved and loaded immediately before the original above-top exit handler runs.
`--pool` brings all four players through original doors, spreads their cameras,
checks native actor identities/update counts, and compares the replacement
object movement against 1,440 original-ROM arithmetic cases. The probes protect
players to isolate these checks from ordinary combat, and each uses its own
settings, Mods and recording directories.
Use `tests/smb2_coop_probe.py --continue-from <current-build world checkpoint>`
with its usual executable, ROM and output arguments to compare subsequent
native/interpreter hardware hashes, complete world snapshots and rendered art.
Pass the checkpoint's matching `--widescreen` setting when applicable.

`tests/smb2_coop_platform_probe.py` checks authored terrain and moving platforms
with the same executable, ROM and disposable output arguments. `--ice` exercises
two characters accelerating in opposite directions on World 4-1 ice, then their
original release friction while another room remains occupied. Fixed-frame
native/interpreter continuations compare world state, hardware, pictures and
audio. `--conveyors` checks simultaneous opposite World 7-2 belts, with exactly
one pixel of floor motion per world step and unaffected teammates in another
room. Both cases pass on Windows and Linux. Stage access, positions, health and
damage protection are forced; terrain, movement and friction results are not.
`--pow` exercises an original World 1-1 block's pickup, throw, shared-room quake,
native enemy defeat and persistent consumption. `--stopwatch` forces four prior
large vegetables, then checks the native fifth pickup, room-local enemy freeze,
unaffected movement in another room, original countdown and expiry.
`--star` forces four prior cherries, collects an authored fifth cherry and its
original spawned star, then checks individual invincibility, hostile damage to
another player, original expiry and music restoration. Players sharing a room
each run the original player-timer tail; the room and enemies still tick once.
These cases pass on Windows and Linux, including complete native/interpreter
continuation for stopwatch and star. `tests/smb2_coop_history_probe.py --star`
also checks rewind and exact recorded hardware/world replay across star expiry;
use a protected checkpoint with no more than 32 star-timer ticks remaining so
the whole scenario fits within retained rewind history.

`--authored-stage 0..19` derives real campaign areas from the original level
tables; repeat `--authored-area` to target individual areas. All 114 authored
areas pass native terrain checks across their pages, with landing or falling,
independent horizontal input and jumping where the original geometry permits.
Room headers are checked against the supplied ROM. Fully solid padding is
identified explicitly. These checks use protected, positioned characters and
do not substitute for the separate exit, boss, pickup and special-mechanic cases.

## Downloads

Get Windows x64 ZIPs and the Linux x86_64 AppImage from
[Releases](https://github.com/mstan/SuperMarioBros2Recomp/releases/latest).
New packages contain one Windows ZIP with co-op, widescreen and the separate
default-on **Replay Capture** mod. Single-player gameplay starts with adaptive
**Fit window** widescreen. Co-op adjusts the shared offline camera to the window
and uses full 4:3 views in split screen. Saved Mods
and input choices are preserved when updating; no settings or saves are shipped.
Replay capture pauses during online matches and resumes offline; online
session logs and determinism digests remain available.
Release 1.2.0 adds the cooperative campaign.

The Linux build targets Ubuntu 24.04 or a compatible newer distribution. Mark
the AppImage executable with `chmod +x`, then run it. Without FUSE, use
`--appimage-extract-and-run`. Keep it in a writable folder for portable settings.

## Experimental widescreen mod

In **Mods**, configure **Super Mario Bros. 2 USA Widescreen (Experimental)**.
Choose Fit window, 16:9, 21:9 or 32:9, and place the health display at the screen
edge or its native position. Enemy loading can follow the wide viewport or use
the original screen range. Fresh packages enable adaptive **Fit window**;
previously saved aspect and enable choices take precedence.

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
`bash tools/build-linux.sh --rom "/path/to/stock.nes" --version 1.2.0` on Linux.
The Windows script also supports `-SkipBuild` for a verified Release build and
`-Jobs 2` to bound compilation. Packages stage the shared launcher, co-op,
widescreen and Replay Capture manifests; ROMs, generated guest code, saves,
local settings and recordings are excluded. No `mods/state.toml` is shipped.
The Linux wrapper refreshes packaged manifests while retaining saved choices.
After campaign qualification and final catalog labeling, `-Version X.Y.Z` on
Windows or `--release --version X.Y.Z` on Linux produces the final release name.
These commands create local artifacts; they do not publish or deliver them.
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
