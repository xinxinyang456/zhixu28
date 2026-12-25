#requires -Version 7
# Run only against synthetic fixtures. Prerequisites are resolved per mode.
param(
    [ValidateSet('build','source','exe','unit')][string]$Mode='unit',
    [string]$Python, [string]$Node, [string]$NodeModules, [string]$Chrome, [string]$CLI, [switch]$WeChat, [switch]$Live, [switch]$Directory, [switch]$Inbox, [switch]$Tap
)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$name=$Mode+'-'+[Guid]::NewGuid().ToString('N').Substring(0,9)
$lab=Join-Path $root "lab/$name";$ev=Join-Path $root "evidence/$name"
if(-not $IsWindows -or $root -notmatch '^[A-Za-z]:\\'){throw 'Use a local Windows drive.'}
for($ancestor=Get-Item -LiteralPath $root;$null -ne $ancestor;$ancestor=$ancestor.Parent){
 if($ancestor.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Use an unlinked local project directory.'}
}
foreach($d in 'src','tests','lab','evidence'){
 $path=Join-Path $root $d
 if($d -in 'lab','evidence' -and !(Test-Path -LiteralPath $path)){[void](New-Item -ItemType Directory -Path $path)}
 $item=Get-Item -LiteralPath $path -Force
 if(!$item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw "Invalid directory $path"}
 if($d -in 'src','tests' -and (Get-ChildItem -LiteralPath $path -Force -Recurse -Attributes ReparsePoint)){throw "Linked file in $path"}
}
function Resolve-TestBinary([string]$Value,[string]$Name){
 if(!$Value){$Value=(Get-Command $Name -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source}
 if(!$Value -or !(Test-Path -LiteralPath $Value -PathType Leaf) -or $Value -match '\\Microsoft\\WindowsApps\\python.*\.exe$'){throw "Provide the full path to $Name"}
 return (Get-Item -LiteralPath $Value).FullName
}
$py=$node=$mods=$chrome=$bin=''
$pw=(Get-Process -Id $PID).Path
if($Mode -ne 'exe' -or $Live){
 if(!$Python -and (Test-Path -LiteralPath "$root/.venv/Scripts/python.exe")){$Python="$root/.venv/Scripts/python.exe"}
 $py=Resolve-TestBinary $Python 'python.exe'
}
if($Mode -in 'source','exe'){
 $node=Resolve-TestBinary $Node 'node.exe'
 if(!$Chrome){$Chrome="$env:ProgramFiles/Google/Chrome/Application/chrome.exe"}
 $chrome=Resolve-TestBinary $Chrome 'chrome.exe'
 if(!$NodeModules){$NodeModules="$root/node_modules"}
 if(!(Test-Path -LiteralPath "$NodeModules/playwright/package.json" -PathType Leaf)){throw 'Pass -NodeModules pointing at node_modules containing playwright.'}
 $mods=(Get-Item -LiteralPath $NodeModules).FullName
 if($Mode -eq 'exe' -and !(Test-Path -LiteralPath "$root/dist/知序社群运营.exe" -PathType Leaf)){throw 'Missing dist/知序社群运营.exe'}
}
if($Mode -eq 'build'){
 if((Test-Path -LiteralPath "$root/dist") -or (Test-Path -LiteralPath "$root/.build")){throw 'Keep previous builds. Use a clean copy.'}
 if(!$CLI){$CLI="$env:APPDATA/npm/node_modules/@larksuite/cli/bin/lark-cli.exe"}
 $bin=Resolve-TestBinary $CLI 'lark-cli.exe'
}
foreach($p in @($lab,$ev)){[void](New-Item -ItemType Directory -Path $p)}
$e=@{SystemRoot=$env:SystemRoot;WINDIR=$env:WINDIR;ComSpec="$env:SystemRoot\System32\cmd.exe";PATH="$env:SystemRoot\System32;$env:SystemRoot";PATHEXT='.COM;.EXE;.BAT;.CMD';SYSTEMDRIVE=$env:SystemDrive;HOMEDRIVE=$lab.Substring(0,2);HOMEPATH=$lab.Substring(2);USERPROFILE=$lab;HOME=$lab;LANG='C.UTF-8';PYTHONNOUSERSITE='1';PYTHONDONTWRITEBYTECODE='1';PYTHONUTF8='1';LAB_HOME=$lab;LAB_PROJECT=$root;NODE_PATH=$mods;LAB_CHROME=$chrome;LAB_PY=$py;APPDATA="$lab/AppData/Roaming";LOCALAPPDATA="$lab/AppData/Local";TEMP="$lab/temp";TMP="$lab/temp";XDG_CACHE_HOME="$lab/cache";XDG_CONFIG_HOME="$lab/config";PLAYWRIGHT_BROWSERS_PATH="$lab/pw";LARKSUITE_CLI_CONFIG_DIR="$lab/disabled";PYINSTALLER_CONFIG_DIR="$lab/build-cache";LAB_MODE=$Mode;LAB_LOG=$ev;PSModulePath="$(Split-Path $pw)/Modules";PROCESSOR_ARCHITECTURE='AMD64';NUMBER_OF_PROCESSORS='4';PROGRAMFILES=$env:ProgramFiles}
foreach($k in 'APPDATA','LOCALAPPDATA','TEMP','TMP','XDG_CACHE_HOME','XDG_CONFIG_HOME','PLAYWRIGHT_BROWSERS_PATH','PYINSTALLER_CONFIG_DIR','LARKSUITE_CLI_CONFIG_DIR'){$e[$k]=[IO.Path]::GetFullPath($e[$k])}
foreach($k in 'TEMP','APPDATA','LOCALAPPDATA','XDG_CACHE_HOME','XDG_CONFIG_HOME','PLAYWRIGHT_BROWSERS_PATH','PYINSTALLER_CONFIG_DIR'){[void][IO.Directory]::CreateDirectory($e[$k])}
$psi=[Diagnostics.ProcessStartInfo]::new()
$psi.Environment.Clear()
foreach($k in $e.Keys){$psi.Environment[$k]=$e[$k]}
$psi.UseShellExecute=$false;$psi.CreateNoWindow=$true;$psi.WorkingDirectory=$lab
$psi.RedirectStandardOutput=$psi.RedirectStandardError=$true
$psi.StandardOutputEncoding=$psi.StandardErrorEncoding=[Text.UTF8Encoding]::new($false)
if($Mode -eq 'build'){$psi.FileName=$pw;$a=@('-NoProfile','-File',"$root/build.ps1",'-Python',$py,'-CLI',$bin)}
elseif($Mode -eq 'unit' -and $Live){$psi.FileName=$py;$a=@('-I','-B','-X','utf8',"$root/tests/live_check.py")}
elseif($Mode -eq 'unit' -and $WeChat){$psi.FileName=$py;$a=@('-I','-B','-X','utf8',"$root/tests/wechat-unit.py")}
elseif($Mode -eq 'unit'){$psi.FileName=$py;$a=@('-I','-B','-X','utf8',"$root/tests/check.py")}
elseif($Tap){$psi.FileName=$node;$a=@("$root/tests/tap-window.cjs")}
elseif($Inbox){$psi.FileName=$node;$a=@("$root/tests/inbox-window.cjs")}
elseif($Directory){$psi.FileName=$node;$a=@("$root/tests/directory-window.cjs")}
elseif($Live){$psi.FileName=$node;$a=@("$root/tests/live-window.cjs")}
elseif($WeChat){$psi.FileName=$node;$a=@("$root/tests/wechat-window.cjs")}
else{$psi.FileName=$node;$a=@("$root/tests/portable-window.cjs")}
foreach($v in $a){$psi.ArgumentList.Add($v)}
$meta=[ordered]@{mode=$Mode;cmd="& ./tests/portable.ps1 $Mode";root=$root;lab=$lab;log=$ev;parent=$PID;file=$psi.FileName;arguments=$a;paths=$e;start=[datetime]::UtcNow}
$meta|ConvertTo-Json -Depth 5|Out-File -NoClobber "$ev/session.json"
Write-Output $ev
$p=[Diagnostics.Process]::Start($psi)
$out=$p.StandardOutput.ReadToEndAsync();$err=$p.StandardError.ReadToEndAsync();$p.WaitForExit()
$log=$out.Result+"`n"+$err.Result
[IO.File]::WriteAllText("$ev/console.log",$log)
[ordered]@{pid=$p.Id;utc=[datetime]::UtcNow;exit=$p.ExitCode}|ConvertTo-Json|Out-File -NoClobber "$ev/exit.json"
if($Mode -eq 'build'){$log -split "\n"|Select-Object -Last 6}else{Write-Output $log}
exit $p.ExitCode
