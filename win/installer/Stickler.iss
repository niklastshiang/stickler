; Stickler's installer for Windows 11 (SPEC.md, module `win-package`, scopes 3 and 4), made with
; Inno Setup 7.1.1 from the folder scripts/win_bundle.sh assembles:
;
;   ISCC.exe /DLayout=<folder> /DAppVersion=<n> /DOutDir=<folder> win\installer\Stickler.iss
;
; Per user without administrator rights, into %LOCALAPPDATA%\Programs\Stickler; a Start menu
; entry, a desktop icon and an entry in Settings > Apps. Its texts beyond Inno's own come from
; po/ through scripts/winstrings.py (Messages.iss).
;
; The app is framework-dependent on the Windows App SDK (SPEC.md, `win-package`, Task 336): the
; installer does not ship Microsoft's Windows App Runtime but fetches it when the PC lacks it
; (the [Code] section, "The Windows App Runtime"). The uninstaller leaves it: other apps share it.
#ifndef Layout
  #error Pass /DLayout=<the folder scripts/win_bundle.sh made>
#endif
#ifndef AppVersion
  #error Pass /DAppVersion=<the release number>
#endif
#ifndef OutDir
  #define OutDir "."
#endif
; a Windows file version has four numeric parts: 21 is 21.0.0.0, 22.1 is 22.1.0.0
#if Pos(".", AppVersion) > 0
  #define FileVersion AppVersion + ".0.0"
#else
  #define FileVersion AppVersion + ".0.0.0"
#endif

