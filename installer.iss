; مُحسِّن الصوت — ملف التثبيت
[Setup]
AppId={{5C2E8B1A-3F47-4D9E-A1B6-7E0D94C2F318}
AppName=مُحسِّن الصوت
AppVersion=1.0.0
AppPublisher=AudioMaster
DefaultDirName={autopf}\AudioMaster
DefaultGroupName=مُحسِّن الصوت
OutputDir=Output
OutputBaseFilename=AudioMaster_Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\AudioMaster.exe
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
CloseApplications=force

[Languages]
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\AudioMaster\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

Source: "fonts\NotoNaskhArabic.ttf"; DestDir: "{autofonts}"; FontInstall: "Noto Naskh Arabic"; Flags: onlyifdoesntexist uninsneveruninstall skipifsourcedoesntexist

[Icons]
Name: "{group}\مُحسِّن الصوت"; Filename: "{app}\AudioMaster.exe"
Name: "{autodesktop}\مُحسِّن الصوت"; Filename: "{app}\AudioMaster.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AudioMaster.exe"; Description: "{cm:LaunchProgram,مُحسِّن الصوت}"; Flags: nowait postinstall skipifsilent
