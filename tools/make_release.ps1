# Production Windows ZIPs, following SMB USA's standard + widescreen packages.
# Generate the game C from your USA ROM before running this script.
param(
    [string]$BuildDir = 'build/production-windows',
    [string]$OutDir = 'release',
    [string]$Python = 'python',
    [switch]$SkipBuild
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$vswhere = "${env:ProgramFiles(x86)}/Microsoft Visual Studio/Installer/vswhere.exe"
$vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vs) { throw 'Visual Studio C++ build tools are required' }
if (-not $SkipBuild) {
    Import-Module "$vs/Common7/Tools/Microsoft.VisualStudio.DevShell.dll"
    Enter-VsDevShell -VsInstallPath $vs -SkipAutomaticLocation -DevCmdArguments '-arch=x64' | Out-Null
    $env:PATH = (($env:PATH -split ';') | Where-Object { $_ -notmatch 'msys|mingw|devkitpro' }) -join ';'
    $cmake = "$vs/Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe"
    & $cmake -S $root -B (Join-Path $root $BuildDir) -G Ninja -DCMAKE_BUILD_TYPE=Release `
        -DNESRECOMP_ENABLE_TRACE=OFF -DNESRECOMP_ENABLE_STACK_TRACKING=OFF -DNESRECOMP_ENABLE_POSTMORTEM_RINGS=OFF
    if ($LASTEXITCODE -ne 0) { throw 'CMake configure failed' }
    & $cmake --build (Join-Path $root $BuildDir) -j8
    if ($LASTEXITCODE -ne 0) { throw 'Windows build failed' }
}
# Ship the app-local redistributable runtime, so a clean PC needs no VS install.
$crt = Get-ChildItem -LiteralPath "$vs/VC/Redist/MSVC" -Directory |
    Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName 'x64/Microsoft.VC143.CRT' } |
    Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $crt) { throw 'Missing x64 Visual C++ redistributable runtime' }
foreach ($dll in 'msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll') {
    Copy-Item -LiteralPath (Join-Path $crt $dll) -Destination (Join-Path (Join-Path $root $BuildDir) $dll)
}
& $Python (Join-Path $PSScriptRoot 'package_release.py') --platform windows `
    --build (Join-Path $root $BuildDir) --out (Join-Path $root $OutDir)
if ($LASTEXITCODE -ne 0) { throw 'Release packaging failed' }
