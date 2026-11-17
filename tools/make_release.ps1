# Create local standard/widescreen cycle preview ZIPs. No publishing.
param([string]$Rom,[string]$BuildDir='build-cycle',[string]$OutDir='release/cycle-preview',[string]$Python,[switch]$SkipBuild)
$ErrorActionPreference='Stop'
$root=[IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
$build=[IO.Path]::GetFullPath((Join-Path $root $BuildDir))
function Invoke-HiddenBuild([string]$Executable, [string[]]$ToolArguments) {
    $quoted = foreach ($value in $ToolArguments) {
        $escaped = [regex]::Replace($value, '(\\*)"', '$1$1\"')
        $escaped = [regex]::Replace($escaped, '(\\+)$', '$1$1')
        '"' + $escaped + '"'
    }
    $info = New-Object Diagnostics.ProcessStartInfo
    $info.FileName = $Executable
    $info.Arguments = $quoted -join ' '
    $info.WorkingDirectory = $root
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $process = New-Object Diagnostics.Process
    $process.StartInfo = $info
    try {
        $null = $process.Start()
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        $process.WaitForExit()
        Write-Output $stdout.GetAwaiter().GetResult()
        Write-Output $stderr.GetAwaiter().GetResult()
        if ($process.ExitCode -ne 0) { throw "$Executable failed ($($process.ExitCode))" }
    } finally { $process.Dispose() }
}

if (-not $SkipBuild) {
    $cmake='C:\Program Files\CMake\bin\cmake.exe'
    if (-not (Test-Path -LiteralPath $cmake)) { $cmake=(Get-Command cmake.exe -ErrorAction Stop).Source }
    $toolArgs=@('-S',$root,'-B',$build,'-DNESRECOMP_BACKEND=cycle','-DSMB2_COOP_NET_TEST_BOOT=OFF')
    if ($Rom) { $toolArgs+="-DNESRECOMP_ROM=$((Resolve-Path -LiteralPath $Rom).Path)" }
    Invoke-HiddenBuild $cmake $toolArgs
    Invoke-HiddenBuild $cmake @('--build',$build,'--config','Release')
}
$cache=Get-Content -LiteralPath (Join-Path $build 'CMakeCache.txt') -Raw
if ($cache -notmatch '(?m)^NESRECOMP_BACKEND:STRING=cycle\r?$') { throw 'Refusing to package a legacy build.' }
if (-not $Python) {
    $match=[regex]::Match($cache,'(?m)^Python3_EXECUTABLE:[^=]+=(.*)\r?$')
    $Python=if ($match.Success) { $match.Groups[1].Value.TrimEnd("`r") } else { (Get-Command python.exe -ErrorAction Stop).Source }
}
$vswhere=Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
$vs=(Invoke-HiddenBuild $vswhere @('-latest','-products','*','-requires','Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath') | Out-String).Trim()
if (-not $vs) { throw 'Visual Studio C++ redistributable runtime is required.' }
$crt=Get-ChildItem -LiteralPath "$vs/VC/Redist/MSVC" -Directory | Sort-Object Name -Descending |
    ForEach-Object { Join-Path $_.FullName 'x64/Microsoft.VC143.CRT' } | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $crt) { throw 'Missing x64 Visual C++ redistributable runtime.' }
$bin=if (Test-Path -LiteralPath (Join-Path $build 'Release/SuperMarioBros2Recomp.exe')) { Join-Path $build 'Release' } else { $build }
foreach ($dll in 'msvcp140.dll','vcruntime140.dll','vcruntime140_1.dll') { Copy-Item -LiteralPath (Join-Path $crt $dll) -Destination $bin }
Invoke-HiddenBuild $Python @((Join-Path $PSScriptRoot 'package_release.py'),'--platform','windows','--build',$build,'--out',(Join-Path $root $OutDir))
