# Super Mario Bros. 2 USA — NESRecomp

Native recompilation of **Super Mario Bros. 2 (USA)**, the Doki Doki Panic-derived
game. Supply your own USA PRG0 ROM (payload CRC32 `57AC67AF`). ROMs are not included.

## Co-op development branch

The `feat/four-player-coop` branch implements sequential native character
selection, simultaneous native character controllers and independent local
4:3 views for two to four logical input seats. Enable **Co-op
Development Preview** in Mods and select the player count. Each player confirms
with A; left/right skips claimed characters. Confirmed cursors and portraits
remain visible. Characters stay assigned through subsequent stage entries and
retries. Change the party size in the launcher before starting a new game.

Online machines can each contribute one, two or three local players, with
four humans total. In Mods, set **Players** to the whole party size and
**Players on this PC when online** to this machine's share. Assign each local
player's controls in the launcher's input settings. The host's party setting
is adopted before play; each machine keeps its own local count. Local seats
are assigned consecutively in peer order. One local player receives a full
window view; two receive side-by-side 4:3 views; three receive two above and
one centered below. Selection, bonus and ending screens remain shared.

Windows and Linux sessions through a private current lobby server cover four
separate peers and two local players on each of two peers over ICE. Checks
include native selection, personal views, forced rollback, matching settled
digests, rematches and an exact offline restart in the same process. SDL virtual
controller checks also cover saved device ownership for each local seat. These
checks use loopback game links and do not establish WAN or NAT coverage. Full
campaign qualification and release packaging remain in progress.

Music follows the first local player's room, including their last room while
fallen. Other displayed rooms contribute their original gameplay sound effects;
overlapping views share one room voice. The original sound driver and existing
2A03 audio renderer supply these sounds. Local audio resumes with current-build
snapshots and stays outside shared simulation digests. Windows and Linux checks
cover native/interpreter WAV equivalence, room separation and mixed-seat rollback
with different Subspace/overworld music. Windows also covers four separate peers.

**This is an unfinished development build.** The current room runtime has been
checked with P2 taking the original intro-area door while the others remain
behind, followed by P1 joining P2 in the outdoor area. Room caches retain terrain,
objects and palette state, and a room's world logic runs once per frame. A native
grass pickup stays consumed when another player arrives. Object updates use their
carrier or the nearest living character in the room, and native object art is
captured separately for each view. A 127-slot native object pool replaces the
original nine slots, and activation follows the union of the players' views.
The four-player runtime check exercises 11 authored objects at once, independent
movement during P1's room transition, and deduplicated overlaps. Broader
spawn/consumption qualification and full campaign coverage remain unfinished. The preview
is disabled by default and is not a campaign-qualified multiplayer release.
Individual native deaths wait without spending stock. A full team wipe spends
one shared life and retries all four with their retained characters. These
checks force the original dying state. Separate native enemy contact and spike
checks damage the affected players, while friendly held/thrown bombs cause no
team damage. The whole campaign still requires qualification.

Stage exits and warps use the original campaign handlers for the whole party.
The first-stage check covers each seat finishing, revival of a waiting player,
retained characters, and native Bonus Chance controlled by the finisher.
Approaching during another player's hawkmouth animation does not take over the
exit. Native warp-handler checks retain team lives, coins and characters.
These checks force boss defeat and pickup or jar-entry prerequisites; they do
not establish ordinary combat, pickup or authored warp-entry collision behavior.
The native game-over Continue spends a shared continue and retains characters.
A new campaign resets selection and requires all four players to confirm again.
The original Wart death, final door, ending, cast and final screen have also
been checked, including continuation across native/interpreter snapshots.
Broader bosses, authored warps and full campaign routes still require checks.
The six World 1-6 boss exits now have native progression checks: Mouser,
Tryclyde, Fryguy and Clawgrip activate in their authored rooms; forced damage
lets their original phase/death handlers create the original terrain exit.
Fryguy must create four flames and extinguish them before the last one creates
the door. P2's native Up input, Bonus Chance and next-world entry advance the
whole party and revive a waiting seat. Pending boss continuations match the
native and interpreter executors, including World records and audio. These
checks bypass ordinary attacks; they do not establish normal boss hit detection.
Normal-stage exit checks use actual B-button crystal collection, the native
Hawkmouth, finisher bonus and whole-team next-stage entry. A Hawkmouth's
authored destination stays attached to the exit when its swallowing animation
moves a character across a page boundary. The saved handoff resumes the same
destination through current-build snapshots and rollback.

Carried objects retain their complete native state across ordinary room changes,
using an available destination slot instead of the original fixed slot five.
The vegetable fixture checks three doors, occupied cached rooms and a new room,
with one active item and its original grass remaining consumed. Native door
animations retain separate entrants, including overlapping entries through the
same door. Regular and pointer jar checks use authored World 1-2 entrances,
shared native enemies/key, staggered returns and cached re-entry. Each visitor
keeps their own native jar type and return position. Exit positioning is forced
above the jar to exercise its original return handler. Native key pickup,
throwing, handoff, lock use and the original Phanto's holder targeting and room
migration have been checked with persistent shared identities. Other jar layouts
and special transitions still need broader campaign checks.

Subspace uses the original potion, door, terrain-generation, mushroom and return
handlers. Generated windows retain their source room and terrain independently;
visitors keep their own return positions and timers, including overlapping visits
to the same cached window. Mushroom consumption is shared across rooms. Each
upgrade raises and restores the whole party's health, including fallen teammates
who keep waiting. Native potion pickup and throwing have been checked for all
four characters. Actual B-button mushroom collection applies both original
upgrades and healing to the whole team, including fallen players. The native
same-stage retry retains capacity and consumption; a new stage resets them.
Ordinary hearts heal only their collector. Broader campaign resource checks
remain open.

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
**Fit window** widescreen. Co-op keeps each player's full 4:3 view. Saved Mods
and input choices are preserved when updating; no settings or saves are shipped.
Replay capture pauses during online matches and resumes offline; online
session logs and determinism digests remain available.
The co-op branch remains a development preview until campaign qualification is
complete; the existing release link does not imply this branch has been released.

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
`bash tools/build-linux.sh --rom "/path/to/stock.nes" --version 1.0.0` on Linux.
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
