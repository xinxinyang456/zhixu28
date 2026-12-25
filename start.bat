@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Zhixu 28 - Community Console
pushd "%~dp0" || exit /b 2
set "ZX_CHECK="
if /I "%~1"=="--check" set "ZX_CHECK=1"
set "PSAPP=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PSAPP%" (
 echo Windows PowerShell not found. Open the main EXE manually.
 goto failed
)
echo [1/3] Checking Windows, local storage and bundled runtime...
"%PSAPP%" -NoProfile -NoLogo -NonInteractive -Command "$ErrorActionPreference='Stop';try{if(-not [Environment]::Is64BitOperatingSystem){throw 'Windows x64 is required.'};if(!$env:LOCALAPPDATA -or !$env:TEMP){throw 'Missing Windows profile.'};$dir=(Get-Location).Path;if($dir.StartsWith('\\')){throw 'Extract to a local folder.'};$manifest=Get-Content -LiteralPath '.\SHA256.json' -Encoding UTF8 -Raw | ConvertFrom-Json;$files=@($manifest.psobject.Properties | Where-Object {$_.Name.EndsWith('.exe')});if($files.Count -ne 2 -or !$manifest.'zhixu-read.exe'){throw 'Incomplete package.'};Write-Host '[2/3] Verifying program files...';$main=$null;foreach($f in $files){if($f.Name -notmatch '^[\p{L}\d_-]+\.exe$'){throw 'Invalid filename.'};$path=Join-Path $dir $f.Name;if((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $f.Value){throw 'File check failed. Extract the complete ZIP again.'};if($f.Name -eq (-join [char[]]@(30693,24207,31038,32676,36816,33829)) + '.exe'){$main=$path}};if(!$main){throw 'Missing main EXE.'};foreach($base in @($env:LOCALAPPDATA,$env:TEMP)){if($base.StartsWith('\\')){throw 'Local storage required.'};$probe=Join-Path $base ([IO.Path]::GetRandomFileName());$stream=[IO.FileStream]::new($probe,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None,1024,[IO.FileOptions]::DeleteOnClose);$stream.Dispose()};Write-Host '[3/3] Ready. Python and OCR are bundled.';if(!$env:ZX_CHECK){Start-Process -FilePath $main -WorkingDirectory $dir};exit 0}catch{Write-Host $_.Exception.Message;exit 1}"
if errorlevel 1 goto failed
popd
exit /b 0
:failed
echo Please extract all files to a new local folder and retry.
if not defined ZX_CHECK pause
popd
exit /b 1
