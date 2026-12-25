#requires -Version 7
param([switch]$Package)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$id="startup-"+[Guid]::NewGuid().ToString("N").Substring(0,9)
$homeDir=Join-Path $root "lab/$id"
$ev=Join-Path $root "evidence/$id"
foreach($p in $root,"$root/lab","$root/evidence","$root/dist"){
 if((Test-Path -LiteralPath $p) -and ((Get-Item -LiteralPath $p).Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'linked root'}
}
[void][IO.Directory]::CreateDirectory($ev)
[void][IO.Directory]::CreateDirectory("$homeDir/temp")
[void][IO.Directory]::CreateDirectory("$homeDir/local")
Write-Output $ev
function Test-ZhixuStartup($dir,$expected,$name){
 $psi=[Diagnostics.ProcessStartInfo]::new()
 $psi.FileName="$env:SystemRoot\System32\cmd.exe"
 $psi.Arguments='/d /c start.bat --check'
 $psi.WorkingDirectory=$dir
 $psi.UseShellExecute=$false
 $psi.CreateNoWindow=$true
 $psi.Environment.Clear()
 $e=@{SystemRoot=$env:SystemRoot;WINDIR=$env:WINDIR;ComSpec=$psi.FileName;PATH="$env:SystemRoot\System32;$env:SystemRoot";PATHEXT='.COM;.EXE;.BAT;.CMD';SYSTEMDRIVE=$env:SystemDrive;HOMEDRIVE=$homeDir.Substring(0,2);HOMEPATH=$homeDir.Substring(2);USERPROFILE=$homeDir;HOME=$homeDir;APPDATA=$homeDir;LOCALAPPDATA="$homeDir/local";TEMP="$homeDir/temp";TMP="$homeDir/temp";PROCESSOR_ARCHITECTURE='AMD64';PSModulePath="$env:SystemRoot\System32\WindowsPowerShell\v1.0\Modules"}
 foreach($k in $e.Keys){$psi.Environment[$k]=$e[$k]}
 $psi.RedirectStandardOutput=$psi.RedirectStandardError=$true
 $p=[Diagnostics.Process]::Start($psi)
 $out=$p.StandardOutput.ReadToEndAsync();$err=$p.StandardError.ReadToEndAsync();$p.WaitForExit()
 $record=[ordered]@{test=$name;pid=$p.Id;command=$psi.Arguments;directory=$dir;paths=$e;exit=$p.ExitCode;expected=$expected;log=$out.Result+$err.Result}
 $record|ConvertTo-Json -Depth 6|Out-File "$ev/$name.json" -NoClobber
 Write-Output $record.log
 if($expected -ne $p.ExitCode){throw "exit $($p.ExitCode) expected $expected"}
}
if($Package){
 Test-ZhixuStartup "$root/dist" 0 'unpacked'
}else{
 $d=Join-Path $homeDir '模拟启动 (1)'
 [void][IO.Directory]::CreateDirectory($d)
 Copy-Item -LiteralPath "$root/start.bat" -Destination $d
 $manifest=[ordered]@{}
 foreach($n in '知序社群运营.exe','zhixu-read.exe'){
   [IO.File]::WriteAllText("$d/$n",'fixture')
   $manifest[$n]=(Get-FileHash -LiteralPath "$d/$n").Hash
 }
 $manifest|ConvertTo-Json|Out-File "$d/SHA256.json" -Encoding utf8
 Test-ZhixuStartup $d 0 'intact'
 [IO.File]::AppendAllText("$d/zhixu-read.exe",'mismatch')
 Test-ZhixuStartup $d 1 'mismatch'
}
