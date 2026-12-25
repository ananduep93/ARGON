; Inno Setup: one Setup.exe, for this user only, with no administrator rights.
#include "..\build\names.iss"

[Setup]
AppId={{8F0C1B7E-6E0E-4B7B-9C51-3B7A2E5D9A10}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\{#AppName}
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
OutputDir=..\dist
OutputBaseFilename={#AppName}-Setup-{#AppVersion}
SetupIconFile=..\build\app.ico
UninstallDisplayIcon={app}\{#AppName}.exe
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=no
WizardStyle=modern

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppName}.exe"

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "Open {#AppName}"; Flags: nowait postinstall skipifsilent
; After an update the new version opens by itself, in the tray.
Filename: "{app}\{#AppName}.exe"; Parameters: "--tray"; Flags: nowait; Check: IsUpdate

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "{#AppName}"; Flags: uninsdeletevalue dontcreatekey

[Code]
function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

{ Files can only be replaced, and the new copy can only be the one copy, when the old one has closed. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Tries, Code: Integer;
begin
  Result := '';
  Tries := 0;
  while CheckForMutexes('{#AppName}-running') and (Tries < 100) do
  begin
    { The app closes itself for an update. After 5 seconds, or when this is no update, close it. }
    if (Tries = 50) or ((Tries = 0) and not IsUpdate) then
      Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM "{#AppName}.exe"', '', SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(100);
    Tries := Tries + 1;
  end;
  if CheckForMutexes('{#AppName}-running') then
    Result := '{#AppName} is still open. Right-click its icon near the clock, choose Quit, and try again.';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Code: Integer;
begin
  if Step = usUninstall then
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM "{#AppName}.exe"', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;