[Setup]
; not the spike's: the throwaway installer of win-spike had an id of its own
AppId={{1307FF50-F481-4FF5-90FB-892B9A297AC6}
AppName=Stickler
AppVersion={#AppVersion}
AppVerName=Stickler {#AppVersion}
AppPublisher=Stickler
AppPublisherURL=https://stickler.tshia.ng/
AppSupportURL=https://github.com/niklastshiang/stickler/issues
AppUpdatesURL=https://stickler.tshia.ng/#get
VersionInfoVersion={#FileVersion}
VersionInfoProductName=Stickler
; the same product version as Stickler.exe's (scripts/win_bundle.sh)
VersionInfoProductVersion={#FileVersion}
VersionInfoProductTextVersion={#FileVersion}
; per user only: never offered for all users (no administrator rights, no UAC prompt)
PrivilegesRequired=lowest
DefaultDirName={autopf}\Stickler
; Setup's guard against junctions made by a non-administrator is inherited by the app when
; "Start Stickler" launches it from a Setup that never asked for administrator rights (Inno
; Setup 7.1.1's notes: "to be addressed in a future version"); uv then cannot make its Python's
; link folder (error 448, seen in the VM on 2026-11-26: the first model download failed).
; This Setup runs as the user and writes only into the user's own folders.
RedirectionGuard=no
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=yes
; Windows 11 (build 22000 and later) on x64; Windows 10 and ARM64 stop with Stickler's message
MinVersion=10.0.22000
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
SetupArchitecture=x64
Compression=lzma2/max
SolidCompression=yes
OutputDir={#OutDir}
OutputBaseFilename=Stickler-{#AppVersion}-setup
SetupIconFile=..\Stickler\Stickler.ico
UninstallDisplayIcon={app}\Stickler.exe
UninstallDisplayName=Stickler
WizardStyle=modern dynamic
; the running app holds this mutex (win/Stickler/App.xaml.cs): Setup and the uninstaller ask
; to close it first
AppMutex=ng.tshia.Stickler
CloseApplications=yes
RestartApplications=no
; the language follows Windows' display language, without a question; the uninstaller keeps it
ShowLanguageDialog=no
LanguageDetectionMethod=uilanguage
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

#include "Messages.iss"

[InstallDelete]
; an update replaces the whole core: no file of an older release's Python stays
Type: filesandordirs; Name: "{app}\core"

[Files]
Source: "{#Layout}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Stickler"; Filename: "{app}\Stickler.exe"
Name: "{autodesktop}\Stickler"; Filename: "{app}\Stickler.exe"

[Tasks]
; SPEC.md "Check for updates": ticked; offered only on a fresh install, without settings yet
Name: "checkupdates"; Description: "{cm:CheckUpdates}"; Check: NoSettingsYet

[Run]
Filename: "{app}\Stickler.exe"; Description: "{cm:LaunchProgram,Stickler}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; the program folder: Python writes __pycache__ there, which the uninstaller would not know
Type: filesandordirs; Name: "{app}"
; WebView2's data, the program's browser cache: the running app holds it, so the core's removal
; leaves it (SPEC.md, `win-package`, scope 6); then Stickler's folder if nothing is left in it
Type: filesandordirs; Name: "{localappdata}\Stickler\WebView2"
Type: dirifempty; Name: "{localappdata}\Stickler"

[Code]
var
  RemoveEverything: Boolean;

function SettingsFile(): String;
begin
  Result := ExpandConstant('{localappdata}\Stickler\config\settings.json');
end;

{ A fresh install (no settings yet) offers "Check for updates at every start", ticked; an
  update or a reinstall keeps what the user chose in the app. }
function NoSettingsYet(): Boolean;
begin
  Result := not FileExists(SettingsFile());
end;

{ The box's answer, as the app's settings (stickler_app/settings.py): the welcome page then
  starts with it. Written only where no settings exist, so nothing the user set is lost. }
procedure CurStepChanged(CurStep: TSetupStep);
var
  Chosen: String;
begin
  if (CurStep = ssPostInstall) and NoSettingsYet() then
  begin
    if WizardIsTaskSelected('checkupdates') then
      Chosen := 'true'
    else
      Chosen := 'false';
    ForceDirectories(ExtractFileDir(SettingsFile()));
    SaveStringToFile(SettingsFile(),
      '{"check_updates": ' + Chosen + ', "updates_asked": true}', False);
  end;
end;

{ The Windows App Runtime (SPEC.md, `win-package`, Task 336). Stickler's window is a WinUI 3
  app built against the Windows App SDK 2.7.2, framework-dependent: it starts only where the
  runtime's framework package (Microsoft.WindowsAppRuntime.2, x64, version 2.7.2.0 or newer, the
  version the app asks the Bootstrapper for) and its lifetime manager (DDLM) are registered for
  the user. Where they are not, Setup downloads Microsoft's own installer, checks it, runs it
  quietly and stops with the reason if that fails. Microsoft's installer is never part of
  Stickler's. Package names and versions are those of the SDK's WindowsAppSDK-VersionInfo.json
  and of the runtime's MSIX manifests (the NuGet package Microsoft.WindowsAppSDK.Runtime 2.7.2).
  Deployment: https://learn.microsoft.com/windows/apps/windows-app-sdk/deploy-unpackaged-apps }
const
  RuntimeUrl = 'https://aka.ms/windowsappsdk/2.7/2.7.2/windowsappruntimeinstall-x64.exe';
  { Microsoft publishes none; computed twice on 2026-12-11 (125,485,368 bytes) }
  RuntimeSha256 = '868f590fb7c3d714f00de4131b2c2b7108147fe3f52e4c6cb00a343918305f4f';
  RuntimeFile = 'WindowsAppRuntimeInstall-x64.exe';
  RuntimePage = 'https://learn.microsoft.com/windows/apps/windows-app-sdk/downloads';
  PowerShellOptions = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command ';
  { Windows PowerShell takes its modules from the system's own list: a Setup started from a
    PowerShell 7 session (the release job's runner) hands down that one's list, and the
    Security module (Get-AuthenticodeSignature) could not be loaded from it }
  PowerShellModules = '$env:PSModulePath = [Environment]::GetEnvironmentVariable(''PSModulePath'', ''Machine''); ';

var
  RuntimeDownload: TDownloadWizardPage;

function PowerShell(Script: String): Boolean;
var
  Code: Integer;
  Output: String;
  Said: AnsiString;
begin
  { what the script says goes into a file, and from it into Setup's log }
  Output := ExpandConstant('{tmp}\powershell-said.txt');
  DeleteFile(Output);
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    PowerShellOptions + '"& { ' + PowerShellModules + Script + ' } *>&1 | Out-File -Encoding ascii -LiteralPath ''' + Output + '''"', '', SW_HIDE,
    ewWaitUntilTerminated, Code) then
    Code := -1;
  if not LoadStringFromFile(Output, Said) then
    Said := '';
  Log(Format('PowerShell ended with exit code %d: %s%s', [Code, Script, #13#10 + Said]));
  Result := Code = 0;
end;

{ Whether the framework package and the lifetime manager are registered for this user. Only the
  user's own registrations count (Get-AppxPackage without -AllUsers), as the app's start sees
  them; Microsoft's installer registers for all users when it runs elevated, and for the user
  when it does not. }
function RuntimeInstalled(): Boolean;
begin
  Result := PowerShell(
    '$min = [version]''2.7.2.0''; ' +
    'function Has($name) { @(Get-AppxPackage -Name $name | Where-Object { ' +
    '$_.Architecture -eq ''X64'' -and $_.Version -ge $min }).Count -gt 0 }; ' +
    'if ((Has ''Microsoft.WindowsAppRuntime.2'') -and (Has ''Microsoft.WinAppRuntime.DDLM.2.*-x6'')) ' +
    '{ exit 0 } else { exit 1 }');
end;

{ The download is Microsoft's: valid Authenticode signature, signer Microsoft Corporation }
function RuntimeSigned(Path: String): Boolean;
begin
  StringChangeEx(Path, '''', '''''', True);
  Result := PowerShell(
    '$s = Get-AuthenticodeSignature -LiteralPath ''' + Path + '''; ' +
    'Write-Output (''signature '' + $s.Status + '', signer '' + $s.SignerCertificate.Subject); ' +
    'if ($s.Status -eq ''Valid'' -and $s.SignerCertificate.Subject -match ' +
    '''(^|, )CN=Microsoft Corporation(,|$)'') { exit 0 } else { exit 1 }');
end;

function OnRuntimeProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
begin
  Result := True;
end;

procedure InitializeWizard();
begin
  RuntimeDownload := CreateDownloadPage(CustomMessage('RuntimeTitle'),
    CustomMessage('RuntimeWhy'), @OnRuntimeProgress);
  RuntimeDownload.ShowBaseNameInsteadOfUrl := True;
end;

function RuntimeFailure(Reason: String): String;
begin
  Log('The Windows App Runtime could not be installed: ' + Reason);
  Result := FmtMessage(CustomMessage('RuntimeFailed'), [Reason, RuntimePage]);
end;

{ Runs for silent installs too. A non-empty result stops Setup with that text. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Installer: String;
  Code: Integer;
begin
  Result := '';
  if RuntimeInstalled() then
  begin
    Log('The Windows App Runtime 2.7.2 or newer is registered for this user.');
    Exit;
  end;
  Log('The Windows App Runtime 2.7.2 is not registered for this user: downloading ' + RuntimeUrl);
  RuntimeDownload.Clear;
  RuntimeDownload.Add(RuntimeUrl, RuntimeFile, RuntimeSha256);
  RuntimeDownload.Show;
  try
    try
      RuntimeDownload.Download;
    except
      { a line of its own must not begin with "[": Inno reads that as a section }
      Result := RuntimeFailure(FmtMessage(
        CustomMessage('RuntimeDownloadFailed'), [GetExceptionMessage]));
      Exit;
    end;
    Installer := ExpandConstant('{tmp}') + '\' + RuntimeFile;
    if not RuntimeSigned(Installer) then
    begin
      Result := RuntimeFailure(CustomMessage('RuntimeNotSigned'));
      Exit;
    end;
    RuntimeDownload.SetText(CustomMessage('RuntimeInstalling'), '');
    RuntimeDownload.ProgressBar.Style := npbstMarquee;
    if not Exec(Installer, '--quiet', '', SW_HIDE, ewWaitUntilTerminated, Code) then
      Code := -1;
    Log(Format('Microsoft''s installer ended with exit code %d (0x%x)', [Code, Code]));
    { Not the code alone: a user without administrator rights may get 0x80070005 (the system-wide
      step was not possible) although the runtime was installed for the user }
    if (Code <> 0) and not RuntimeInstalled() then
      Result := RuntimeFailure(FmtMessage(CustomMessage('RuntimeStopped'), [IntToStr(Code)]));
  finally
    RuntimeDownload.Hide;
  end;
end;

function SetEnvironmentVariable(Name, Value: String): Boolean;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall';

{ The app's "Uninstall Stickler..." starts the uninstaller silently and then ends; a silent
  uninstall would stop at once while the app still holds its mutex, so it waits for the app
  first, at most 20 seconds. }
function InitializeUninstall(): Boolean;
var
  Waited: Integer;
begin
  Waited := 0;
  while UninstallSilent() and CheckForMutexes('ng.tshia.Stickler') and (Waited < 20000) do
  begin
    Sleep(250);
    Waited := Waited + 250;
  end;
  Result := True;
end;

{ What the core could not remove, for the reader to delete by hand, each folder on a line of its
  own. With the settings kept these are only the models' and the analyses' folders (removal.py,
  `targets`), never the folder above, which holds the settings, recent songs and corrections. }
function Still(Folder: String): String;
begin
  Result := '';
  if DirExists(ExpandConstant('{localappdata}\Stickler\') + Folder) then
    Result := #13#10 + ExpandConstant('{localappdata}\Stickler\') + Folder;
end;

function NotRemoved(): String;
begin
  if RemoveEverything then
    Result := Still('data') + Still('cache') + Still('config')
  else
    Result := Still('data\adapters') + Still('data\python') + Still('cache');
end;

{ WebView2's browser processes (msedgewebview2.exe) outlive the app for a moment and keep files of
  the folder open, so the first deletion leaves it (Inno's log: "Failed to delete directory
  (145)", release run 48851367144). Microsoft: "wait for the browser process and all child
  processes to exit before deleting the UDF". The deletion is tried again every half second for
  at most 30 seconds, until nothing is left; no process is stopped, and only this folder is
  touched, never another program's WebView2. }
procedure RemoveWebView2Folder();
var
  Folder: String;
  Tries: Integer;
begin
  Folder := ExpandConstant('{localappdata}\Stickler\WebView2');
  Tries := 0;
  while DirExists(Folder) and (Tries < 60) do
  begin
    if Tries > 0 then
      Sleep(500);
    DelTree(Folder, True, True, True);
    Tries := Tries + 1;
  end;
  if DirExists(Folder) then
    Log('WebView2''s folder is still there after 30 seconds: ' + Folder)
  else
    Log(Format('WebView2''s folder is gone (%d tries)', [Tries]));
  { Stickler's own folder, if nothing is left in it (the settings, if kept, stay) }
  RemoveDir(ExpandConstant('{localappdata}\Stickler'));
end;

{ Settings > Apps starts the uninstaller without switches. Inno asks its own question first
  (its text is Stickler's: "Uninstall Stickler? This removes Stickler, its models and the saved
  analyses..."); then comes the second one, No by default; then the installed core removes
  Stickler's folders as the app's "Uninstall Stickler..." does, before the program goes (its
  Python is part of it). A silent uninstall (/SILENT, /VERYSILENT: the app's own "Uninstall
  Stickler...", which has removed the data itself) asks nothing and removes only the program. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Code: Integer;
  Arguments: String;
begin
  { WebView2's folder goes with a silent uninstall as with the other (it holds no data of the
    user's), once the browser processes that held it have ended }
  if CurUninstallStep = usPostUninstall then
    RemoveWebView2Folder();
  if UninstallSilent() then
    Exit;
  case CurUninstallStep of
    usAppMutexCheck:
      RemoveEverything := MsgBox(CustomMessage('RemoveSettings'), mbConfirmation,
        MB_YESNO or MB_DEFBUTTON2) = IDYES;
    usUninstall:
      begin
        SetEnvironmentVariable('STICKLER_PACKAGED', 'windows');
        Arguments := '-I -m stickler_app.uninstall';
        if RemoveEverything then
          Arguments := Arguments + ' --everything';
        Log('Removing Stickler''s data: python ' + Arguments);
        if not Exec(ExpandConstant('{app}\core\python\python.exe'), Arguments,
          ExpandConstant('{app}\core'), SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
        begin
          Log(Format('The core''s removal did not finish (exit code %d)', [Code]));
          { a line of its own must not begin with "[": Inno reads that as a section }
          if NotRemoved() <> '' then
            MsgBox(FmtMessage(CustomMessage('DataNotRemoved'), [NotRemoved()]), mbError, MB_OK);
        end;
      end;
  end;
end;
