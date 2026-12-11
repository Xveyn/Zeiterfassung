; AppVer ist die reine VERSION (build.py: /DAppVer=...). AppLabel/AppBuild tragen
; Kanal und Commit des Builds (/DAppLabel, /DAppBuild) — ohne sie wüsste der
; Installer eines Pre-Release- oder CI-Builds nicht, was er ist. Beim Aufruf
; ohne die beiden (ISCC von Hand) gilt wie früher nur AppVer.
#ifndef AppLabel
  #define AppLabel AppVer
#endif
#ifndef AppBuild
  #define AppBuild AppLabel
#endif

[Setup]
AppName=Zeiterfassung
; Anzeige-Version: Setup-Assistent und „Apps & Features". Dasselbe Label wie im
; Fenstertitel der App (src.version.version_label).
AppVersion={#AppLabel}
; Produktversion in den Datei-Eigenschaften der Setup.exe — mit Commit.
VersionInfoProductTextVersion={#AppBuild}
AppPublisher=Xveyn
AppPublisherURL=https://github.com/Xveyn/Zeiterfassung
DefaultDirName={autopf}\Zeiterfassung
DefaultGroupName=Zeiterfassung
UninstallDisplayIcon={app}\Zeiterfassung.exe
OutputDir=dist
OutputBaseFilename=Zeiterfassung_Setup
SetupIconFile=assets\app-icon.ico
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
; AppMutex-Wert muss exakt zu _APP_MUTEX_NAME in src/main.py passen. Setup
; erkennt darüber eine laufende Instanz und bittet den User, sie manuell zu
; schließen (Retry-Dialog) — statt des Default-Wegs (CloseApplications via
; Restart Manager: WM_QUERYENDSESSION/WM_ENDSESSION/WM_CLOSE), der bei uns
; scheitert: aktives Minimize-to-Tray behandelt das dabei gesendete WM_CLOSE
; nur als Fenster-Verstecken (App._on_close), der Prozess läuft weiter und
; blockiert die .exe-Datei.
AppMutex=ZeiterfassungAppMutex
CloseApplications=no

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Files]
; --onedir (#118): PyInstaller legt Exe + _internal\ in dist\Zeiterfassung\ ab.
; Den ganzen Ordner rekursiv nach {app} spiegeln — die Exe landet weiterhin als
; {app}\Zeiterfassung.exe, alle Icon-/Registry-/Run-Verweise unten bleiben gültig.
Source: "dist\Zeiterfassung\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "dist\THIRD-PARTY-NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion
; Für Verknüpfungs-Icons erforderlich: die [Icons]-Sektion nutzt diese Datei als
; IconFilename für Start-Menü und Desktop. Die App liest Assets seit dem Wechsel
; zu get_resource_path() aus dem PyInstaller-Bundel (_internal\assets), nicht von
; hier. Nicht löschen — die Verknüpfungen verlieren sonst ihr Icon.
Source: "assets\app-icon.ico"; DestDir: "{app}\assets"; Flags: ignoreversion
Source: "assets\app-icon.png"; DestDir: "{app}\assets"; Flags: ignoreversion

[Icons]
Name: "{group}\Zeiterfassung"; Filename: "{app}\Zeiterfassung.exe"; IconFilename: "{app}\assets\app-icon.ico"
Name: "{group}\Zeiterfassung deinstallieren"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Zeiterfassung"; Filename: "{app}\Zeiterfassung.exe"; IconFilename: "{app}\assets\app-icon.ico"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Desktop-Verknüpfung erstellen"; GroupDescription: "Zusätzliche Optionen:"
Name: "autostart"; Description: "Mit Windows starten (minimiert)"; GroupDescription: "Zusätzliche Optionen:"

[InstallDelete]
; Ein Upgrade entfernt keine Dateien, die das Setup nicht mehr ausliefert.
; Diese Icon-Dateien lieferten frühere Versionen aus: die Kopie für die
; Verknüpfungen und die im Bundle (build.py bündelt den ganzen assets-Ordner).
; Ausdrücklich benannt, kein Platzhalter über {app}.
Type: files; Name: "{app}\assets\margenheld-icon.ico"
Type: files; Name: "{app}\assets\margenheld-icon.png"
Type: files; Name: "{app}\_internal\assets\margenheld-icon.ico"
Type: files; Name: "{app}\_internal\assets\margenheld-icon.png"
Type: files; Name: "{app}\_internal\assets\margenheld-icon.icns"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Zeiterfassung"; ValueData: """{app}\Zeiterfassung.exe"" --minimized"; Flags: uninsdeletevalue; Tasks: autostart

[UninstallDelete]
; Der Uninstaller entfernt von sich aus NUR, was das Setup installiert hat.
; Alles, was die App zur Laufzeit in {app} anlegt, bliebe liegen — darunter
; token.json mit einem langlebigen OAuth-Refresh-Token (Gmail-Versand,
; Drive-Sync, ggf. Kalender). Wer die App entfernt, erwartet zu Recht, dass
; dieser Zugriff endet. Diese sechs Dateien sind Zugangsdaten, keine
; Nutzerdaten — sie verschwinden deshalb immer und ohne Rückfrage.
; smtp.json trägt ohne Schlüsselbund das Mail-Passwort im Klartext — sie
; gehört seit dem SMTP-Feature hierher und fehlte (#101).
;
; Bewusst explizite Namen statt eines Wildcards: die Inno-Doku warnt
; ausdrücklich davor, den {app}-Ordner pauschal leerzuräumen (der Nutzer könnte
; dort eigene Dateien abgelegt haben, und bei einer versehentlichen
; Installation in ein Systemverzeichnis wäre es fatal).
Type: files; Name: "{app}\token.json"
Type: files; Name: "{app}\instance-secret"
Type: files; Name: "{app}\webhooks.json"
Type: files; Name: "{app}\credentials.json"
Type: files; Name: "{app}\smtp.json"
Type: files; Name: "{app}\api-token"
Type: files; Name: "{app}\mobile_devices.json"
Type: files; Name: "{app}\mobile_keys.json"
Type: files; Name: "{app}\mobile_relay.json"
Type: files; Name: "{app}\mobile_box.json"
Type: files; Name: "{app}\mobile_box_cursor.json"



[Run]
Filename: "{app}\Zeiterfassung.exe"; Description: "Zeiterfassung jetzt starten"; Flags: nowait postinstall skipifsilent

[Code]
// --- Deinstallation aufräumen (#50) ------------------------------------------
// Zwei Dinge, die [UninstallDelete] oben nicht kann: den Autostart-Wert aus der
// Registry entfernen und die Nutzerdaten nur nach Rückfrage löschen.

const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  RunValue = 'Zeiterfassung';

var
  HadToken: Boolean;

// `?` passt unter Windows vor einem Punkt auch auf null Zeichen, und FindFirst gleicht
// zusätzlich den 8.3-Kurznamen ab. Ein Muster mit `?` (es enthält dann kein `*`) gilt deshalb
// nur für Langnamen derselben Länge, deren übrige Zeichen übereinstimmen: dieselbe Bedeutung
// wie `glob` in `removal.py` (#550).
function MatchesExactly(const Name, Pattern: String): Boolean;
var
  I: Integer;
begin
  Result := Length(Name) = Length(Pattern);
  I := 1;
  while Result and (I <= Length(Pattern)) do
  begin
    if (Copy(Pattern, I, 1) <> '?') and
       (Lowercase(Copy(Name, I, 1)) <> Lowercase(Copy(Pattern, I, 1))) then
      Result := False;
    I := I + 1;
  end;
end;

// Löscht alle Dateien in {app}, die auf Pattern passen (Dateien, keine Ordner).
// Für die Sicherungen `<datei>.corrupt-<stamp>` (#242): volle Kopien der
// Nutzerdaten mit unbekanntem Suffix, ein fester Name geht dafür nicht.
procedure DeleteMatching(const Pattern: String);
var
  FindRec: TFindRec;
  Dir: String;
begin
  Dir := ExpandConstant('{app}\');
  if FindFirst(Dir + Pattern, FindRec) then
  try
    repeat
      if ((FindRec.Attributes and FILE_ATTRIBUTE_DIRECTORY) = 0) and
         ((Pos('?', Pattern) = 0) or MatchesExactly(FindRec.Name, Pattern)) then
        DeleteFile(Dir + FindRec.Name);
    until not FindNext(FindRec);
  finally
    FindClose(FindRec);
  end;
end;

// Quarantäne-Kopien der Zugangsdaten (`json_store`, N4, #286): tragen dieselben
// Secrets wie die Datei, die sie ersetzen (z. B. `token.json.corrupt-<stamp>` mit dem
// Refresh-Token). Hier statt als Wildcard in [UninstallDelete]: dort ist ein `*`
// bewusst verboten (tests/test_installer.py). Gleiche Liste wie
// `removal.CREDENTIAL_FILES`.
procedure DeleteCredentialBackups();
begin
  DeleteMatching('token.json.corrupt-*');
  DeleteMatching('instance-secret.corrupt-*');
  DeleteMatching('webhooks.json.corrupt-*');
  DeleteMatching('credentials.json.corrupt-*');
  DeleteMatching('smtp.json.corrupt-*');
  DeleteMatching('api-token.corrupt-*');
  DeleteMatching('mobile_devices.json.corrupt-*');
  DeleteMatching('mobile_keys.json.corrupt-*');
  DeleteMatching('mobile_relay.json.corrupt-*');
  DeleteMatching('mobile_box.json.corrupt-*');
  DeleteMatching('mobile_box_cursor.json.corrupt-*');
  // Temp-Reste nach einem Absturz (#550): `.<stamm>-<zufall>.tmp` der Secret-Schreiber trägt die
  // Secrets im Klartext, `<datei>.<zufall>.tmp` kommt von `json_store`. Gleiche Liste wie
  // `removal.CREDENTIAL_TEMP_PATTERNS`.
  DeleteMatching('.token-*.tmp');
  DeleteMatching('token.json.*.tmp');
  DeleteMatching('.instance-secret-*.tmp');
  DeleteMatching('instance-secret.*.tmp');
  DeleteMatching('.webhooks-*.tmp');
  DeleteMatching('webhooks.json.*.tmp');
  DeleteMatching('.credentials-*.tmp');
  DeleteMatching('credentials.json.*.tmp');
  DeleteMatching('.smtp-*.tmp');
  DeleteMatching('smtp.json.*.tmp');
  DeleteMatching('.api-token-*.tmp');
  DeleteMatching('api-token.*.tmp');
  DeleteMatching('.mobile_devices-*.tmp');
  DeleteMatching('mobile_devices.json.*.tmp');
  DeleteMatching('.mobile_keys-*.tmp');
  DeleteMatching('mobile_keys.json.*.tmp');
  DeleteMatching('.mobile_relay-*.tmp');
  DeleteMatching('mobile_relay.json.*.tmp');
  DeleteMatching('.mobile_box-*.tmp');
  DeleteMatching('mobile_box.json.*.tmp');
  DeleteMatching('.mobile_box_cursor-*.tmp');
  DeleteMatching('mobile_box_cursor.json.*.tmp');
  // Bis 1.25.2 mit Bindestrich: Geräteschlüssel und Relay-Geheimnis im Klartext.
  DeleteMatching('.mobile-keys-*.tmp');
  DeleteMatching('.mobile-relay-*.tmp');
end;

procedure DeleteUserData();
begin
  // Sicherungen zuerst (gleiche Liste wie unten, `removal.USER_DATA_FILES`).
  DeleteMatching('zeiterfassung.json.corrupt-*');
  DeleteMatching('reservations.json.corrupt-*');
  DeleteMatching('vacations.json.corrupt-*');
  DeleteMatching('sick.json.corrupt-*');
  DeleteMatching('settings.json.corrupt-*');
  DeleteMatching('conflicts.json.corrupt-*');
  DeleteMatching('sync_history.json.corrupt-*');
  DeleteMatching('sync-apply.journal.corrupt-*');
  // Temp-Reste nach einem Absturz (#550), gleiche Liste wie `removal.USER_DATA_TEMP_PATTERNS`:
  // `<datei>.<zufall>.tmp` (`json_store`, Journal), `sync_history.json.tmp`, und das Journal vor
  // #550 (`tmp` plus acht Zeichen) — es trägt das ganze Sync-Doc samt Krankheitstagen.
  DeleteMatching('zeiterfassung.json.*tmp');
  DeleteMatching('reservations.json.*tmp');
  DeleteMatching('vacations.json.*tmp');
  DeleteMatching('sick.json.*tmp');
  DeleteMatching('settings.json.*tmp');
  DeleteMatching('conflicts.json.*tmp');
  DeleteMatching('sync_history.json.*tmp');
  DeleteMatching('sync-apply.journal.*tmp');
  DeleteMatching('tmp????????.tmp');
  DeleteFile(ExpandConstant('{app}\zeiterfassung.json'));
  DeleteFile(ExpandConstant('{app}\reservations.json'));
  DeleteFile(ExpandConstant('{app}\vacations.json'));
  DeleteFile(ExpandConstant('{app}\sick.json'));
  DeleteFile(ExpandConstant('{app}\settings.json'));
  DeleteFile(ExpandConstant('{app}\conflicts.json'));
  DeleteFile(ExpandConstant('{app}\sync_history.json'));
  DeleteFile(ExpandConstant('{app}\sync-apply.journal'));
  DelTree(ExpandConstant('{app}\logs'), True, True, True);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    // Schlüsselbund abräumen (#101), BEVOR [UninstallDelete] token.json,
    // webhooks.json und smtp.json löscht — die Exe liest aus ihnen, welche
    // Einträge dazugehören. Ohne das bliebe der Refresh-Token in der
    // Windows-Anmeldeinformationsverwaltung stehen, und der Hinweis unten
    // („Google-Anmeldung entfernt") wäre falsch. Scheitert der Aufruf,
    // läuft die Deinstallation trotzdem weiter.
    Exec(ExpandConstant('{app}\Zeiterfassung.exe'), '--forget-secrets', '',
         SW_HIDE, ewWaitUntilTerminated, ResultCode);

    // Nach --forget-secrets (die Exe liest nur die token.json selbst), unabhängig
    // vom Setup und ohne Rückfrage wie die Dateien in [UninstallDelete] (#286).
    DeleteCredentialBackups();

    // Protokoll des Update-Helfers (self_update.HELPER_LOG_NAME, #571): weder Zugangs- noch
    // Nutzerdatum, also immer und ohne Rückfrage. Bliebe es liegen, bliebe auch der Ordner.
    DeleteFile(ExpandConstant('{app}\update.log'));

    // usUninstall feuert, BEVOR die Dateien entfernt werden — hier ist die
    // token.json also noch da und die Frage nach den Nutzerdaten kann noch
    // wirken, bevor der Ordner abgeräumt wird.
    HadToken := FileExists(ExpandConstant('{app}\token.json'));

    // Bedingungslos, unabhängig vom Setup-Task. Der [Registry]-Eintrag trägt
    // zwar uninsdeletevalue, hängt aber an "Tasks: autostart": wer den Task
    // beim Setup NICHT wählt und den Autostart später in den App-Einstellungen
    // einschaltet, schreibt denselben Wertnamen über autostart._enable_windows
    // per winreg — davon hat der Uninstaller keine Aufzeichnung. Der Eintrag
    // blieb dann stehen und zeigte auf eine gelöschte Exe.
    RegDeleteValue(HKEY_CURRENT_USER, RunKey, RunValue);

    // Nutzerdaten nur auf Nachfrage: erfasste Arbeitszeiten sind Monate an
    // Arbeit, die niemand ungefragt verlieren soll. Im Silent-Uninstall wird
    // nicht gefragt und folglich nichts gelöscht — die konservative Variante.
    if not UninstallSilent then
      if MsgBox('Sollen auch die erfassten Arbeitszeiten und die Einstellungen gelöscht werden?'#13#10#13#10 +
                'Nein: die Daten bleiben erhalten und werden von einer Neuinstallation wiedergefunden.',
                mbConfirmation, MB_YESNO) = IDYES then
        DeleteUserData();
  end;

  if CurUninstallStep = usPostUninstall then
  begin
    // Hier statt per "Type: dirifempty" in [UninstallDelete]: dieser Schritt
    // läuft nachweislich nach der gesamten Log-Verarbeitung — die Reihenfolge
    // INNERHALB von [UninstallDelete] ist dagegen nicht dokumentiert, und der
    // Ordner wäre beim regulären Entfernen ohnehin noch nicht leer gewesen.
    // RemoveDir entfernt ihn nur, wenn er leer ist: wer seine Daten behalten
    // hat, behält auch den Ordner.
    RemoveDir(ExpandConstant('{app}'));

    // Nur wer je ein Google-Konto verbunden hatte, bekommt den Hinweis.
    // Das Löschen der token.json beendet den Zugriff auf DIESEM Rechner; die
    // erteilte Freigabe im Google-Konto bleibt bestehen, bis sie dort
    // zurückgezogen wird. Ohne den Hinweis wiegt sich der Nutzer in einer
    // Sicherheit, die er nicht hat.
    if HadToken and (not UninstallSilent) then
      MsgBox('Die gespeicherte Google-Anmeldung wurde von diesem Rechner entfernt.'#13#10#13#10 +
             'Die Freigabe im Google-Konto selbst bleibt bestehen. Zurückziehen lässt '#13#10 +
             'sie sich unter:'#13#10#13#10 +
             'https://myaccount.google.com/permissions',
             mbInformation, MB_OK);
  end;
end;
