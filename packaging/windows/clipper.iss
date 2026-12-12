; Clipper Pro installer (Inno Setup 6). Built by scripts/build_windows.py, which passes
; AppVersion, NumericVersion, SourceDir (dist\ClipperPro) and IconFile on the command line.
;
; Per-user install: no admin rights, files under %LOCALAPPDATA%\Programs. The Explorer
; entries are written by the app itself (ClipperPro.exe --register-explorer), the same code
; the portable build and the settings use, and removed again on uninstall.
; Saved as UTF-8 with a BOM, which Inno Setup needs to read the Polish text.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef NumericVersion
  #define NumericVersion "0.0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\ClipperPro"
#endif
#ifndef IconFile
  #define IconFile "..\..\build\icon\clipper.ico"
#endif

[Setup]
AppId={{BF9B3012-633F-44F8-8AAD-2DBD4740EFD1}
AppName=Clipper Pro
AppVersion={#AppVersion}
VersionInfoVersion={#NumericVersion}
AppPublisher=Clipper Pro
DefaultDirName={autopf}\Clipper Pro
DefaultGroupName=Clipper Pro
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
; build_windows.py overrides this with /F from WINDOWS_SETUP_EXE in scripts/build_common.py.
OutputBaseFilename=ClipperPro-win64-setup
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\ClipperPro.exe
UninstallDisplayName=Clipper Pro
LicenseFile={#SourceDir}\licenses\README.txt
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=auto
CloseApplications=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"

[CustomMessages]
en.ExplorerTask=Add "Open in Clipper Pro" to the Explorer menu for video files
pl.ExplorerTask=Dodaj „Otwórz w Clipper Pro” do menu Eksploratora dla plików wideo
en.ExplorerGroup=Explorer integration:
pl.ExplorerGroup=Integracja z Eksploratorem:

[Tasks]
Name: "explorer"; Description: "{cm:ExplorerTask}"; GroupDescription: "{cm:ExplorerGroup}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Clipper Pro"; Filename: "{app}\ClipperPro.exe"
Name: "{autodesktop}\Clipper Pro"; Filename: "{app}\ClipperPro.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ClipperPro.exe"; Parameters: "--register-explorer"; Flags: runhidden waituntilterminated; Tasks: explorer; StatusMsg: "{cm:ExplorerTask}"
Filename: "{app}\ClipperPro.exe"; Description: "{cm:LaunchProgram,Clipper Pro}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Also removes entries the user added later from the app, not only the installer's.
Filename: "{app}\ClipperPro.exe"; Parameters: "--unregister-explorer"; Flags: runhidden waituntilterminated; RunOnceId: "UnregisterExplorer"

