; The installer for Windows, made with Inno Setup. build.py fills in Version, From and To.
[Setup]
AppId={{6E0B6C0E-4B0E-4B53-9C4F-5A0C7B7E1D11}
AppName=Jarvis
AppVersion={#Version}
AppPublisher=Jarvis, open source
AppPublisherURL=https://github.com/nareshconda/jarvis
DefaultDirName={autopf}\Jarvis
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#To}
OutputBaseFilename=Jarvis-windows-setup
UninstallDisplayIcon={app}\Jarvis.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Files]
Source: "{#From}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Jarvis"; Filename: "{app}\Jarvis.exe"; Parameters: "--home"
Name: "{autoprograms}\Jarvis Voice"; Filename: "{app}\Jarvis.exe"; Parameters: "--toggle"; HotKey: ctrl+alt+j; Comment: "Talk to Jarvis in a small window"

[Run]
Filename: "{app}\Jarvis.exe"; Description: "Open Jarvis"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\Jarvis.exe"; Parameters: "--quit"; RunOnceId: "QuitJarvis"; Flags: skipifdoesntexist

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "jarvis-desk"; ValueType: none; Flags: uninsdeletevalue dontcreatekey
