param([string]$Python = "python", [string]$Work = "$env:TEMP\Isoterma-build", [string]$Dist = "$PSScriptRoot")
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $Work | Out-Null
# Some Python distributions read a certificate distrust list next to ssl.py.
# Keep the runtime's TLS verification policy intact in a one-file build.
$TlsData = @()
$PolicyFile = & $Python -c "import ssl, pathlib; print(pathlib.Path(ssl.__file__).with_name('codex-rejected-cas.pem'))"
if ($LASTEXITCODE) { throw "Не удалось определить расположение ssl.py" }
if (Test-Path -LiteralPath $PolicyFile -PathType Leaf) {
    $TlsData = @('--add-data', "$PolicyFile;.")
}
& $Python -m PyInstaller --noconfirm --clean --onefile --windowed --name Изотерма --distpath "$Dist" --workpath "$Work\build" --specpath "$Work" --add-data "$PSScriptRoot\static;static" --add-data "$PSScriptRoot\data;data" --add-data "$PSScriptRoot\1C\Изотерма.epf;1C" @TlsData --collect-all eccodes --collect-all gribapi --hidden-import _cffi_backend "$PSScriptRoot\app.py"
if ($LASTEXITCODE) { throw "Ошибка сборки" }

