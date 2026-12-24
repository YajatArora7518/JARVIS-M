#ifndef AppSource
  #error Supply /DAppSource with the verified PyInstaller onedir path.
#endif
#ifndef AcceptanceSuffix
  #define AcceptanceSuffix ""
#endif
#ifdef VoiceRepair
  #define JarvisAppId "JARVIS.Local.VoiceRepair"
  #define JarvisAppName "JARVIS Voice Repair"
#else
  #define JarvisAppId "JARVIS.Local.PrivateBeta"
  #define JarvisAppName "JARVIS Private Beta"
#endif
[Setup]
AppId={code:InstallIdentity}
AppName={#JarvisAppName}
AppVersion=0.13.2
CloseApplications=yes
RestartApplications=no
DefaultDirName={code:InstallDirectory}
PrivilegesRequired=lowest
UsePreviousLanguage=no
DisableProgramGroupPage=yes
OutputBaseFilename=JARVIS-Private-Setup
SetupIconFile=assets\icons\jarvis.ico
Compression=lzma/fast
SolidCompression=no
UninstallDisplayIcon={app}\JarvisPrivate.exe

[Files]
Source: "{#AppSource}\*"; DestDir: "{app}"; Excludes: "\config\*"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#AppSource}\config\runtime.json"; DestDir: "{app}\config"; Flags: ignoreversion
Source: "{#AppSource}\config\search_preferences.json"; DestDir: "{app}\config"; Flags: onlyifdoesntexist

[InstallDelete]
Type: files; Name: "{userdesktop}\J.A.R.V.I.S.lnk"; Check: not IsAcceptance
Type: files; Name: "{userdesktop}\JARVIS.lnk"; Check: not IsAcceptance
Type: files; Name: "{%USERPROFILE}\Desktop\J.A.R.V.I.S.lnk"; Check: not IsAcceptance
Type: files; Name: "{%USERPROFILE}\Desktop\JARVIS.lnk"; Check: not IsAcceptance
Type: files; Name: "{%USERPROFILE}\OneDrive\Desktop\J.A.R.V.I.S.lnk"; Check: not IsAcceptance
Type: files; Name: "{%USERPROFILE}\OneDrive\Desktop\JARVIS.lnk"; Check: not IsAcceptance

[Icons]
Name: "{userprograms}\{#JarvisAppName}"; Filename: "{app}\JarvisPrivate.exe"; WorkingDir: "{app}"; Check: not IsAcceptance
Name: "{userdesktop}\{#JarvisAppName}"; Filename: "{app}\JarvisPrivate.exe"; WorkingDir: "{app}"; Check: not IsAcceptance

[Code]
function AcquireMutex(Attributes: Integer; InitialOwner: Boolean; Name: String): THandle;
  external 'CreateMutexW@kernel32.dll stdcall';

var
  DeploymentHandle: THandle;
  ExpectedBinary: String;

function CurrentBinary: String;
var FileName: String;
begin
  FileName := AddBackslash(ExpandConstant('{app}')) + 'JarvisPrivate.exe';
  Result := '';
  if FileExists(FileName) then Result := GetSHA256OfFile(FileName);
end;

function InitializeSetup: Boolean;
begin
  DeploymentHandle := AcquireMutex(0, False, 'Local\JarvisPrivateDeploy0121');
  Result := (DeploymentHandle <> 0) and (DLLGetLastError <> 183);
  if not Result then
    SuppressibleMsgBox('Another JARVIS deployment is active. Try again after it finishes.', mbError, MB_OK, IDOK);
end;

function IsAcceptance: Boolean;
begin
  Result := ExpandConstant('{param:JARVISACCEPTANCE|0}') = '1';
end;

function InstallIdentity(Param: String): String;
begin
  Result := '{#JarvisAppId}';
  if IsAcceptance then
    Result := Result + '.Acceptance{#AcceptanceSuffix}';
end;

function InstallDirectory(Param: String): String;
begin
  if IsAcceptance then
    Result := ExpandConstant('{localappdata}\JARVIS-Installer-Acceptance{#AcceptanceSuffix}')
  else
    Result := ExpandConstant('{localappdata}\Programs\{#JarvisAppName}');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  ExpectedBinary := ExpandConstant('{param:EXPECTEDSHA256|}');
  if CompareText(CurrentBinary, ExpectedBinary) <> 0 then
    Result := 'Installation changed or upgrade hash missing. Verify the current build and backup before upgrading.';
  if IsAcceptance and (CompareText(ExpandConstant('{app}'), InstallDirectory('')) <> 0) then
    Result := 'Installer acceptance requires its dedicated disposable directory.';
end;
