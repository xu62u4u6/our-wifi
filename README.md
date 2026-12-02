# 「我們的」WiFi

<img src="docs/icon-preview.png" width="96" alt="「我們的」WiFi 圖示">

Windows 系統匣工具，定期偵測已登記的 WiFi 熱點，點選即可切換。

## 安裝

到 [Releases](https://github.com/xu62u4u6/our-wifi/releases/latest) 下載：

- **安裝版**：執行 `our-wifi-setup.exe`。
- **免安裝版**：完整解壓縮 `our-wifi-windows.zip`，雙擊 `start.cmd`。啟用開機自啟後，請保留資料夾位置。

兩種版本均不需另外安裝 Python。Setup 尚未簽章，可能受到 Windows 安全原則限制。

首次啟動會開啟設定視窗；之後可右鍵系統匣圖示 → **設定…**。

## 新增熱點

1. 按 **新增熱點**，填入顯示名稱和完整的熱點名稱（SSID）。
2. Windows 已儲存過的網路可留白密碼；新網路可填密碼，或先使用 Windows WiFi 選單連線一次。
3. 自己的那筆勾選 **這是我的熱點**，也可以在清單選取後按 **設為我的熱點**。
4. 加入其他熱點，用 **上移／下移** 調整顯示順序。
5. 按 **儲存並套用**，系統匣清單會立即更新。

要連線時，右鍵圖示點選熱點；按 **切回我的熱點** 可連回自己指定的網路。未偵測到的熱點也可嘗試連線。

手動填寫的密碼保存在本機設定檔，請勿分享此檔案。

## 本地與遠端

每天首次詢問工作模式，預設本地，也可從系統匣更改。

- **本地**：未連自己的熱點時，每天最多提醒一次。
- **遠端**：不提醒。

## 分享熱點清單

設定視窗按 **匯出共用清單…**，將 JSON 檔交給其他使用者。對方按 **匯入共用清單…**，再指定自己的熱點並儲存。

匯出預設勾選 **包含密碼**，可帶入手動填寫或 Windows 已儲存的熱點密碼；讀取不到時，請先在熱點設定補填。含密碼的檔案請只交給要共用的人。

取消勾選可只匯出名稱和 SSID。匯入會取代清單並套用附帶的密碼，保留接收端自己的熱點標記。

## 移除

安裝版使用開始選單中的移除程式。原始碼安裝版執行 `uninstall.ps1`。設定與日誌保留在 `%APPDATA%\our-wifi`。

## 開發

使用 python.org Python 3.12 與 uv：

```powershell
git clone https://github.com/xu62u4u6/our-wifi.git
cd our-wifi
uv sync
uv run pytest
.venv\Scripts\pythonw.exe -m our_wifi
```

設定檔為 `%APPDATA%\our-wifi\config.toml`，日誌為同資料夾的 `our-wifi.log`。Windows 可能需要開啟位置服務才能掃描 WiFi。

安裝 Inno Setup 6 後執行：

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

產物位於 `packaging\Output`：安裝檔、免安裝 ZIP 與 `SHA256SUMS.txt`。
