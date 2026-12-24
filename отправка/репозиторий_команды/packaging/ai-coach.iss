; Установщик исследовательской программы «Лаборатория» на Python. Основная программа собирается из desktop/.
; Сборка: ISCC.exe packaging\ai-coach.iss (после scripts\build_windows.ps1)
#define AppVersion "2.0.0"

[Setup]
AppId={{6E0B6C2C-6B0B-4B0A-9C61-0A1C0AC41000}
AppName=AI-Coach Лаборатория
AppVersion={#AppVersion}
AppPublisher=Сухарев Александр Алексеевич
DefaultDirName={autopf}\AI-Coach
DefaultGroupName=AI-Coach
; Права администратора не нужны: по умолчанию программа ставится для текущего пользователя.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\LICENSE
SetupIconFile=ai-coach.ico
UninstallDisplayIcon={app}\AI-Coach.exe
OutputDir=..\dist
OutputBaseFilename=AI-Coach-Lab-{#AppVersion}-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\AI-Coach\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\AI-Coach"; Filename: "{app}\AI-Coach.exe"
Name: "{autodesktop}\AI-Coach"; Filename: "{app}\AI-Coach.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AI-Coach.exe"; Description: "{cm:LaunchProgram,AI-Coach}"; Flags: nowait postinstall skipifsilent

; Данные пользователя лежат в %LOCALAPPDATA%\AI-Coach и при удалении программы сохраняются.
