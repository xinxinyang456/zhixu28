# Use on Windows x64 in a Python 3.14 environment with requirements.txt and @larksuite/cli 1.0.83.
param(
    [string]$Python = 'python',
    [string]$CLI = "$env:APPDATA\npm\node_modules\@larksuite\cli\bin\lark-cli.exe"
)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONNOUSERSITE='1'
$src=Join-Path $PSScriptRoot 'src'
$dist=Join-Path $PSScriptRoot 'dist'
$work=Join-Path $PSScriptRoot '.build'
if (!(Test-Path -LiteralPath $CLI -PathType Leaf)) { throw 'Missing Lark CLI binary. Set -CLI to the installed lark-cli.exe.' }
$ocr=& $Python -c "import importlib.util,pathlib;print(pathlib.Path(importlib.util.find_spec('rapidocr_onnxruntime').origin).parent)"
if ($LASTEXITCODE -ne 0) {throw 'Install dependencies from requirements.txt first.'}
& "$PSScriptRoot\build-reader.ps1"
$common=@('--onefile','--noupx','--noconfirm','--specpath',$work,'--distpath',$dist,'--workpath',"$work\temp")
$options=@('--windowed','--name','知序社群运营','--paths',$src,'--paths',$ocr,
    '--add-data',"$src/collector/models;collector/models",'--add-data',"$src/assets;assets",'--add-data',"$src/skills;skills",'--add-data',"$src/Lark-CLI-LICENSE.txt;vendor",'--add-binary',"$CLI;vendor",
    '--add-data',"$work\native\zx-members.exe;vendor",
    '--hidden-import','zstandard.backend_c','--collect-all','rapidfuzz','--collect-all','rapidocr_onnxruntime',
    '--collect-binaries','onnxruntime','--hidden-import','ch_ppocr_v3_det','--hidden-import','ch_ppocr_v3_rec',
    '--icon',"$src/archive.ico","$src/main.py")
& $Python -m PyInstaller @common @options
if ($LASTEXITCODE -ne 0) {throw 'Main app build failed.'}
& $Python -m PyInstaller @common --console --name zhixu-read "$src/reader.py"
if ($LASTEXITCODE -ne 0) {throw 'Reader build failed.'}
Copy-Item -LiteralPath "$PSScriptRoot\组件许可.txt","$PSScriptRoot\开始使用.txt","$PSScriptRoot\助手接口.md","$PSScriptRoot\微信使用说明.txt","$PSScriptRoot\实时群助手.txt","$PSScriptRoot\Collector来源.txt","$PSScriptRoot\start.bat","$PSScriptRoot\群成员模板.csv" -Destination $dist
$files=[ordered]@{}
foreach($f in Get-ChildItem -LiteralPath $dist -File){$files[$f.Name]=(Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLowerInvariant()}
[IO.File]::WriteAllText("$dist\SHA256.json",($files | ConvertTo-Json),[Text.UTF8Encoding]::new($false))
