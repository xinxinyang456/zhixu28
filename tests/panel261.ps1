#requires -Version 7
param([Parameter(Mandatory)][ValidatePattern('^[a-z0-9-]+$')][string]$Id)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
foreach($f in $root,"$root/src","$root/src/native","$root/tests","$root/lab","$root/evidence"){
 if((Get-Item -LiteralPath $f).Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'link'}
}
$lab=(New-Item -ItemType Directory "$root/lab/$Id").FullName
$ev=(New-Item -ItemType Directory "$root/evidence/$Id").FullName
$fx=Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319'
$exe="$lab\panel-test.exe"
$paths=@{SystemRoot=$env:SystemRoot;WINDIR=$env:SystemRoot;TEMP=$lab;TMP=$lab;HOME=$lab;USERPROFILE=$lab;LOCALAPPDATA=$lab;APPDATA=$lab;PATH="$env:SystemRoot\System32;$env:SystemRoot"}
function Invoke-PanelStage([string]$stage,[string]$bin,[string[]]$params){
 $si=[Diagnostics.ProcessStartInfo]::new()
 $si.Environment.Clear()
 foreach($key in $paths.Keys){$si.Environment[$key]=$paths[$key]}
 $si.WorkingDirectory=$lab;$si.UseShellExecute=$false;$si.CreateNoWindow=$true
 $si.FileName=$bin
 foreach($param in $params){$si.ArgumentList.Add($param)}
 $si.RedirectStandardOutput=$si.RedirectStandardError=$true
 $start=[datetime]::UtcNow
 $proc=[Diagnostics.Process]::Start($si)
 $o=$proc.StandardOutput.ReadToEndAsync();$err=$proc.StandardError.ReadToEndAsync();$proc.WaitForExit()
 $t=$o.Result+[char]10+$err.Result
 $t|Out-File -NoClobber "$ev/$stage.log" -Encoding utf8
 [ordered]@{pid=$proc.Id;file=$bin;args=$params;env=$paths;dir=$lab;start=$start;end=[datetime]::UtcNow;exit=$proc.ExitCode}|ConvertTo-Json -Depth 6|Out-File -NoClobber "$ev/$stage.json"
 Write-Output "$stage pid=$($proc.Id) exit=$($proc.ExitCode)"
 Write-Output $t
 if($proc.ExitCode -ne 0){exit $proc.ExitCode}
}
$refs=@('WindowsBase','UIAutomationClient','UIAutomationTypes','PresentationCore','PresentationFramework')|ForEach-Object {"/r:$fx\WPF\$_.dll"}
$a=@('/nologo','/target:exe','/platform:x64','/optimize','/codepage:65001','/main:Zhixu.PanelScroll',"/out:$exe","/r:$fx\System.Xaml.dll")+$refs+@('/utf8output',"$root\src\native\MemberList.cs","$root\tests\MemberVirtual.cs")
Invoke-PanelStage 'compiler' "$fx/csc.exe" $a
Invoke-PanelStage 'panel' $exe @()
exit 0

