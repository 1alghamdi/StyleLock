; Inno Setup script - per-user install, no admin rights needed.
#define AppVer GetEnv("STYLELOCK_VERSION")
[Setup]
AppId={{6E2B6C1A-5B7E-4B8F-9E3A-57A1E0C0B7A1}
AppName=StyleLock
AppVersion={#AppVer}
AppVerName=StyleLock {#AppVer}
AppPublisher=Ali Alghamdi
AppPublisherURL=https://github.com/1alghamdi/StyleLock
DefaultDirName={localappdata}\Programs\StyleLock
DefaultGroupName=StyleLock
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=StyleLock-Setup-{#AppVer}
SetupIconFile=..\assets\stylelock.ico
UninstallDisplayIcon={app}\StyleLock.exe
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
CloseApplications=force
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\StyleLock\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\StyleLock"; Filename: "{app}\StyleLock.exe"
Name: "{group}\Uninstall StyleLock"; Filename: "{uninstallexe}"
Name: "{userdesktop}\StyleLock"; Filename: "{app}\StyleLock.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\StyleLock.exe"; Description: "Open StyleLock"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "taskkill"; Parameters: "/f /im StyleLock.exe"; Flags: runhidden; RunOnceId: "KillApp"
Filename: "taskkill"; Parameters: "/f /im StyleLock-cli.exe"; Flags: runhidden; RunOnceId: "KillCli"
; Your projects in Documents\StyleLock are never deleted.
