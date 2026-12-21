$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

function Resolve-ToolPath {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [string[]]$FallbackPaths = @()
    )
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }
    foreach ($candidate in $FallbackPaths) {
        if ($candidate -and (Test-Path $candidate)) {
            return $candidate
        }
    }
    return $null
}

Write-Host "==> 1/4 Compilando frontend (React/Vite)..." -ForegroundColor Cyan
$npmPath = Resolve-ToolPath -Name "npm.cmd" -FallbackPaths @(
    "C:\Program Files\nodejs\npm.cmd",
    "$env:LOCALAPPDATA\Programs\nodejs\npm.cmd"
)
if (-not $npmPath) {
    $npmPath = Resolve-ToolPath -Name "npm"
}
if (-not $npmPath) {
    throw "No se encontró npm. Instala Node.js y asegúrate de que esté en el PATH."
}
$npmDir = Split-Path -Parent $npmPath
if ($env:PATH -notlike "*$npmDir*") {
    $env:PATH = "$npmDir;$env:PATH"
}
Push-Location (Join-Path $RepoRoot "frontend")
try {
    & $npmPath run build
    if ($LASTEXITCODE -ne 0) {
        throw "Falló 'npm run build' (código $LASTEXITCODE)."
    }
}
finally {
    Pop-Location
}

Write-Host "==> 2/4 Publicando dwgconv.exe self-contained (win-x64)..." -ForegroundColor Cyan
$stagingDwgconv = Join-Path $RepoRoot "build_staging\dwgconv"
if (Test-Path $stagingDwgconv) {
    Remove-Item -Recurse -Force $stagingDwgconv
}
dotnet publish tools\dwgconv -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -o $stagingDwgconv
if ($LASTEXITCODE -ne 0) {
    throw "Falló 'dotnet publish' (código $LASTEXITCODE)."
}
if (-not (Test-Path (Join-Path $stagingDwgconv "dwgconv.exe"))) {
    throw "No se generó build_staging\dwgconv\dwgconv.exe."
}

Write-Host "==> 3/4 Empaquetando aplicación con PyInstaller (--onedir)..." -ForegroundColor Cyan
uv run pyinstaller hetmo_converter.spec --clean --noconfirm
if ($LASTEXITCODE -ne 0) {
    throw "Falló PyInstaller (código $LASTEXITCODE)."
}

Write-Host "==> 4/4 Compilando instalador con Inno Setup..." -ForegroundColor Cyan
$isccPath = Resolve-ToolPath -Name "ISCC.exe" -FallbackPaths @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
)
if (-not $isccPath) {
    throw "No se encontró ISCC.exe (Inno Setup 6). Instálalo o añádelo al PATH."
}
$issPath = Join-Path $RepoRoot "installer\hetmo_converter.iss"
& $isccPath $issPath
if ($LASTEXITCODE -ne 0) {
    throw "Falló Inno Setup (código $LASTEXITCODE)."
}

$versionMatch = Select-String -Path $issPath -Pattern '^\s*#define\s+MyAppVersion\s+"([^"]+)"' | Select-Object -First 1
if (-not $versionMatch) {
    throw "No se pudo leer #define MyAppVersion en $issPath."
}
$appVersion = $versionMatch.Matches[0].Groups[1].Value

$installerPath = Join-Path $RepoRoot "dist_installer\HetmoConversorCAD-Setup-$appVersion.exe"
if (-not (Test-Path $installerPath)) {
    throw "No se encontró el instalador esperado en: $installerPath"
}
$sizeMb = [math]::Round((Get-Item $installerPath).Length / 1MB, 2)
Write-Host "OK: Instalador generado en $installerPath ($sizeMb MB)" -ForegroundColor Green
