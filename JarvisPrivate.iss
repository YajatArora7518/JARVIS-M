#ifndef AppSource
  #error Supply /DAppSource with the verified PyInstaller onedir path.
#endif
[Setup]
AppId=JARVIS.Local.PrivateBeta
AppName=JARVIS Private Beta
AppVersion=0.1
DefaultDirName={localappdata}\Programs\JARVIS Private Beta
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputBaseFilename=JARVIS-Private-Setup
Compression=lzma/fast
SolidCompression=no
UninstallDisplayIcon={app}\JarvisPrivate.exe

[Files]
Source: "{#AppSource}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\JARVIS Private Beta"; Filename: "{app}\JarvisPrivate.exe"; WorkingDir: "{app}"
