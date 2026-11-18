# Create one clean local Windows ZIP. No publishing or delivery.
param([string]$Rom,[string]$BuildDir='build-cycle',[string]$OutDir='release/cycle-preview',[string]$Python,[switch]$SkipBuild,[ValidateRange(1,32)][int]$Jobs=2,[ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version)
$ErrorActionPreference='Stop'
$root=[IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
$build=if ([IO.Path]::IsPathRooted($BuildDir)) { [IO.Path]::GetFullPath($BuildDir) } else { [IO.Path]::GetFullPath((Join-Path $root $BuildDir)) }
$out=if ([IO.Path]::IsPathRooted($OutDir)) { [IO.Path]::GetFullPath($OutDir) } else { [IO.Path]::GetFullPath((Join-Path $root $OutDir)) }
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
    $toolArgs=@('-S',$root,'-B',$build,'-DNESRECOMP_BACKEND=cycle','-DSMB2_COOP_NET_TEST_BOOT=OFF','-DNESRECOMP_STARTUP_DIAGNOSTICS=ON')
    $git='C:/Program Files/Git/cmd/git.exe'
    if (-not (Test-Path -LiteralPath $git)) { $git=(Get-Command git.exe -ErrorAction Stop).Source }
    $revision=(Invoke-HiddenBuild $git @('-C',$root,'rev-parse','HEAD') | Out-String).Trim()
    $toolArgs+="-DNESRECOMP_BUILD_REVISION=$revision"
    $gameVersion=if ($Version) { $Version } else { 'development' }
    $toolArgs+="-DNESRECOMP_GAME_VERSION=$gameVersion"
    if ($Rom) { $toolArgs+="-DNESRECOMP_ROM=$((Resolve-Path -LiteralPath $Rom).Path)" }
    Invoke-HiddenBuild $cmake $toolArgs
    Invoke-HiddenBuild $cmake @('--build',$build,'--config','Release','--parallel',"$Jobs")
}
$cache=Get-Content -LiteralPath (Join-Path $build 'CMakeCache.txt') -Raw
if ($cache -notmatch '(?m)^NESRECOMP_BACKEND:STRING=cycle\r?$') { throw 'Refusing to package a legacy build.' }
if (-not $Python) {
    $match=[regex]::Match($cache,'(?m)^Python3_EXECUTABLE:[^=]+=(.*)\r?$')
    $Python=if ($match.Success) { $match.Groups[1].Value.TrimEnd("`r") } else { (Get-Command python.exe -ErrorAction Stop).Source }
}
$vswhere=Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio/Installer/vswhere.exe'
$instance=[regex]::Match($cache,'(?m)^CMAKE_GENERATOR_INSTANCE:[^=]+=(.*)\r?$')
$vs=if ($instance.Success -and (Test-Path -LiteralPath ($instance.Groups[1].Value.Trim()+ '/VC/Redist/MSVC'))) {
    $instance.Groups[1].Value.Trim()
} else {
    (Invoke-HiddenBuild $vswhere @('-latest','-products','*','-requires','Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath') | Out-String).Trim()
}
if (-not $vs) { throw 'Visual Studio C++ redistributable runtime is required.' }
$crt=Get-ChildItem -LiteralPath "$vs/VC/Redist/MSVC" -Directory | Where-Object Name -Match '^\d+(\.\d+){1,3}$' | Sort-Object { [version]$_.Name } -Descending |
    ForEach-Object { $x64=Join-Path $_.FullName 'x64'; if (Test-Path -LiteralPath $x64) { Get-ChildItem -LiteralPath $x64 -Directory -Filter 'Microsoft.VC*.CRT' } } |
    Select-Object -ExpandProperty FullName -First 1
if (-not $crt) { throw 'Missing x64 Visual C++ redistributable runtime.' }
$bin=if (Test-Path -LiteralPath (Join-Path $build 'Release/SuperMarioBros2Recomp.exe')) { Join-Path $build 'Release' } else { $build }
foreach ($dll in 'msvcp140.dll','vcruntime140.dll','vcruntime140_1.dll') { Copy-Item -LiteralPath (Join-Path $crt $dll) -Destination $bin }
$packageArgs=@((Join-Path $PSScriptRoot 'package_release.py'),'--platform','windows','--build',$build,'--out',$out)
if ($Version) { $packageArgs+=@('--version',$Version) }
Invoke-HiddenBuild $Python $packageArgs
