# TGetter installer for Windows.
#
# 1. Downloads uv (a fixed version, checked against its SHA-256) into .tools\uv.
# 2. uv installs Python and exactly the package versions locked in uv.lock (hashes checked)
#    into this folder: Python in .tools\python, packages in .venv. Nothing is installed system-wide
#    and nothing needs admin rights, so the folder stays portable.
# run.bat calls this automatically on the first start. Running it again repairs the installation.

$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot

$UvVersion = '0.13.8'
$UvSha256 = @{
    'x86_64'  = '529e78a9cec6cd7e3e014f7ecd8bda0c113969d4ed0f2efeedb85c30943325b8'
    'aarch64' = '59e6d919bed1f72035e622a7c930058f08a8931c4c78ceaf9f56e7fb74dd2c48'
}

$Tools = Join-Path $PSScriptRoot '.tools'
$UvDir = Join-Path $Tools 'uv'
$Uv = Join-Path $UvDir 'uv.exe'

function Test-Uv {
    if (-not (Test-Path $Uv)) { return $false }
    try { return ((& $Uv --version) -match [regex]::Escape($UvVersion)) } catch { return $false }
}

if (-not (Test-Uv)) {
    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'aarch64' } else { 'x86_64' }
    $name = "uv-$arch-pc-windows-msvc.zip"
    $url = "https://github.com/astral-sh/uv/releases/download/$UvVersion/$name"
    $zip = Join-Path $Tools $name
    New-Item -ItemType Directory -Force -Path $Tools | Out-Null
    Write-Host "Downloading uv $UvVersion ($name)..."
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    $hash = (Get-FileHash -Algorithm SHA256 $zip).Hash.ToLower()
    if ($hash -ne $UvSha256[$arch]) {
        Remove-Item $zip -Force
        Write-Host "The downloaded uv does not match its expected SHA-256 and was deleted." -ForegroundColor Red
        exit 1
    }
    if (Test-Path $UvDir) { Remove-Item $UvDir -Recurse -Force }
    Expand-Archive -Path $zip -DestinationPath $UvDir -Force
    Remove-Item $zip -Force
    Write-Host "uv $UvVersion installed in .tools\uv (SHA-256 checked)."
}

# Everything uv downloads stays in this folder.
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Tools 'python'
$env:UV_CACHE_DIR = Join-Path $Tools 'cache'
$env:UV_PROJECT_ENVIRONMENT = Join-Path $PSScriptRoot '.venv'
$env:UV_PYTHON_PREFERENCE = 'only-managed'
Remove-Item Env:VIRTUAL_ENV -ErrorAction SilentlyContinue

Write-Host 'Installing Python and the locked packages (uv sync --frozen)...'
& $Uv sync --frozen --no-install-project
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Installing the packages failed (see above). Check the internet connection and run install.bat again.' -ForegroundColor Red
    exit 1
}
Write-Host ''
Write-Host 'Done. Start the app with run.bat.' -ForegroundColor Green
