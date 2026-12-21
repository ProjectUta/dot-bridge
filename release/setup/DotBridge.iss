; Built by release.py --setup-exe <ISCC.exe>. Keep compiler and language files together.
#if Ver != EncodeVer(6, 7, 4)
  #error Use Inno Setup 6.7.4
#endif

#define AppKey "Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectUta.DotBridge_is1"

[Setup]
ShowLanguageDialog=no
LanguageDetectionMethod=uilanguage
UsePreviousLanguage=no
AppId=ProjectUta.DotBridge
AppName=Dot Bridge
AppVersion={#AppVersion}
AppPublisher=ProjectUta
PrivilegesRequired=lowest
WizardStyle=modern
DisableWelcomePage=no
ArchitecturesAllowed=x64compatible
DefaultDirName={code:DefaultFolder}
AppendDefaultDirName=no
DisableDirPage=no
DisableProgramGroupPage=yes
UsePreviousAppDir=no
DirExistsWarning=no
Uninstallable=no
CreateUninstallRegKey=no
OutputBaseFilename=DotBridge-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
CloseApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "zhCN"; MessagesFile: "compiler:Default.isl,ChineseSimplified.isl"
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"

[CustomMessages]
zhCN.Running=请退出原目录中的 Dot Bridge，再重试。
en.Running=Quit Dot Bridge in the selected folder and try again.
ja.Running=選択先の Dot Bridge を終了して再試行してください。
zhCN.Occupied=目录已被占用或包含链接，请另选空目录。
en.Occupied=Folder in use or contains links. Choose an empty folder.
ja.Occupied=使用中またはリンクを含むため、空のフォルダーを選んでください。
zhCN.Linked=安装目录或其中的程序文件夹含链接，无法原地升级。请移除这些链接后重试。
en.Linked=The folder or its program folders contain links, so it cannot be upgraded in place. Remove them and try again.
ja.Linked=インストール先かプログラムのフォルダーにリンクがあり、その場で更新できません。リンクを削除して再試行してください。

zhCN.Register=会在 Windows 应用列表登记。
en.Register=Dot Bridge will be registered in the Windows apps list.
ja.Register=Windows のアプリ一覧に登録します。
zhCN.Upgrade=检测到 Dot Bridge 已安装在 %1（版本 %2），将升级到 %3。
en.Upgrade=Found Dot Bridge in %1 (version %2). Upgrading to %3.
ja.Upgrade=%1 に Dot Bridge（バージョン %2）が見つかりました。%3 に更新します。

[Files]
Source: "{#Payload}\*"; Excludes: "\runtime\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs
Source: "{#Payload}\runtime\cpython\*"; DestDir: "{app}\runtime\cpython"; Flags: ignoreversion recursesubdirs; Check: CopyPython
Source: "{#Payload}\runtime\git-{#mingitVersion}\*"; DestDir: "{app}\runtime\git-{#mingitVersion}"; Flags: ignoreversion recursesubdirs; Check: CopyGit
Source: "{#Payload}\runtime\gh-{#ghVersion}\*"; DestDir: "{app}\runtime\gh-{#ghVersion}"; Flags: ignoreversion recursesubdirs; Check: CopyGh
Source: "{#Payload}\runtime\portable.json"; DestDir: "{app}\runtime"; Flags: ignoreversion

[Registry]
Root: HKCU; Subkey: "{#AppKey}"; ValueType: string; ValueName: "DisplayName"; ValueData: "Dot Bridge"
Root: HKCU; Subkey: "{#AppKey}"; ValueType: string; ValueName: "DisplayVersion"; ValueData: "{#AppVersion}"
Root: HKCU; Subkey: "{#AppKey}"; ValueType: string; ValueName: "Publisher"; ValueData: "ProjectUta"
Root: HKCU; Subkey: "{#AppKey}"; ValueType: string; ValueName: "InstallLocation"; ValueData: "{app}"
Root: HKCU; Subkey: "{#AppKey}"; ValueType: string; ValueName: "UninstallString"; ValueData: """{app}\Uninstall.exe"""
Root: HKCU; Subkey: "{#AppKey}"; ValueType: string; ValueName: "DisplayIcon"; ValueData: "{app}\Dot Bridge.exe"

[Run]
Filename: "{app}\Dot Bridge.exe"; WorkingDir: "{app}"; Flags: nowait skipifsilent

[Code]
var
  Versions: String;
  Notice: TNewStaticText;

function DefaultFolder(Param: String): String;
begin
  Result := ExtractFileDrive(ExpandConstant('{srcexe}')) + '\Dot Bridge';
end;

function Installed(Dir: String): Boolean;
begin
  Result := (Length(Dir) > 3) and (Copy(Dir, 2, 2) = ':\') and (Pos('"', Dir) = 0) and
    FileExists(AddBackslash(Dir) + 'installed_commit.txt') and FileExists(AddBackslash(Dir) + 'main.py');
end;

function CopyPython: Boolean;
begin
  // Old test builds kept the stdlib in a versioned folder and left only the
  // executables in runtime\cpython, so the exe alone does not prove a usable runtime.
  Result := (Pos('"python":"{#pythonVersion}"', Versions) = 0) or
    not FileExists(AddBackslash(WizardDirValue) + 'runtime\cpython\pythonw.exe') or
    not FileExists(AddBackslash(WizardDirValue) + 'runtime\cpython\Lib\encodings\__init__.py') or
    not DirExists(AddBackslash(WizardDirValue) + 'runtime\cpython\DLLs');
end;

function CopyGit: Boolean;
begin
  Result := (Pos('"mingit":"{#mingitVersion}"', Versions) = 0) or
    not FileExists(AddBackslash(WizardDirValue) + 'runtime\git-{#mingitVersion}\cmd\git.exe');
end;

function CopyGh: Boolean;
begin
  Result := (Pos('"gh":"{#ghVersion}"', Versions) = 0) or
    not FileExists(AddBackslash(WizardDirValue) + 'runtime\gh-{#ghVersion}\bin\gh.exe');
end;

function Attributes(Name: String): Cardinal;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function PlainTree(Dir: String): Boolean;
var
  Item: TFindRec;
begin
  Result := (Attributes(Dir) and $400) = 0;
  if not Result then exit;
  if FindFirst(AddBackslash(Dir) + '*', Item) then
    try
      repeat
        if (Item.Name <> '.') and (Item.Name <> '..') then begin
          Result := (Item.Attributes and $400) = 0;
          if Result and ((Item.Attributes and $10) <> 0) then
            Result := PlainTree(AddBackslash(Dir) + Item.Name);
          if not Result then exit;
        end;
      until not FindNext(Item);
    finally
      FindClose(Item);
    end;
end;

// What Setup writes into: the folder, each entry at its top (never followed: no link there), and the program's own
// folders through and through. The user's folders (clones, data\groups, their own) are not walked: a link of theirs
// inside one is no reason to refuse an upgrade.
function OwnTree(Dir: String): Boolean;
var
  Item: TFindRec;
  Name: String;
begin
  Result := (Attributes(Dir) and $400) = 0;
  if not Result then exit;
  if FindFirst(AddBackslash(Dir) + '*', Item) then
    try
      repeat
        if (Item.Name <> '.') and (Item.Name <> '..') then begin
          Result := (Item.Attributes and $400) = 0;
          Name := Lowercase(Item.Name);
          if Result and ((Item.Attributes and $10) <> 0) and ((Name = 'runtime') or (Name = 'swall') or
             (Name = 'bridge-template') or (Name = 'docs')) then
            Result := PlainTree(AddBackslash(Dir) + Item.Name);
          if not Result then exit;
        end;
      until not FindNext(Item);
    finally
      FindClose(Item);
    end;
end;

function EmptyFolder(Dir: String): Boolean;
var
  Item: TFindRec;
begin
  Result := True;
  if FindFirst(AddBackslash(Dir) + '*', Item) then
    try
      repeat
        if (Item.Name <> '.') and (Item.Name <> '..') then begin
          Result := False;
          exit;
        end;
      until not FindNext(Item);
    finally
      FindClose(Item);
    end;
end;

function Available(Dir: String): Boolean;
begin
  Result := False;
  if (Copy(Dir, 2, 2) <> ':\') or (not Installed(Dir) and
     (Pos(Lowercase(ExtractFileDrive(ExpandConstant('{win}')) + '\Users\'), Lowercase(AddBackslash(Dir))) = 1)) then exit;
  if FileExists(Dir) or (Dir = ExtractFileDrive(Dir) + '\') then exit;
  if not DirExists(Dir) then begin
    Result := True;
    exit;
  end;
  if (Attributes(Dir) and $400) <> 0 then exit;
  Result := EmptyFolder(Dir) or
    (FileExists(AddBackslash(Dir) + 'installed_commit.txt') and
     FileExists(AddBackslash(Dir) + 'main.py'));
end;

function ResolveFolder: Boolean;
var
  Dir: String;
begin
  Dir := RemoveBackslashUnlessRoot(WizardDirValue);
  if not Available(Dir) then Dir := AddBackslash(Dir) + 'Dot Bridge';
  Result := Available(Dir);
  if Result then WizardForm.DirEdit.Text := Dir;
end;

procedure ShowUpgrade(Sender: TObject);
var
  Dir: String;
  Version: AnsiString;
begin
  Dir := WizardForm.DirEdit.Text;
  Notice.Caption := CustomMessage('Register');
  if Installed(Dir) then begin
    if not LoadStringFromFile(AddBackslash(Dir) + 'swall\VERSION', Version) then
      LoadStringFromFile(AddBackslash(Dir) + 'installed_commit.txt', Version);
    Notice.Caption := FmtMessage(CustomMessage('Upgrade'), [Dir, Trim(String(Version)), '{#AppVersion}']) + #13#10 + CustomMessage('Register');
  end;
end;

procedure InitializeWizard;
var
  Dir: String;
begin
  Notice := TNewStaticText.Create(WizardForm);
  Notice.Parent := WizardForm.SelectDirPage;
  Notice.AutoSize := False;
  Notice.WordWrap := True;
  Notice.SetBounds(WizardForm.DirEdit.Left, WizardForm.DirEdit.Top + WizardForm.DirEdit.Height + ScaleY(12),
                   WizardForm.SelectDirPage.ClientWidth, ScaleY(90));
  if RegQueryStringValue(HKCU, '{#AppKey}', 'InstallLocation', Dir) and Installed(Dir) and
     (ExpandConstant('{param:DIR|}') = '') then
    WizardForm.DirEdit.Text := RemoveBackslashUnlessRoot(Dir);
  WizardForm.DirEdit.OnChange := @ShowUpgrade;
  ShowUpgrade(nil);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = wpSelectDir then begin
    Result := ResolveFolder;
    if not Result then MsgBox(CustomMessage('Occupied'), mbError, MB_OK);
  end;
end;

function CurrentOwner(Owner: String): Boolean;
var
  Network, Account, Locator, Service: Variant;
  User, Domain: String;
begin
  Network := CreateOleObject('WScript.Network');
  User := Network.UserName;
  Domain := Network.UserDomain;
  Result := CompareText(Owner, Domain + '\' + User) = 0;
  if Pos('S-1-', Owner) = 1 then begin
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\cimv2');
    Account := Service.Get('Win32_UserAccount.Domain="' + Domain + '",Name="' + User + '"');
    Result := CompareText(Owner, Account.SID) = 0;
  end;
end;

// An older install keeps tasks that relaunch it every minute. Turn off (never create
// or delete) the ones that run from this folder; the app's first-run migration removes them.
procedure PauseTasksRunningFrom(Dir: String);
var
  Service, Tasks, Task, Actions, Action: Variant;
  I: Integer;
  Verb: String;
  Principal: Variant;
begin
  try
    Service := CreateOleObject('Schedule.Service');
    Service.Connect();
    Tasks := Service.GetFolder('\');
    Tasks := Tasks.GetTasks(1);
    for I := 1 to Tasks.Count do begin
      Task := Tasks.Item(I);
      if (CompareText(Task.Name, 'GroupchatSafetyWall') <> 0) and
         (CompareText(Task.Name, 'GroupchatSafetyWall-Tray') <> 0) then continue;
      Actions := Task.Definition;
      Principal := Actions.Principal;
      if not CurrentOwner(Principal.UserId) then continue;
      Actions := Actions.Actions;
      if Actions.Count <> 1 then continue;
      Action := Actions.Item(1);
      if CompareText(Task.Name, 'GroupchatSafetyWall') = 0 then Verb := 'scan' else Verb := 'tray';
      if (CompareText(Action.WorkingDirectory, Dir) = 0) and
         (CompareText(Action.Path, AddBackslash(Dir) + 'venv\Scripts\pythonw.exe') = 0) and
         (CompareText(Action.Arguments, '-I "' + AddBackslash(Dir) + 'main.py" ' + Verb) = 0) then begin
        Task.Enabled := False;
        if Verb = 'scan' then Task.Stop(0);
      end;
    end;
  except
  end;
end;

// The resident holds tray.lock throughout shutdown, including its child grace period.
function OpenExclusive(Name: String; Access, Sharing, Security, Disposition, Flags, Template: Cardinal): Integer;
  external 'CreateFileW@kernel32.dll stdcall';
function CloseExclusive(Handle: Integer): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

function TrayBusy(Dir: String): Boolean;
var
  Handle: Integer;
  Lock: String;
begin
  Lock := AddBackslash(Dir) + 'data\tray.lock';
  Result := FileExists(Lock);
  if not Result then exit;
  Handle := OpenExclusive(Lock, $80000000, 0, 0, 3, 0, 0);
  Result := Handle = -1;
  if not Result then CloseExclusive(Handle);
end;

function CloseResident(Dir: String): Boolean;
var
  Data, Text, Session: String;
  Raw: AnsiString;
  I: Integer;
begin
  Result := not TrayBusy(Dir);
  if Result then exit;
  Data := AddBackslash(Dir) + 'data\';
  if not LoadStringFromFile(Data + 'tray.json', Raw) then exit;
  Text := String(Raw);
  StringChangeEx(Text, ' ', '', True);
  I := Pos('"session":"', Text);
  if I = 0 then exit;
  Session := Copy(Text, I + Length('"session":"'), 32);
  if Length(Session) <> 32 then exit;
  for I := 1 to 32 do
    if Pos(Session[I], '0123456789abcdef') = 0 then exit;
  if not SaveStringToFile(Data + 'tray-quit.json',
    AnsiString('{"session":"' + Session + '","reason":"update"}'), False) then exit;
  if DirExists(AddBackslash(Dir) + 'runtime\webview2') then
    SaveStringToFile(Data + 'quit-tray', AnsiString(Session), False);
  for I := 1 to 100 do begin
    Sleep(200);
    Result := not TrayBusy(Dir);
    if Result then exit;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Dir, Parent, Command, OldFolder, Name, Owner: String;
  Raw: AnsiString;
begin
  Result := CustomMessage('Occupied');
  if ExpandConstant('{param:UPDATEFROM|}') <> '' then begin
    Dir := ExpandConstant('{param:UPDATEFROM|}');
    if not FileExists(AddBackslash(Dir) + 'installed_commit.txt') or
       not FileExists(AddBackslash(Dir) + 'main.py') then exit;
    WizardForm.DirEdit.Text := Dir;
  end else if WizardSilent then begin
    if not ResolveFolder then exit;
  end;
  Dir := WizardDirValue;
  if not Available(Dir) then exit;
  Parent := Dir;
  repeat
    if DirExists(Parent) then
      if (Attributes(Parent) and $400) <> 0 then exit;
    Dir := Parent;
    Parent := ExtractFileDir(Dir);
  until Parent = Dir;
  Dir := WizardDirValue;
  if DirExists(Dir) then begin
    if not OwnTree(Dir) then begin
      if Installed(Dir) then Result := CustomMessage('Linked');
      exit;
    end;
    Versions := '';
    if Installed(Dir) then begin
      if FileExists(AddBackslash(Dir) + 'venv\Scripts\pythonw.exe') then PauseTasksRunningFrom(Dir);
      if not CloseResident(Dir) then begin
        Result := CustomMessage('Running');
        exit;
      end;
      if LoadStringFromFile(AddBackslash(Dir) + 'runtime\portable.json', Raw) then begin
        Versions := String(Raw);
        StringChangeEx(Versions, ' ', '', True);
      end;
      // Preserve the verified legacy basename before [Registry] replaces the command.
      OldFolder := ExpandConstant('{localappdata}\ProjectUta\DotBridge\Uninstall');
      if not SaveStringToFile(AddBackslash(Dir) + '.legacy-upgrade', '1', False) then exit;
      if not RegQueryStringValue(HKCU, '{#AppKey}', 'DotBridgeRoot', Owner) then
        RegQueryStringValue(HKCU, '{#AppKey}', 'InstallLocation', Owner);
      if (CompareText(RemoveBackslashUnlessRoot(Owner), Dir) = 0) and
         RegQueryStringValue(HKCU, '{#AppKey}', 'UninstallString', Command) then begin
        Command := RemoveQuotes(Command);
        Name := ExtractFileName(Command);
        if (CompareText(ExtractFileDir(Command), OldFolder) = 0) and
           (Pos('unins', Lowercase(Name)) = 1) and (CompareText(ExtractFileExt(Name), '.exe') = 0) then
          if not SaveStringToFile(AddBackslash(Dir) + '.legacy-uninstaller', AnsiString(Name), False) then exit;
      end;
    end;
  end;
  Result := '';
end;
