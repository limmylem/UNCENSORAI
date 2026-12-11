; Inno Setup script for "Local-AI-Windows-Setup.exe". Built by win/build_win.ps1 (on GitHub's Windows computers).
; Installs for the current user only (no administrator password needed).
#ifndef AppVersion
  #define AppVersion "0"
#endif

[Setup]
AppId={{C36D9237-B5DE-4E82-B19D-519A6C3B65FE}
AppName=Local AI
AppVersion={#AppVersion}
AppVerName=Local AI (version {#AppVersion})
AppPublisher=Local AI
DefaultDirName={localappdata}\Programs\Local AI
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Local-AI-Windows-Setup
SetupIconFile=LocalAI.ico
UninstallDisplayIcon={app}\Local AI.exe
UninstallDisplayName=Local AI
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Tasks]
Name: "desktopicon"; Description: "Put a Local AI icon on the desktop"

[InstallDelete]
; start the app folder fresh, so files removed in newer versions don't linger
Type: filesandordirs; Name: "{app}\app"

[Files]
Source: "..\build\win\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Local AI"; Filename: "{app}\Local AI.exe"; IconFilename: "{app}\LocalAI.ico"
Name: "{autodesktop}\Local AI"; Filename: "{app}\Local AI.exe"; IconFilename: "{app}\LocalAI.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\Local AI.exe"; Description: "Open Local AI now"; Flags: nowait postinstall skipifsilent

[Messages]
FinishedLabel=Local AI is installed. The first time it opens it sets itself up (Python, the app's parts and Ollama, the free app that runs the AI): this takes a few minutes and needs the internet. After that, everything runs privately on this computer.
