; Built by release.py --setup-exe <ISCC.exe>. Keep compiler and language files together.
#if Ver != EncodeVer(6, 7, 4)
  #error Use Inno Setup 6.7.4
#endif

[Setup]
AppId=ProjectUta.DotBridge
AppName=Dot Bridge
AppVersion={#AppVersion}
AppPublisher=ProjectUta
PrivilegesRequired=lowest
WizardStyle=modern
DisableWelcomePage=no
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
CreateAppDir=no
Uninstallable=yes
UninstallLogMode=overwrite
UninstallDisplayName=Dot Bridge
UninstallFilesDir={localappdata}\ProjectUta\DotBridge\Uninstall
OutputBaseFilename=DotBridge-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
CloseApplications=no

[Languages]
; English first: when the system language matches none of these, Setup uses the first one, and Setup's
; language becomes the app's language on a new installation. The app falls back to English too.
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "zhCN"; MessagesFile: "compiler:Default.isl,ChineseSimplified.isl"
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"

[CustomMessages]
zhCN.Location=安装位置
en.Location=Installation folder
ja.Location=インストール先
zhCN.Choose=选择 Dot Bridge 安装目录
en.Choose=Choose where to install Dot Bridge
ja.Choose=Dot Bridge のインストール先を選んでください
zhCN.Upgrade=将在原位置升级 %1
en.Upgrade=Dot Bridge will be upgraded in place at %1
ja.Upgrade=現在の場所でアップグレードします %1
zhCN.Options=安装选项
en.Options=Installation options
ja.Options=インストールオプション
zhCN.Runtime=如有需要，将下载并校验 Dot Bridge 专用的 Python。
en.Runtime=Setup will download and verify a private Python if needed.
ja.Runtime=必要に応じて専用の Python をダウンロードして検証します。
zhCN.Tray=开机时启动 Dot Bridge
en.Tray=Start Dot Bridge at sign-in
ja.Tray=サインイン時に Dot Bridge を起動する
zhCN.DesktopShortcut=在桌面放快捷方式
en.DesktopShortcut=Create a desktop shortcut
ja.DesktopShortcut=デスクトップにショートカットを作成する
zhCN.Wait=正在安装 Dot Bridge，可能需要几分钟。
en.Wait=Installing Dot Bridge. This may take a few minutes.
ja.Wait=Dot Bridge をインストールしています。数分かかることがあります。
zhCN.Failed=安装失败。%1%n日志文件 %2
en.Failed=Installation failed. %1%nLog file %2
ja.Failed=インストールに失敗しました。%1%nログファイル %2
zhCN.Launch=启动 Dot Bridge
en.Launch=Launch Dot Bridge
ja.Launch=Dot Bridge を起動する
zhCN.Retry=重试
en.Retry=Retry
ja.Retry=再試行
zhCN.OpenLog=打开日志
en.OpenLog=Open log
ja.OpenLog=ログを開く
zhCN.Downgrade=检测到较新版本。确认降级吗？
en.Downgrade=A newer version is installed. Downgrade?
ja.Downgrade=新しいバージョンが入っています。ダウングレードしますか？
zhCN.Remove=同时删除 %1 中的程序、配置、数据和本安装的 API 密钥吗？默认保留这些项目、Claude SessionStart hooks 和 BRIDGE_ME。共享 gh 登录与外部工作目录始终保留。选择“是”后须输入完整路径确认。此操作不会通知群组。
en.Remove=Also delete the program, configuration, data and API keys for %1? By default these items, Claude SessionStart hooks and BRIDGE_ME are kept. Shared gh login and external work folders are always kept. If you choose Yes, type the full path to confirm. Groups will not be notified.
ja.Remove=%1 のプログラム、構成、データと専用の API キーも削除しますか？既定ではこれらと Claude の SessionStart フック、BRIDGE_ME を残します。共有 gh ログインと外部作業フォルダーも残ります。「はい」の場合はフルパスを入力して確認します。グループには通知しません。
en.Incomplete=Dot Bridge is installed at %1. Windows could not finish registering the uninstaller. Run Setup again to repair the Apps entry.
zhCN.Incomplete=Dot Bridge 已安装在 %1。Windows 未完成卸载程序登记，请重新运行安装程序修复应用列表。
ja.Incomplete=Dot Bridge は %1 にインストールされました。アンインストーラーの登録に失敗したため、セットアップを再実行してください。
zhCN.RemoveFailed=卸载未完成。请检查安装目录并重试。
en.RemoveFailed=Uninstall did not finish. Check the installation folder and try again.
ja.RemoveFailed=アンインストールが完了しませんでした。インストール先を確認して再試行してください。

[Files]
Source: "run-setup.ps1"; Flags: dontcopy
Source: "{#Bundle}"; DestName: "release.zip"; Flags: dontcopy nocompression

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectUta.DotBridge_is1"; ValueType: string; ValueName: "DotBridgeRoot"; ValueData: "{code:InstallPath}"; Flags: uninsdeletevalue; AfterInstall: InstallPayload

[Run]
Filename: "{code:PythonWindow}"; Parameters: "{code:LaunchArgs}"; WorkingDir: "{code:InstallPath}"; Description: "{cm:Launch}"; Flags: postinstall nowait skipifsilent

[Code]
var
  Location: TInputDirWizardPage;
  Options: TInputOptionWizardPage;
  Progress: TOutputProgressWizardPage;
  Upgrade, PendingChoice, AllowDowngrade, PayloadInstalled, Finished: Boolean;
  Phase: Integer;
  Backend, LogFile: String;

function PowerShell: String;
begin
  if IsWin64 then
    Result := ExpandConstant('{sysnative}\WindowsPowerShell\v1.0\powershell.exe')
  else
    Result := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
end;

function InstallPath(Param: String): String;
begin
  Result := RemoveBackslashUnlessRoot(Trim(Location.Values[0]));
end;

function PythonWindow(Param: String): String;
begin
  Result := InstallPath('') + '\venv\Scripts\pythonw.exe';
end;

function LaunchArgs(Param: String): String;
begin
  Result := '-I "' + InstallPath('') + '\install_snapshot.py" --launch "' + InstallPath('') + '"';
end;

procedure OnOutput(const S: String; const Error, FirstLine: Boolean);
begin
  if Pos('PHASE ', S) = 1 then begin
    Phase := Phase + 1;
    Progress.SetText(Copy(S, 7, Length(S)), InstallPath(''));
    Progress.SetProgress(Phase, 6);
  end;
end;

function RunInstaller(Args: String; var Lines: TArrayOfString): String;
var
  ExitCode, Choice, I: Integer;
  Started: Boolean;
  Reply, Reason: String;
begin
  Reply := ExpandConstant('{tmp}\result.txt');
  repeat
    DeleteFile(Reply);
    SetArrayLength(Lines, 0);
    Phase := 0;
    Started := ExecAndLogOutput(PowerShell, '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
      ExpandConstant('{tmp}\run-setup.ps1') + '" -LogFile "' + LogFile + '" ' + Args,
      ExpandConstant('{tmp}'), SW_HIDE, ewWaitUntilTerminated, ExitCode, @OnOutput);
    LoadStringsFromFile(Reply, Lines);
    Result := '';
    if Started and (ExitCode = 0) then exit;
    Reason := '';
    for I := 0 to GetArrayLength(Lines) - 1 do Reason := Reason + Lines[I] + #13#10;
    if Reason = '' then Reason := SysErrorMessage(ExitCode);
    Result := FmtMessage(CustomMessage('Failed'), [Reason, LogFile]);
    if WizardSilent then exit;
    repeat
      Choice := TaskDialogMsgBox('Dot Bridge', Result, mbError, MB_YESNOCANCEL, [CustomMessage('Retry'), CustomMessage('OpenLog')], IDYES);
      if Choice = IDNO then
        Exec(ExpandConstant('{sys}\notepad.exe'), '"' + LogFile + '"', '', SW_SHOW, ewNoWait, ExitCode);
    until Choice <> IDNO;
  until Choice <> IDYES;
end;

procedure InitializeWizard;
var
  Lines: TArrayOfString;
  Error, Prompt, ExpectedRoot: String;
begin
  LogFile := AddBackslash(GetEnv('TEMP')) + 'DotBridge-Setup-' +
    GetDateTimeString('yyyymmdd-hhnnss', '-', '-') + '.log';
  ExtractTemporaryFile('run-setup.ps1');
  ExtractTemporaryFile('release.zip');
  { The installer speaks Setup's language; a new installation also saves it for the app. }
  Error := RunInstaller('-Detect -Language ' + ActiveLanguage, Lines);
  if Error <> '' then RaiseException(Error);
  if GetArrayLength(Lines) < 9 then
    RaiseException(FmtMessage(CustomMessage('Failed'), ['-Detect', LogFile]));
  if GetArrayLength(Lines) > 4 then
    if Lines[4] <> '' then MsgBox(Lines[4], mbInformation, MB_OK);
  Upgrade := Lines[0] = '1';
  { In-app updates may never fall through to a fresh install or a different root. }
  ExpectedRoot := ExpandConstant('{param:UPDATEFROM|}');
  if (ExpectedRoot <> '') and ((not Upgrade) or (CompareText(ExpectedRoot, Lines[1]) <> 0)) then
    RaiseException(CustomMessage('Choose'));
  Backend := Lines[2];
  PendingChoice := Lines[6] = '1';
  if GetArrayLength(Lines) > 7 then
    if Lines[7] <> '' then begin
      if SuppressibleMsgBox(CustomMessage('Downgrade') + #13#10 + Lines[7],
          mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) <> IDYES then Abort;
      AllowDowngrade := True;
    end;
  Prompt := CustomMessage('Choose');
  if Upgrade then Prompt := FmtMessage(CustomMessage('Upgrade'), [Lines[1]]);
  Location := CreateInputDirPage(wpWelcome, CustomMessage('Location'), CustomMessage('Choose'),
    Prompt, False, '');
  Location.Add('');
  if Upgrade then begin
    Location.Values[0] := Lines[1];
    Location.Edits[0].ReadOnly := True;
    Location.Buttons[0].Enabled := False;
  end else Location.Values[0] := ExpandConstant('{localappdata}\GroupchatSafetyWall');
  Options := CreateInputOptionPage(Location.ID, CustomMessage('Options'), 'Dot Bridge',
    CustomMessage('Runtime') + #13#10 + Lines[5], False, False);
  Options.Add(CustomMessage('Tray'));
  Options.Add(CustomMessage('DesktopShortcut'));
  Options.Values[0] := (not Upgrade) or (Lines[3] = '1');
  { A silent in-app update keeps these initial values. An upgrade keeps the desktop shortcut only where
    -Detect reports it as still chosen; installations from before the desktop shortcut (0.10.1 and
    earlier) never had one. }
  Options.Values[1] := (not Upgrade) or (Lines[8] = '1');
  Progress := CreateOutputProgressPage('Dot Bridge', CustomMessage('Wait'));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if (Length(InstallPath('')) <= 3) or (Pos('"', InstallPath('')) > 0) then
    Result := CustomMessage('Choose');
end;

{ Run inside Inno's installation step, after it has written the binding.
  Abort here rolls back the Inno entries as well as the child's own rollback. }
procedure InstallPayload;
var
  Lines: TArrayOfString;
  Args, Error, Bound: String;
begin
  if not RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectUta.DotBridge_is1',
      'DotBridgeRoot', Bound) or (CompareText(Bound, InstallPath('')) <> 0) then
    RaiseException(CustomMessage('Choose'));
  { run-setup.ps1 forwards these arguments to the extracted install_windows.ps1. }
  Args := '-InstallDir "' + InstallPath('') + '" -Language ' + ActiveLanguage;
  { Let the installer resolve an unknown choice or preserve a saved skip on upgrade. }
  if (not Upgrade) or ((Backend <> '') and (Backend <> 'none')) then begin
    Args := Args + ' -Backend ' + Backend;
    if PendingChoice then Args := Args + ' -PendingChoice';
  end;
  if AllowDowngrade then Args := Args + ' -AllowDowngrade';
  if Options.Values[0] then Args := Args + ' -Tray' else Args := Args + ' -NoTray';
  if Options.Values[1] then Args := Args + ' -DesktopShortcut' else Args := Args + ' -NoDesktopShortcut';
  Progress.Show;
  try
    Progress.SetText(InstallPath(''), '');
    Progress.SetProgress(0, 6);
    Error := RunInstaller(Args, Lines);
    if Error <> '' then begin
      Log(Error);
      Abort;
    end;
    PayloadInstalled := True;
    Progress.SetProgress(6, 6);
  finally
    Progress.Hide;
  end;
end;

procedure CurStepChanged(Step: TSetupStep);
begin
  if Step = ssPostInstall then Finished := True;
end;

procedure DeinitializeSetup;
begin
  if PayloadInstalled and not Finished then
    SuppressibleMsgBox(FmtMessage(CustomMessage('Incomplete'), [InstallPath('')]), mbError, MB_OK, IDOK);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Root, Current, Args, Command: String;
  ExitCode, Choice, ShowMode: Integer;
begin
  if Step <> usUninstall then exit;
  if not RegQueryStringValue(HKCU, 'Software\ProjectUta\DotBridge', 'InstallDir', Current) then
    RaiseException(CustomMessage('RemoveFailed'));
  if not RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectUta.DotBridge_is1',
      'DotBridgeRoot', Root) or (CompareText(Current, Root) <> 0) then
    RaiseException(CustomMessage('RemoveFailed'));
  if not RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectUta.DotBridge_is1',
      'UninstallString', Command) or
      (CompareText(RemoveQuotes(Command), ExpandConstant('{uninstallexe}')) <> 0) then
    RaiseException(CustomMessage('RemoveFailed'));
  if (Root = '') or (Pos('"', Root) > 0) or not FileExists(Root + '\.safety-wall-install') then
    RaiseException(CustomMessage('RemoveFailed'));
  Choice := SuppressibleMsgBox(FmtMessage(CustomMessage('Remove'), [Root]),
    mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO);
  Args := '-NoProfile -ExecutionPolicy Bypass ';
  ShowMode := SW_HIDE;
  if Choice = IDNO then Args := Args + '-NonInteractive ';
  Args := Args + '-File "' + Root + '\uninstall_windows.ps1" -InstallDir "' + Root + '" -NoNotify -FromApps -Language ' + ActiveLanguage;
  if Choice = IDYES then begin
    Args := Args + ' -RemoveFiles';
    ShowMode := SW_SHOW;
  end;
  if not Exec(PowerShell, Args, ExpandConstant('{tmp}'), ShowMode, ewWaitUntilTerminated, ExitCode)
    or (ExitCode <> 0) then RaiseException(CustomMessage('RemoveFailed'));
end;
