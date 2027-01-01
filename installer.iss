; Ghost Editor — Inno Setup (beta)
; 1) Pehle PyInstaller build:  powershell -File scripts\build_pyinstaller.ps1
; 2) Phir yahan se compile:  ISCC.exe installer.iss  (Inno Setup project root se)
;
; PyInstaller output `dist\GhostEditor\` (scripts\build_pyinstaller.ps1 --distpath dist --workpath build)
; Agar .spec se build:  pyinstaller --noconfirm --distpath dist --workpath build GhostEditor.spec
;
; Icon: `icon.ico` = real Windows .ico (multi-size). PNG ko rename se .ico mat banao — ISCC / Setup fail.
; ISCC hamesha project root se chalao (jahan yeh .iss + icon.ico hon). Preprocessor inno mein on hona chahiye (default).
#if FileExists("icon.ico")
#define HasAppIcon
#endif

#define MyAppName "Ghost Editor"
; Bump with utils\version.py CURRENT_VERSION when you cut a release
#define MyAppVersion "0.1.0"
#define MyAppPublisher "Ghost Editor"
; Beta ke liye URL / support link — yahan apna de sakte ho
#define MyAppURL "https://github.com/HunterisLive-1"
#define MyAppExeName "GhostEditor.exe"
#define PyInstallerDist "dist\GhostEditor"

[Setup]
; AppId = Ghost Editor only (reference "Ghost Creator" / kisi aur app ka ID yahan mat lao).
; Pehli public release ke baad is line ko kbhi mat badlo — warna Windows add/remove + upgrade toot jayega.
AppId={{51e15308-f7a2-4b74-bf61-eb95f385a795}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} v{#MyAppVersion} (Beta)
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf64}\GhostEditor
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=installer_output
OutputBaseFilename=GhostEditor_Beta_{#MyAppVersion}_Setup
#ifdef HasAppIcon
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\icon.ico
#else
; No icon.ico at compile time: wizard = default, Add/Remove = main exe
UninstallDisplayIcon={app}\{#MyAppExeName}
#endif
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
MinVersion=10.0
AppMutex=GhostEditorBetaMutex
CloseApplications=yes
; Sirf is app (PyInstaller output)
CloseApplicationsFilter=GhostEditor.exe
RestartApplications=no
; 64-bit Python / PyInstaller
ArchitecturesInstallIn64BitMode=x64
ArchitecturesAllowed=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional icons:"
Name: "startmenuicon"; Description: "Create a &Start Menu shortcut"; GroupDescription: "Additional icons:"

[Files]
; Pura PyInstaller onedir — missing ho to pehle build_pyinstaller.ps1 chalao
Source: "{#PyInstallerDist}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
; Branding (optional): valid icon.ico only
#ifdef HasAppIcon
Source: "icon.ico"; DestDir: "{app}"; Flags: ignoreversion
#endif

[Icons]
#ifdef HasAppIcon
Name: "{autodesktop}\{#MyAppName} (Beta)"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\icon.ico"; Tasks: desktopicon
Name: "{group}\{#MyAppName} (Beta)"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\icon.ico"; Tasks: startmenuicon
#else
Name: "{autodesktop}\{#MyAppName} (Beta)"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{group}\{#MyAppName} (Beta)"; Filename: "{app}\{#MyAppExeName}"; Tasks: startmenuicon
#endif
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"; Tasks: startmenuicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "taskkill"; Parameters: "/F /IM {#MyAppExeName}"; Flags: runhidden waituntilterminated; RunOnceId: "KillApp"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
Type: dirifempty; Name: "{group}"

[Code]
// Purani install hatao phir nayi lagao (jaise aapke example mein tha)
function GetUninstallString(): String;
var
  sUnInstPath: String;
  sUnInstallString: String;
begin
  sUnInstPath := ExpandConstant('Software\Microsoft\Windows\CurrentVersion\Uninstall\{#SetupSetting("AppId")}_is1');
  sUnInstallString := '';
  if not RegQueryStringValue(HKLM, sUnInstPath, 'UninstallString', sUnInstallString) then
    RegQueryStringValue(HKCU, sUnInstPath, 'UninstallString', sUnInstallString);
  Result := sUnInstallString;
end;

function IsUpgrade(): Boolean;
begin
  Result := (GetUninstallString() <> '');
end;

function UnInstallOldVersion(): Integer;
var
  sUnInstallString: String;
  iResultCode: Integer;
begin
  Result := 0;
  sUnInstallString := GetUninstallString();
  if sUnInstallString <> '' then begin
    sUnInstallString := RemoveQuotes(sUnInstallString);
    if Exec(sUnInstallString, '/SILENT /NORESTART /SUPPRESSMSGBOXES', '', SW_HIDE, ewWaitUntilTerminated, iResultCode) then
      Result := 3
    else
      Result := 2;
  end else
    Result := 1;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssInstall) then begin
    if (IsUpgrade()) then begin
      UnInstallOldVersion();
    end;
  end;
end;

function InitializeSetup(): Boolean;
begin
  Result := True;
end;
