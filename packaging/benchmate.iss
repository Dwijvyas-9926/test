; The installer, made by build.py. For the person who runs it only: it asks for no administrator.
#define Name "Benchmate"

[Setup]
AppId={{6E0B0A53-5B0A-4E1C-9C1C-7B2B3C7A9D14}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name} {#Version}
AppPublisher=Benchmate
AppPublisherURL=https://github.com/Dwijvyas-9926/test
AppSupportURL=https://github.com/Dwijvyas-9926/test/issues
DefaultDirName={localappdata}\Programs\Benchmate
DisableDirPage=auto
DisableProgramGroupPage=yes
DefaultGroupName={#Name}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputBaseFilename=BenchmateSetup
SetupIconFile={#Whole}\benchmate.ico
UninstallDisplayIcon={app}\benchmate.ico
UninstallDisplayName={#Name}
Compression=lzma2/normal
SolidCompression=yes
LZMANumBlockThreads=4
WizardStyle=modern
CloseApplications=no

[Messages]
WelcomeLabel2=This installs [name/ver] for you on this laptop.%n%nIt listens for "Hey Jarvis", works in your programs, and asks before it sends, buys, deletes or prints anything.
FinishedLabel=Benchmate is installed. It opens now and asks for three things: your name, its voice and which AI thinks.

[InstallDelete]
; Files of an older version that are gone in this one
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\app"

[Files]
Source: "{#Whole}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Benchmate"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m benchmate"; WorkingDir: "{app}\app"; IconFilename: "{app}\benchmate.ico"; AppUserModelID: "Benchmate"
Name: "{autodesktop}\Benchmate"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m benchmate"; WorkingDir: "{app}\app"; IconFilename: "{app}\benchmate.ico"; AppUserModelID: "Benchmate"; Tasks: desktop

[Tasks]
Name: desktop; Description: "Put it on the desktop too"

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m benchmate"; WorkingDir: "{app}\app"; Description: "Open Benchmate"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\app"

[Code]
procedure CloseIt();
var
  Code: Integer;
begin
  { Only programs that are Benchmate: started as "-m benchmate" }
  Exec('powershell.exe', '-NoProfile -WindowStyle Hidden -Command "Get-CimInstance Win32_Process '
    + '-Filter \"name=''pythonw.exe'' or name=''python.exe''\" | Where-Object { $_.CommandLine '
    + '-like ''*-m benchmate*'' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"',
    '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CloseIt();
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Code: Integer;
  More: String;
begin
  if Step <> usUninstall then exit;
  CloseIt();
  More := '';
  if not UninstallSilent() then
    if MsgBox('Also delete what Benchmate remembers, its settings, routines, saved keys and its AI model?'
      + #13#10#13#10 + 'Your files in Documents\Benchmate stay.', mbConfirmation,
      MB_YESNO or MB_DEFBUTTON2) = IDYES then
      More := ' --forget';
  { From "nul", so that it can never wait for an answer in a window nobody sees }
  Exec(ExpandConstant('{cmd}'), '/c ""' + ExpandConstant('{app}\python\python.exe')
    + '" -m benchmate.remove --quiet' + More + ' < nul"',
    ExpandConstant('{app}\app'), SW_HIDE, ewWaitUntilTerminated, Code);
end;
