$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot

py -m PyInstaller --noconfirm --clean (Join-Path $projectRoot "ISPIDE.spec")
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller terminó con un error."
}
