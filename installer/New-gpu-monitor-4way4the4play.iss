; Per-user installer. Source: https://jrsoftware.org/ishelp/topic_setup_privilegesrequired.htm
#ifndef MyAppVersion
  #define MyAppVersion "0.8.0"
#endif
[Setup]
AppId={{C61F3A9C-E33F-4EEC-948F-ED08EAB114E8}
AppName=New-gpu-monitor-4way4the4play
AppVersion={#MyAppVersion}
MinVersion=10.0
AppPublisher=walladanger
AppPublisherURL=https://github.com/walladanger/New-gpu-monitor-4way4the4play
DefaultDirName={localappdata}\Programs\New-gpu-monitor-4way4the4play
DefaultGroupName=New-gpu-monitor-4way4the4play
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=New-gpu-monitor-4way4the4play-{#MyAppVersion}-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\New-gpu-monitor-4way4the4play.exe
CloseApplications=yes
RestartApplications=no
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked
[Files]
Source: "..\dist\New-gpu-monitor-4way4the4play\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[InstallDelete]
Type: files; Name: "{app}\GPU-Live-Graphs.exe"
Type: files; Name: "{userprograms}\GPU Live Graphs\GPU Live Graphs.lnk"
Type: files; Name: "{autodesktop}\GPU Live Graphs.lnk"
[Icons]
Name: "{group}\New-gpu-monitor-4way4the4play"; Filename: "{app}\New-gpu-monitor-4way4the4play.exe"
Name: "{autodesktop}\New-gpu-monitor-4way4the4play"; Filename: "{app}\New-gpu-monitor-4way4the4play.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\New-gpu-monitor-4way4the4play.exe"; Description: "Launch New-gpu-monitor-4way4the4play"; Flags: nowait postinstall skipifsilent
; User history/preferences/exports are intentionally outside {app} and retained.
