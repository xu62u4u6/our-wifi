# 「我們的」WiFi 安裝腳本
# 用法（在專案資料夾按右鍵 → 用 PowerShell 執行，或）：
#   powershell -ExecutionPolicy Bypass -File install.ps1
#
# 使用有簽章的 uv 與 python.org 官方 Python，可在 Smart App Control 開啟時安裝。

$ErrorActionPreference = 'Stop'
$proj = $PSScriptRoot
Write-Host "安裝 「我們的」WiFi 到 $proj" -ForegroundColor Cyan

# 1. 確認 uv（已簽章）
$uv = Join-Path $env:USERPROFILE '.local\bin\uv.exe'
if (-not (Test-Path $uv)) {
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        $uv = (Get-Command uv).Source
    } else {
        Write-Host "安裝 uv ..." -ForegroundColor Yellow
        Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
        $uv = Join-Path $env:USERPROFILE '.local\bin\uv.exe'
    }
}
Write-Host "uv: $uv"

# 2. 確認 python.org 官方 Python 3.12（已簽章；uv 下載的版本會被 Smart App Control 擋）
$hasPy = $false
try { & py -3.12 --version *> $null; if ($LASTEXITCODE -eq 0) { $hasPy = $true } } catch {}
if (-not $hasPy) {
    Write-Host "安裝 Python 3.12 ..." -ForegroundColor Yellow
    winget install --id Python.Python.3.12 -e --scope user --silent `
        --accept-package-agreements --accept-source-agreements
}

# 3. 安裝相依套件（建立 .venv）
Write-Host "安裝相依套件 ..." -ForegroundColor Yellow
& $uv sync --project $proj
if ($LASTEXITCODE -ne 0) { throw "uv sync 失敗" }

# 4. 啟動
$pythonw = Join-Path $proj '.venv\Scripts\pythonw.exe'
Start-Process -FilePath $pythonw -ArgumentList '-m', 'our_wifi' -WorkingDirectory $proj

Write-Host ""
Write-Host "完成。右下角系統匣會出現圖示。" -ForegroundColor Green
Write-Host "第一次啟動會開啟設定視窗，加入熱點並指定自己的熱點，按「儲存並套用」。" -ForegroundColor Green
Write-Host "要開機自動啟動，在選單勾選「開機自動啟動」。" -ForegroundColor Green
