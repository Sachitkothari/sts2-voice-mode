; Builds dist\JarvisSetup.exe from dist\Jarvis.  iscc /DAppVersion=1.0.0 packaging\installer.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
[Setup]
AppId={{6B0E6C0E-3C5B-4E57-9A55-5A2D0A7E51C2}
AppName=Jarvis for Slay the Spire 2
AppVersion={#AppVersion}
AppPublisher=sts2-voice-mode
AppPublisherURL=https://github.com/Sachitkothari/sts2-voice-mode
; Installs for the current user only, so no administrator password is needed.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\JarvisSTS2
DisableDirPage=yes
DisableProgramGroupPage=yes
DefaultGroupName=Jarvis for Slay the Spire 2
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
AppMutex=JarvisSTS2
OutputDir=..\dist
OutputBaseFilename=JarvisSetup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\Jarvis.exe

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Jarvis\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autodesktop}\Jarvis (Slay the Spire 2)"; Filename: "{app}\Jarvis.exe"
Name: "{group}\Jarvis (Slay the Spire 2)"; Filename: "{app}\Jarvis.exe"
Name: "{group}\Redo microphone setup"; Filename: "{app}\Jarvis.exe"; Parameters: "--calibrate"
Name: "{group}\Copy my normal progress to the modded game"; Filename: "{app}\Jarvis.exe"; Parameters: "--copy-progress"
Name: "{group}\Settings file"; Filename: "{win}\notepad.exe"; Parameters: """{localappdata}\JarvisSTS2\config.json"""
Name: "{group}\Uninstall Jarvis"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\Jarvis.exe"; Description: "Start Jarvis now"; Flags: postinstall nowait skipifsilent

[UninstallRun]
Filename: "{app}\Jarvis.exe"; Parameters: "--remove-mod"; Flags: runhidden; RunOnceId: "RemoveMod"
