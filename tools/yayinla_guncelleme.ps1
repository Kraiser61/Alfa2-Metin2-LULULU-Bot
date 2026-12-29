param(
    [Parameter(Mandatory = $true)]
    [string]$Version,
    [string]$Notes = "Uygulama iyileştirmeleri ve performans geliştirmeleri yapıldı.",
    [switch]$DepsChanged,
    [string]$Repo = "Kraiser61/Alfa2-Metin2-LULULU-Bot",
    [string]$OutDir = "C:\Users\krais\Desktop\lululu_release",
    [switch]$Publish
)

$ErrorActionPreference = "Stop"

function Get-Sha256Hex([string]$FilePath) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $fs = [System.IO.File]::OpenRead($FilePath)
    try {
        $bytes = $sha.ComputeHash($fs)
        return ([System.BitConverter]::ToString($bytes) -replace '-', '').ToUpperInvariant()
    } finally {
        $fs.Dispose()
        $sha.Dispose()
    }
}

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir   = Split-Path -Parent $ScriptDir

$cleanVer = ($Version -replace '^[vV]', '').Trim()
try { [void][version]$cleanVer } catch { throw "Gecersiz surum numarasi: $Version (ornek: 4.1.0)" }

$stageDir = Join-Path ([System.IO.Path]::GetTempPath()) ("lululu_pack_" + [guid]::NewGuid().ToString("N"))
$zipName  = "lululu_patch_v$cleanVer.zip"
$zipOut   = Join-Path $OutDir $zipName
$verOut   = Join-Path $OutDir "version.json"

$IncludeItems = @(
    "main.py",
    "src",
    "tools",
    "templates",
    "BASLAT.bat",
    "LULULU_Kaldir.exe"
)

try {
    New-Item -ItemType Directory -Path $stageDir -Force | Out-Null
    New-Item -ItemType Directory -Path $OutDir -Force | Out-Null

    foreach ($item in $IncludeItems) {
        $src = Join-Path $RootDir $item
        if (-not (Test-Path -LiteralPath $src)) { continue }
        $dst = Join-Path $stageDir $item
        if (Test-Path -LiteralPath $src -PathType Container) {
            & robocopy.exe $src $dst /E /XD "__pycache__" "setup_builder" /XF "yayinla_guncelleme.ps1" /NFL /NDL /NJH /NJS /NC /NS | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "Kopyalama hatasi: $item" }
        } else {
            Copy-Item -LiteralPath $src -Destination $dst -Force
        }
    }

    # Also mirror LULULU_Kaldir.exe inside tools/ so <=v4.0.2 clients receive it on upgrade
    $kaldirSrc = Join-Path $RootDir "LULULU_Kaldir.exe"
    $stageToolsDir = Join-Path $stageDir "tools"
    if ((Test-Path -LiteralPath $kaldirSrc) -and (Test-Path -LiteralPath $stageToolsDir)) {
        Copy-Item -LiteralPath $kaldirSrc -Destination (Join-Path $stageToolsDir "LULULU_Kaldir.exe") -Force
    }

    # Write manifest inside zip (without self-referential sha256) and update local version.json
    $manifestObj = [ordered]@{
        version      = $cleanVer
        repo         = $Repo
        version_url  = "https://github.com/$Repo/releases/latest/download/version.json"
        zip_url      = "https://github.com/$Repo/releases/download/v$cleanVer/$zipName"
        sha256       = ""
        deps_changed = [bool]$DepsChanged
        notes        = $Notes
    }

    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $stageManifestJson = $manifestObj | ConvertTo-Json -Depth 4
    [System.IO.File]::WriteAllText((Join-Path $stageDir "version.json"), $stageManifestJson, $utf8NoBom)

    if (Test-Path -LiteralPath $zipOut) { Remove-Item -LiteralPath $zipOut -Force }
    Compress-Archive -Path (Join-Path $stageDir "*") -DestinationPath $zipOut -Force

    $hash = Get-Sha256Hex $zipOut
    $manifestObj.sha256 = $hash
    $finalManifestJson = $manifestObj | ConvertTo-Json -Depth 4

    [System.IO.File]::WriteAllText($verOut, $finalManifestJson, $utf8NoBom)
    [System.IO.File]::WriteAllText((Join-Path $RootDir "version.json"), $finalManifestJson, $utf8NoBom)

    $kb = [math]::Round((Get-Item -LiteralPath $zipOut).Length / 1KB, 1)
    Write-Host "[TAMAM] Yama hazir: $zipOut ($kb KB)" -ForegroundColor Green
    Write-Host "[TAMAM] Manifest  : $verOut" -ForegroundColor Green
    Write-Host "        SHA-256   : $hash" -ForegroundColor Cyan

    if ($Publish) {
        $tag = "v$cleanVer"
        $relNotes = if ([string]::IsNullOrWhiteSpace($Notes)) { "Uygulama iyileştirmeleri ve performans geliştirmeleri yapıldı." } else { $Notes }
        Write-Host "[BILGI] GitHub Release yayinlaniyor: $Repo ($tag)..." -ForegroundColor Cyan
        & gh release create $tag $zipOut $verOut --repo $Repo --title "LULULU $tag" --notes $relNotes --latest
        if ($LASTEXITCODE -ne 0) { throw "gh release create basarisiz oldu (exit $LASTEXITCODE)" }
        Write-Host "[TAMAM] Yayinlandi: https://github.com/$Repo/releases/tag/$tag" -ForegroundColor Green
    } else {
        Write-Host ""
        Write-Host "Yayinlamak icin:" -ForegroundColor Yellow
        Write-Host "  gh release create v$cleanVer `"$zipOut`" `"$verOut`" --repo $Repo --title `"LULULU v$cleanVer`" --latest"
    }
} finally {
    if (Test-Path -LiteralPath $stageDir) {
        Remove-Item -LiteralPath $stageDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
