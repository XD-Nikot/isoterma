param([string]$Python = "python", [string]$Work = "$env:TEMP\Isoterma-build")
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $Work | Out-Null
& $Python -m PyInstaller --noconfirm --clean --onefile --windowed --name Изотерма --distpath "$PSScriptRoot" --workpath "$Work\build" --specpath "$Work" --add-data "$PSScriptRoot\static;static" --add-data "$PSScriptRoot\data;data" --collect-all eccodes --collect-all gribapi --hidden-import _cffi_backend "$PSScriptRoot\app.py"
if ($LASTEXITCODE) { throw "Ошибка сборки" }

