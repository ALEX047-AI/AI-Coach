; Установщик AI-Coach для Windows. Собирается командой: ISCC.exe /DAppVersion=2.0.0 desktop\setup.iss (после node pack.js win32)
#ifndef AppVersion
  #error Укажите /DAppVersion=…
#endif

[Setup]
AppId={{2A9B7C1E-5D34-4F6E-9B0A-7C2E1F8D2000}
AppName=AI-Coach
AppVersion={#AppVersion}
AppVerName=AI-Coach {#AppVersion}
AppPublisher=Сухарев Александр Алексеевич
; Версии 1.x были другой программой с собственной историей. Они остаются на месте и удаляются отдельно.
DefaultDirName={autopf}\AI-Coach 2
DefaultGroupName=AI-Coach 2
DisableProgramGroupPage=yes
; Права администратора не нужны: по умолчанию программа ставится для текущего пользователя.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\LICENSE
SetupIconFile=..\packaging\ai-coach.ico
UninstallDisplayIcon={app}\AI-Coach.exe
OutputDir=..\dist
OutputBaseFilename=AI-Coach-{#AppVersion}-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; При обновлении старые файлы веб-части не должны остаться рядом с новыми.
Type: filesandordirs; Name: "{app}\resources"

[Files]
Source: "..\dist\app\AI-Coach-win32-x64\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\AI-Coach 2"; Filename: "{app}\AI-Coach.exe"
Name: "{autodesktop}\AI-Coach 2"; Filename: "{app}\AI-Coach.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AI-Coach.exe"; Description: "{cm:LaunchProgram,AI-Coach}"; Flags: nowait postinstall skipifsilent

; История и полигоны лежат в %APPDATA%\AI-Coach и при удалении программы сохраняются.
