# 「我們的」WiFi 移除腳本
#   powershell -ExecutionPolicy Bypass -File uninstall.ps1
# 停止程式、移除開機自動啟動、刪除 .venv。設定檔與日誌（%APPDATA%\our-wifi）保留。

$ErrorActionPreference = 'Stop'
$proj = $PSScriptRoot

# 停止執行中的程式
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -match 'our_wifi' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

# 移除開機自動啟動
$runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
if (Get-ItemProperty -Path $runKey -Name 'OurWiFi' -ErrorAction SilentlyContinue) {
    Remove-ItemProperty -Path $runKey -Name 'OurWiFi'
}

# 刪除虛擬環境
$venv = Join-Path $proj '.venv'
if (Test-Path $venv) { Remove-Item -Recurse -Force $venv }

Write-Host "已移除。設定檔與日誌保留在 $env:APPDATA\our-wifi" -ForegroundColor Green
