; 「我們的」WiFi 安裝檔（Inno Setup）
; 編譯：ISCC.exe packaging\our-wifi.iss → packaging\Output\our-wifi-setup.exe
; Setup.exe is unsigned; the bundled official Python retains its signature.

#define AppName "「我們的」WiFi"
#define AppVersion "0.3.0"
#define ExeName "Runtime\pythonw.exe"

[Setup]
AppId={{B7E6B6F2-3A1E-4E2A-9C3D-0F6A1E2B3C4D}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Our WiFi
DefaultDirName={localappdata}\Programs\OurWiFi
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=Output
OutputBaseFilename=our-wifi-setup
SetupIconFile=our-wifi.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\our-wifi.ico
; Inno Setup 未附繁中語言檔，精靈介面用預設英文；自訂字串仍為中文。

[Tasks]
Name: "autostart"; Description: "開機時自動啟動"; GroupDescription: "額外選項："

[Files]
Source: "runtime\*"; DestDir: "{app}\Runtime"; Excludes: "*.pyc,*.pyo,__pycache__\*"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "our-wifi.ico"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
Type: files; Name: "{app}\our-wifi.exe"
Type: files; Name: "{userprograms}\我們的WiFi\我們的WiFi.lnk"
Type: files; Name: "{userprograms}\我們的WiFi\移除 我們的WiFi.lnk"
Type: dirifempty; Name: "{userprograms}\我們的WiFi"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#ExeName}"; Parameters: "-m our_wifi"; WorkingDir: "{app}"; IconFilename: "{app}\our-wifi.ico"
Name: "{group}\移除 {#AppName}"; Filename: "{uninstallexe}"

[Registry]
; 與 app 內「開機自動啟動」用同一個鍵值，兩邊一致
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
    ValueType: string; ValueName: "OurWiFi"; ValueData: """{app}\{#ExeName}"" -m our_wifi"; \
    Check: ShouldEnableAutostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#ExeName}"; Parameters: "-m our_wifi"; WorkingDir: "{app}"; Description: "立即啟動 {#AppName}"; Flags: nowait postinstall skipifsilent

[Code]
function ShouldEnableAutostart: Boolean;
var
  ExistingCommand: String;
begin
  Result := WizardIsTaskSelected('autostart');
  if not Result then
    if RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run',
      'OurWiFi', ExistingCommand) then
      Result := CompareText(ExistingCommand,
        '"' + ExpandConstant('{app}\our-wifi.exe') + '"') = 0;
end;
