; Inno Setup betiği — scripts/build.ps1 tarafından çağrılır (ISCC /DAppVersion=x.y.z installer.iss)
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{B7F0F3A2-4C58-4B7E-9D11-5A3E2C7A9E10}
AppName=Sample Vault
AppVersion={#AppVersion}
AppPublisher=Sample Vault
DefaultDirName={localappdata}\Programs\SampleVault
DefaultGroupName=Sample Vault
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=SampleVault-Setup
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\SampleVault.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "build\pyi\SampleVault\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autodesktop}\Sample Vault"; Filename: "{app}\SampleVault.exe"; IconFilename: "{app}\SampleVault.exe"
Name: "{autoprograms}\Sample Vault"; Filename: "{app}\SampleVault.exe"

[Run]
Filename: "{app}\SampleVault.exe"; Description: "Sample Vault'u aç"; Flags: nowait postinstall skipifsilent
