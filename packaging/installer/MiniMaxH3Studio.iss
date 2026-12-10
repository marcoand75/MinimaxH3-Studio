#define MyAppName "MiniMax H3 Studio"
#define MyAppNameShort "MiniMaxH3-Studio"
#define MyAppVersion ReadVersion()
#define MyAppPublisher "marcoand75"
#define MyAppURL "https://github.com/marcoand75/MiniMaxH3-Studio"

[Setup]
AppId={7A3E1C42-5B6D-4E8F-9A0B-1A2B3C4D5E6F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\{#MyAppNameShort}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableReadyPage=no
OutputDir=..\dist\installer
OutputBaseFilename=MiniMaxH3-Studio-{#MyAppVersion}-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\..\app\ui\static\icon.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; App portabile in spazio utente: nessun privilegio amministratore richiesto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallFilesDir={app}\uninstall
CloseApplications=no
RestartApplications=no

[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "engine"; Description: "Installa il motore Mini-ComfyUI ora (~3 GB, diversi minuti)"; GroupDescription: "Componenti:"; Flags: checked
Name: "offline"; Description: "Installa dipendenze dal wheelhouse incluso (offline)"; GroupDescription: "Componenti:"; Flags: checkedonce
Name: "startapp"; Description: "Avvia MiniMax H3 Studio al termine"; GroupDescription: "Al termine:"

[Files]
; Payload del pacchetto portable (staging prodotto da tools/build_portable.ps1).
; config.json è ESCLUSO: il setup portatile lo crea (installazione nuova) o lo
; preserva con backup (aggiornamento), così un upgrade non perde mai le
; configurazioni utente.
Source: "..\dist\portable-stage\*"; DestDir: "{app}"; Excludes: "config.json"; Flags: recursesubdirs ignoreversion sortfilesbyname

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\start.bat"; IconFilename: "{app}\app\ui\static\icon.ico"
Name: "{group}\Disinstalla {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\start.bat"; IconFilename: "{app}\app\ui\static\icon.ico"; Tasks: desktopicon

[Dirs]
Name: "{app}\data\inputs"; Permissions: users-modify
Name: "{app}\outputs"; Permissions: users-modify
Name: "{app}\temp_downloads"; Permissions: users-modify

[Run]
; Setup ambiente indipendente: crea venv, installa dipendenze, sincronizza
; modelli puntati a M:, (opzionale) provisiona il motore Mini-ComfyUI.
Filename: "pwsh"; Parameters: "-ExecutionPolicy Bypass -File ""{app}\setup\Setup.ps1"" -Destination ""{app}"" -NonInteractive {code:SkipEngineFlag} {code:OfflineFlag}"; \
    Description: "Setup ambiente (venv, dipendenze, modelli, motore)"; Flags: runhidden waituntilterminated runascurrentuser
Filename: "{app}\start.bat"; Description: "Avvia {#MyAppName}"; Flags: nowait postinstall skipifsilent; Tasks: startapp

[Code]
function SkipEngineFlag(Value: string): string;
begin
  if IsTaskSelected('engine') then Result := '' else Result := '-SkipEngine';
end;

function OfflineFlag(Value: string): string;
begin
  if IsTaskSelected('offline') then Result := '-Offline' else Result := '';
end;

function ReadVersion: string;
var
  Lines: TArrayOfString;
begin
  if LoadStringsFromFile(ExpandConstant('{src}\..\VERSION'), Lines) then
    Result := Trim(Lines[0])
  else
    Result := '0.0.0';
end;

procedure InitializeWizard();
begin
  { La pagina di scelta destinazione è predefinita (DefaultDirName). }
end;