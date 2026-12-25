#requires -Version 7
param(
 [Parameter(Mandatory)][ValidatePattern('^[a-z0-9-]+$')][string]$Id,
 [Parameter(Mandatory)][ValidatePattern('^[a-z0-9_]+$')][string]$Test,
 [Parameter(Mandatory)][string]$Python,
 [ValidateSet('make','check','')][string]$Stage=''
)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
if($root -notmatch '^[A-Za-z]:\\' -or !(Test-Path -LiteralPath "$root/tests/$Test.py" -PathType Leaf)){throw 'bad path'}
for($item=Get-Item -LiteralPath $root;$null -ne $item;$item=$item.Parent){
 if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'symlink'}
}
foreach($f in 'src','tests','lab','evidence'){
 if($f -in 'lab','evidence' -and !(Test-Path -LiteralPath "$root/$f")){[void](New-Item -ItemType Directory -Path "$root/$f")}
 $item=Get-Item -LiteralPath "$root/$f"
 if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'link'}
 if($f -in 'src','tests' -and (Get-ChildItem -LiteralPath $item.FullName -Force -Recurse -Attributes ReparsePoint)){throw 'nested link'}
}
$name=if($Stage){"$Id-$Stage"}else{$Id}
$ev=Join-Path $root "evidence/$name"
if((Test-Path -LiteralPath "$ev.log") -or (Test-Path -LiteralPath "$ev.run.json")){throw 'used run name'}
$homeDir=(New-Item -ItemType Directory -Path "$root/lab/runner-$name").FullName
$envs=@{SystemRoot=$env:SystemRoot;WINDIR=$env:WINDIR;ComSpec="$env:SystemRoot\System32\cmd.exe";PATH="$env:SystemRoot\System32;$env:SystemRoot";PATHEXT='.COM;.EXE;.BAT;.CMD';SYSTEMDRIVE=$env:SystemDrive;HOMEDRIVE=$homeDir.Substring(0,2);HOMEPATH=$homeDir.Substring(2);USERPROFILE=$homeDir;HOME=$homeDir;LANG='C.UTF-8';PYTHONNOUSERSITE='1';PYTHONDONTWRITEBYTECODE='1';PYTHONUTF8='1';APPDATA=$homeDir;LOCALAPPDATA=$homeDir;TMP=$homeDir;TEMP=$homeDir;XDG_CACHE_HOME=$homeDir;XDG_CONFIG_HOME=$homeDir;LARKSUITE_CLI_CONFIG_DIR="$homeDir\disabled";PROCESSOR_ARCHITECTURE='AMD64';NUMBER_OF_PROCESSORS='4';PROGRAMFILES=$env:ProgramFiles}
$psi=[Diagnostics.ProcessStartInfo]::new()
$psi.Environment.Clear()
foreach($k in $envs.Keys){$psi.Environment[$k]=$envs[$k]}
$psi.FileName=(Get-Item -LiteralPath $Python).FullName
$psi.WorkingDirectory=$root
$psi.UseShellExecute=$false
$psi.CreateNoWindow=$true
$psi.RedirectStandardOutput=$true
$psi.RedirectStandardError=$true
$psi.StandardOutputEncoding=$psi.StandardErrorEncoding=[Text.UTF8Encoding]::new($false)
$parameters=@('-I','-B','-X','utf8',"tests/$Test.py",$Id)
if($Stage){$parameters+=$Stage}
foreach($v in $parameters){$psi.ArgumentList.Add($v)}
$start=[datetime]::UtcNow
$p=[Diagnostics.Process]::Start($psi)
$o=$p.StandardOutput.ReadToEndAsync()
$err=$p.StandardError.ReadToEndAsync()
$p.WaitForExit()
$log=$o.Result+"`n"+$err.Result
$log|Out-File -NoClobber "$ev.log" -Encoding utf8
$p.ExitCode|Out-File -NoClobber "$ev.exit" -Encoding ascii
[ordered]@{id=$Id;pid=$p.Id;exit=$p.ExitCode;start=$start;end=[datetime]::UtcNow;dir=$root;file=$psi.FileName;args=$parameters;temp=$homeDir;data="$root/lab/$Id";env=$envs}|ConvertTo-Json -Depth 6|Out-File -NoClobber "$ev.run.json"
Write-Output "$name test pid=$($p.Id), exit=$($p.ExitCode)"
$log.Trim().Split([char]10)|Select-Object -Last 6|ForEach-Object {$_.Substring(0,[Math]::Min($_.Length,230))}
exit $p.ExitCode
