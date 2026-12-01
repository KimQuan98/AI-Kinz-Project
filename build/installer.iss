; Inno Setup script for AI Kinz Video & Image Editor
; Compile with: "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" build\installer.iss
; Download Inno Setup: https://jrsoftware.org/isdl.php

#define AppName      "AI Kinz Video & Image Editor"
#define AppVersion   "1.0.0"
#define AppPublisher "AI Kinz"
#define AppExeName   "AIKinzEditor.exe"
#define AppURL       "https://github.com/AI-Kinz"

[Setup]
AppId={{E4A8F2B1-3C9D-4E7A-B1F6-2D8C5A0E9F34}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}
DefaultDirName={autopf}\AI Kinz Editor
DefaultGroupName=AI Kinz Editor
AllowNoIcons=yes
LicenseFile=
; Output installer filename
OutputDir=dist
OutputBaseFilename=AIKinzEditor_Setup_v{#AppVersion}
SetupIconFile=build\icon.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
WizardResizable=no
WizardImageFile=build\wizard_banner.bmp
WizardSmallImageFile=build\icon_256.png
UninstallDisplayIcon={app}\{#AppExeName}
UninstallDisplayName={#AppName}
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no

; Require Windows 10 or later
MinVersion=10.0.17763

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon";    Description: "{cm:CreateDesktopIcon}"; \
  GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "quicklaunchicon"; Description: "Create a &Quick Launch icon"; \
  GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked; \
  OnlyBelowVersion: 6.1; Check: not IsAdminInstallMode

[Files]
; Main application bundle (from PyInstaller dist/AIKinzEditor/)
Source: "dist\AIKinzEditor\*"; DestDir: "{app}"; \
  Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}";              Filename: "{app}\{#AppExeName}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}";        Filename: "{app}\{#AppExeName}"; \
  Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; \
  Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; \
  Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Remove user settings on uninstall (optional — comment out to preserve)
; Type: filesandordirs; Name: "{userappdata}\.aikinz"

[Code]
// Show release notes page
function InitializeSetup(): Boolean;
begin
  Result := True;
end;
