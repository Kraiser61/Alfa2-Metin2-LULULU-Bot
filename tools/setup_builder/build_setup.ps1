param(
    [string]$OutExe = "C:\Users\krais\Desktop\LULULU_Setup.exe"
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir   = Split-Path -Parent (Split-Path -Parent $ScriptDir)
$CsFile    = Join-Path $ScriptDir "LululuSetup.cs"
$IcoFile   = Join-Path $RootDir "templates\app_icon.ico"
$Csc       = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"

if (-not (Test-Path -LiteralPath $Csc)) {
    throw "csc.exe bulunamadi: $Csc"
}

# Ensure UTF-8 with BOM so Turkish characters compile accurately under csc.exe
$utf8Bom = New-Object System.Text.UTF8Encoding($true)
$srcText = [System.IO.File]::ReadAllText($CsFile, [System.Text.Encoding]::UTF8)
[System.IO.File]::WriteAllText($CsFile, $srcText, $utf8Bom)

$args = @(
    "/nologo",
    "/target:winexe",
    "/optimize+",
    "/platform:anycpu",
    "/codepage:65001",
    "/out:$OutExe",
    "/r:System.dll",
    "/r:System.Core.dll",
    "/r:System.Drawing.dll",
    "/r:System.Windows.Forms.dll",
    "/r:System.IO.Compression.dll",
    "/r:System.IO.Compression.FileSystem.dll",
    "/r:System.Web.Extensions.dll",
    "/r:Microsoft.CSharp.dll"
)
if (Test-Path -LiteralPath $IcoFile) {
    $args += "/win32icon:$IcoFile"
}
$args += $CsFile

& $Csc @args
if ($LASTEXITCODE -ne 0) {
    throw "Derleme hatasi (exit $LASTEXITCODE)"
}

$kb = [math]::Round((Get-Item -LiteralPath $OutExe).Length / 1KB, 1)
Write-Host "[TAMAM] Setup olusturuldu: $OutExe ($kb KB)" -ForegroundColor Green
