#define MyAppName "敘事工坊"
#define MyAppVersion "0.1.7"
#define MyAppPublisher "ArcADVtools"
#define MyAppExeName "ArcADVtools.exe"

[Setup]
AppId={{A6CC73D3-7C9D-4A7D-8F7B-90C44410912A}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\ArcADVtools
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=installer
OutputBaseFilename=ArcADVtools-Setup-{#MyAppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "建立桌面捷徑"; GroupDescription: "其他捷徑："; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal\frontend\dist\app-static"

[Files]
Source: "release\ArcADVtools\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Figma 接收器"; Filename: "{sys}\explorer.exe"; Parameters: """{app}\Figma接收器"""
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "啟動{#MyAppName}"; Flags: nowait postinstall skipifsilent
