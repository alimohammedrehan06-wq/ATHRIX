; Inno Setup installer for PROJECT-K (built on Windows by GitHub Actions)
#define MyAppName "PROJECT-K"
#define MyAppVersion "1.3.0"
[Setup]
AppId={{8F3A2C41-6B7D-4E1A-9C2F-PROJECTK0001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=PROJECT-K Team
DefaultDirName={localappdata}\Programs\PROJECT-K
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\release
OutputBaseFilename=PROJECT-K-Setup
Compression=lzma2
SolidCompression=yes
SetupIconFile=project-k.ico
UninstallDisplayIcon={app}\PROJECT-K.exe
[Files]
Source: "..\dist-desktop\PROJECT-K\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{autodesktop}\PROJECT-K"; Filename: "{app}\PROJECT-K.exe"; IconFilename: "{app}\PROJECT-K.exe"
Name: "{autoprograms}\PROJECT-K"; Filename: "{app}\PROJECT-K.exe"
[Run]
Filename: "{app}\PROJECT-K.exe"; Description: "Launch PROJECT-K"; Flags: nowait postinstall skipifsilent
; User data in %LOCALAPPDATA%\PROJECT-K is intentionally NOT deleted on uninstall.
