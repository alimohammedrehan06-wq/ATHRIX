; Inno Setup installer for ATHRIX (built on Windows by GitHub Actions)
#define MyAppName "ATHRIX"
#define MyAppVersion "2.0.0"
[Setup]
AppId={{8F3A2C41-6B7D-4E1A-9C2F-PROJECTK0001}
AppName={#MyAppName} {#MyAppVersion}
AppVersion={#MyAppVersion}
AppPublisher=ATHRIX Team
DefaultDirName={localappdata}\Programs\ATHRIX
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\release
OutputBaseFilename=ATHRIX-Setup
Compression=lzma2
SolidCompression=yes
SetupIconFile=athrix.ico
UninstallDisplayIcon={app}\ATHRIX.exe
[Files]
Source: "..\dist-desktop\ATHRIX\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
CloseApplications=yes
RestartApplications=no
[Icons]
Name: "{autodesktop}\ATHRIX {#MyAppVersion}"; Filename: "{app}\ATHRIX.exe"; IconFilename: "{app}\ATHRIX.exe"
Name: "{autoprograms}\ATHRIX {#MyAppVersion}"; Filename: "{app}\ATHRIX.exe"
[Run]
Filename: "{app}\ATHRIX.exe"; Description: "Launch ATHRIX"; Flags: nowait postinstall skipifsilent
; User data in %LOCALAPPDATA%\ATHRIX is intentionally NOT deleted on uninstall.
; ATHRIX 2.0.0: data/settings + pre-upgrade backups in %LOCALAPPDATA%\ATHRIX survive uninstall.
