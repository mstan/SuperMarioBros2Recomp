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
    $engine=Join-Path $root 'nesrecomp'
    if (-not $Rom) { throw 'Supply -Rom with the original USA PRG0 image.' }
    & (Join-Path $engine 'tools/build_cycle_windows.ps1') -ProjectRoot $root -Rom $Rom -BuildDir $build -EngineRoot $engine

}
$cache=Get-Content -LiteralPath (Join-Path $build 'CMakeCache.txt') -Raw
if ($cache -notmatch '(?m)^NESRECOMP_BACKEND:STRING=cycle\r?$') { throw 'Refusing to package a legacy build.' }
if (-not $Python) {
    $match=[regex]::Match($cache,'(?m)^Python3_EXECUTABLE:[^=]+=(.*)\r?$')
    $Python=if ($match.Success) { $match.Groups[1].Value.TrimEnd("`r") } else { (Get-Command python.exe -ErrorAction Stop).Source }
}
$engineMatch=[regex]::Match($cache,'(?m)^NESRECOMP_ROOT:[^=]+=(.*)\r?$')
$engine=if($engineMatch.Success){$engineMatch.Groups[1].Value.TrimEnd("`r")}else{Join-Path $root 'nesrecomp'}
& (Join-Path $engine 'tools/stage_windows_runtime.ps1') -BuildDir $build -Target SuperMarioBros2Recomp
Invoke-HiddenBuild $Python @((Join-Path $PSScriptRoot 'package_release.py'),'--platform','windows','--build',$build,'--out',(Join-Path $root $OutDir))
