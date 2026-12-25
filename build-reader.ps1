# Compile just the read-only Windows UI Automation member reader using local .NET Framework.
$ErrorActionPreference='Stop'
$fx=Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319'
$native=Join-Path $PSScriptRoot '.build\native'
[void][IO.Directory]::CreateDirectory($native)
& "$fx\csc.exe" /nologo /target:exe /platform:x64 /optimize /codepage:65001 "/out:$native\zx-members.exe" "/r:$fx\WPF\WindowsBase.dll" "/r:$fx\WPF\UIAutomationClient.dll" "/r:$fx\WPF\UIAutomationTypes.dll" "$PSScriptRoot\src\native\MemberList.cs"
if ($LASTEXITCODE -ne 0) {throw 'Member reader build failed.'}
