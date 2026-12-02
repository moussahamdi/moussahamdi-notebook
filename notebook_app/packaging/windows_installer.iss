; Inno Setup Script — MOUSSAHAMDI Notebook 1.0.0 Gold (Free Edition)
; Official Website: https://www.moussahamdi.com
; Compile with: iscc notebook_app\packaging\windows_installer.iss

#define MyAppName "MOUSSAHAMDI Notebook"
#define MyAppVersion "1.0.0 Gold"
#define MyAppVerNum "1.0.0.0"
#define MyAppPublisher "Moussa Hamdi (www.moussahamdi.com)"
#define MyAppURL "https://www.moussahamdi.com"
#define MyAppExeName "MOUSSAHAMDI-Notebook.exe"

[Setup]
AppId={{8E7C3A52-4F90-4A31-9B14-1000601D0001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
VersionInfoVersion={#MyAppVerNum}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} {#MyAppVersion} Setup
DefaultDirName={autopf}\MOUSSAHAMDI Notebook
DefaultGroupName=MOUSSAHAMDI Notebook
LicenseFile=..\LICENSE.txt
OutputDir=..\release
OutputBaseFilename=MOUSSAHAMDI-Notebook-1.0.0-Gold-Setup-Windows-x64
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\MOUSSAHAMDI-Notebook\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\MOUSSAHAMDI Notebook 1.0.0 Gold"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Visit www.moussahamdi.com"; Filename: "{#MyAppURL}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\MOUSSAHAMDI Notebook"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
