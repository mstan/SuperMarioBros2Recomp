<#
Build the Windows release ZIP through the engine's packager.
Usage: powershell -File tools/make_release.ps1 -Rom PATH [-BuildDir DIR] [-SkipBuild] [-Version X.Y.Z]
No ROM, save, settings or mods/state.toml ships.
#>
param(
  [string]$Rom,
  [string]$BuildDir = 'build-cycle',
  [switch]$SkipBuild,
  [ValidatePattern('^(\d+\.\d+\.\d+)?$')][string]$Version = ''
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$buildRoot = if ([IO.Path]::IsPathRooted($BuildDir)) { [IO.Path]::GetFullPath($BuildDir) } else { Join-Path $root $BuildDir }
$cmakeCache = Join-Path $buildRoot 'CMakeCache.txt'
$engineRoot = Join-Path $root 'nesrecomp'
if (Test-Path -LiteralPath $cmakeCache) {
  $engineSetting = [regex]::Match((Get-Content -LiteralPath $cmakeCache -Raw), '(?m)^NESRECOMP_ROOT:[^=]+=(.*)\r?$')
  if ($engineSetting.Success) { $engineRoot = $engineSetting.Groups[1].Value.TrimEnd("`r") }
}
$cmakeArgs = @()
if ($Version) { $cmakeArgs += "-DNESRECOMP_GAME_VERSION=$Version" }
$label = if ($Version) { "-$Version" } else { '' }
$readme = @'
Super Mario Bros. 2 (USA) - NESRecomp
====================================

Supply your own Super Mario Bros. 2 (USA), PRG0 ROM.
Required PRG+CHR payload CRC32: 57AC67AF. No ROM is included.
Open the game to select the ROM in the shared recomp-ui launcher.

In Mods, enable Co-op and choose the whole party size.
Assign each local player's keyboard or controller in Input settings. For
online play, use Netplay to host or join; each PC plays one player. Each player selects an available character with their own
left/right and A. Shared selection and original game menus remain intact.
Offline play defaults to Shared camera. Teammates follow
through doors after a short delay. Choose Split screen under Camera
for separate room travel and a full 4:3 picture for each player. Online
players always have independent views. Fallen players' views follow the
first living player in seat order.

Widescreen is on by default in Mods with Fit to screen (16:9, 21:9 and
32:9 also available; turning it off returns 4:3). The camera stops at the
stage's edges so nothing outside the level shows. Health placement, enemy
loading and camera placement are its options. Saved choices take precedence.
No settings, ROM cache or save files are included in the package.

Subspace, jars and pause cards keep their original centered width.
Vertical rooms keep their authored width. Some enemy families retain
native capacity and behavior limits.
Save states are for the build that made them.
See WIDESCREEN.md for details. --widescreen off overrides saved mod settings.

Replay Capture is a separate Mods feature, enabled by default. It records
inputs and checkpoints locally in diagnostics so a problem can be reproduced.
Its on/off choice is saved independently of co-op and widescreen. Session
logs also appear in diagnostics. Recordings and logs stay on your computer.
Replay capture pauses during online matches and resumes offline. Online
session logs and determinism digests remain available.

Use F8/F9 for current-build state save/load. Save states are build-specific;
native saved progress is separate.

Controls: arrows = D-pad, Z = A, X = B, Enter = Start, Backslash = Select.
Escape = menu, F11 = fullscreen, F12 = screenshot, hold Tab = fast-forward.
Gamepads and launcher-configurable bindings are supported.

Linux: chmod +x the AppImage, then run it. Built and tested on Ubuntu 24.04
x86_64; older distributions may need newer glibc. If FUSE is unavailable,
run with --appimage-extract-and-run. Keep the AppImage in a writable folder
for portable mod settings and saves. Graphics drivers remain system-provided.

Source: https://github.com/mstan/SuperMarioBros2Recomp
License: PolyForm Noncommercial 1.0.0; see LICENSE.txt and licenses/.

'@
$extra = @{
  'WIDESCREEN.md' = (Join-Path $root 'WIDESCREEN.md')
  'licenses/Game-PERMISSIONS.md' = (Join-Path $root 'PERMISSIONS.md')
}
$packageArgs = @{
  ProjectRoot = $root; Target = 'SuperMarioBros2Recomp'; Title = 'Super Mario Bros. 2'
  BuildDir = $buildRoot; ArchiveName = "SuperMarioBros2Recomp$label-windows-x64.zip"
  ReadmeText = $readme; AdditionalFiles = $extra; CMakeArgs = $cmakeArgs
}
if ($SkipBuild) { $packageArgs.SkipBuild = $true } else {
  if (-not $Rom) { throw 'Supply -Rom with the original USA PRG0 image.' }
  $packageArgs.Rom = $Rom
}
& (Join-Path $engineRoot 'tools/package_cycle_windows.ps1') @packageArgs
