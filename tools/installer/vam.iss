; Video Archive Manager — Windows installer (Inno Setup 6).
;
; The same folder as the portable zip, installed: Start-menu entries, an
; optional desktop icon and start-at-sign-in, and an entry in 新增或移除程式.
; Built by tools/build_portable.py --installer, which passes the defines below.
;
; Per user, no administrator rights: data\ lives inside the program folder
; (as in the zip), so the folder must be writable by the user — which rules
; out Program Files. %LOCALAPPDATA%\Programs is where per-user programs go.
;
; AppId must stay the same forever: it is how a newer setup finds the old
; install, and core/updater.py (INSTALLER_KEY) writes the new version into
; this entry after updating from the settings page.
;
; The Chinese wizard texts are Inno Setup's own unofficial translations
; (issrc tag is-6_7_3, Files/Languages/Unofficial/); messages they lack
; appear in English.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #error SourceDir is required (the unpacked portable folder)
#endif
#ifndef OutputDir
  #define OutputDir "."
#endif
#ifndef OutputName
  #define OutputName "VAM-" + AppVersion + "-windows-x64-setup"
#endif

[Setup]
AppId={{7C1E5A9B-3D4F-4E8A-9B2C-6A1D0F3E5B74}
AppName=Video Archive Manager
AppVersion={#AppVersion}
AppVerName=Video Archive Manager {#AppVersion}
AppPublisher=Video Archive Manager
AppPublisherURL=https://github.com/lawlint312/Video-Archive-Manager
AppSupportURL=https://github.com/lawlint312/Video-Archive-Manager/issues
AppUpdatesURL=https://github.com/lawlint312/Video-Archive-Manager/releases
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\Video Archive Manager
DefaultGroupName=Video Archive Manager
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename={#OutputName}
#ifdef IconFile
SetupIconFile={#IconFile}
#endif
UninstallDisplayIcon={app}\vam.ico
UninstallDisplayName=Video Archive Manager
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=auto
; VAM is stopped by the code below, by path; the Restart Manager would ask
; about every python.exe on the machine
CloseApplications=no
SetupLogging=yes

[Languages]
Name: "chinesetraditional"; MessagesFile: "ChineseTraditional.isl"
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
chinesetraditional.StartVam=啟動 VAM
chinesetraditional.StopVam=停止 VAM
chinesetraditional.StatusVam=VAM 狀態
chinesetraditional.Guide=使用說明
chinesetraditional.Autostart=登入 Windows 時自動在背景啟動 VAM：
chinesetraditional.AutostartLocal=只有這台電腦能連（http://localhost:8301）
chinesetraditional.AutostartLan=家裡其他裝置也能連（區域網路）
chinesetraditional.DeleteData=要一併刪除 VAM 的資料嗎？%n%n%1%n%n裡面是帳號、設定、看過／最愛、片名與記錄。你的影片與照片不在這裡，不會被刪除。%n%n選「否」會保留它，重新安裝到同一個位置就能繼續使用。
chinesesimplified.StartVam=启动 VAM
chinesesimplified.StopVam=停止 VAM
chinesesimplified.StatusVam=VAM 状态
chinesesimplified.Guide=使用说明
chinesesimplified.Autostart=登录 Windows 时自动在后台启动 VAM：
chinesesimplified.AutostartLocal=只有这台电脑能访问（http://localhost:8301）
chinesesimplified.AutostartLan=家里其他设备也能访问（局域网）
chinesesimplified.DeleteData=要一并删除 VAM 的数据吗？%n%n%1%n%n里面是账号、设置、看过／收藏、片名与记录。你的视频与照片不在这里，不会被删除。%n%n选择“否”会保留它，重新安装到同一位置即可继续使用。
english.StartVam=Start VAM
english.StopVam=Stop VAM
english.StatusVam=VAM status
english.Guide=Guide
english.Autostart=Start VAM in the background when signing in to Windows:
english.AutostartLocal=Only this computer can connect (http://localhost:8301)
english.AutostartLan=Other devices at home can connect too (local network)
english.DeleteData=Also delete VAM's data?%n%n%1%n%nIt holds the accounts, settings, watched/favourites, titles and logs. Your videos and photos are not in it and are not deleted.%n%nChoose No to keep it: installing to the same place again carries on where you left off.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "{cm:Autostart}"; GroupDescription: "{cm:Autostart}"; Flags: unchecked
Name: "autostart\local"; Description: "{cm:AutostartLocal}"; Flags: exclusive
Name: "autostart\lan"; Description: "{cm:AutostartLan}"; Flags: exclusive unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
#ifdef IconFile
Source: "{#IconFile}"; DestDir: "{app}"; DestName: "vam.ico"; Flags: ignoreversion
#endif

[Icons]
Name: "{group}\Video Archive Manager"; Filename: "{app}\start.bat"; WorkingDir: "{app}"; IconFilename: "{app}\vam.ico"
Name: "{group}\{cm:StopVam}"; Filename: "{app}\stop.bat"; WorkingDir: "{app}"
Name: "{group}\{cm:StatusVam}"; Filename: "{app}\status.bat"; WorkingDir: "{app}"
Name: "{group}\{cm:Guide}"; Filename: "{app}\使用說明.txt"
Name: "{group}\{cm:UninstallProgram,Video Archive Manager}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Video Archive Manager"; Filename: "{app}\start.bat"; WorkingDir: "{app}"; IconFilename: "{app}\vam.ico"; Tasks: desktopicon
Name: "{userstartup}\Video Archive Manager"; Filename: "{app}\start-hidden.vbs"; WorkingDir: "{app}"; Tasks: autostart\local
Name: "{userstartup}\Video Archive Manager"; Filename: "{app}\start-lan-hidden.vbs"; WorkingDir: "{app}"; Tasks: autostart\lan

[Run]
Filename: "{app}\start.bat"; WorkingDir: "{app}"; Description: "{cm:StartVam}"; Flags: postinstall nowait skipifsilent shellexec

[UninstallDelete]
; what the program made or an update brought (the uninstaller only knows the
; files this setup copied); data\ is asked about below
Type: filesandordirs; Name: "{app}\backend"
Type: filesandordirs; Name: "{app}\frontend"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\ffmpeg"
Type: filesandordirs; Name: "{app}\licenses"
Type: filesandordirs; Name: "{app}\tools"
Type: filesandordirs; Name: "{app}\wheels"
Type: filesandordirs; Name: "{app}\ai-packages"
Type: filesandordirs; Name: "{app}\cache"
Type: filesandordirs; Name: "{app}\data\update"
Type: files; Name: "{app}\*.bat"
Type: files; Name: "{app}\*.vbs"
Type: files; Name: "{app}\*.md"
Type: files; Name: "{app}\*.txt"
Type: files; Name: "{app}\VERSION"
Type: files; Name: "{app}\LICENSE"
Type: dirifempty; Name: "{app}"

[Code]
// Everything running from the install folder: the server (python\python.exe)
// and any ffmpeg it started. By path, not by port — 8301 may be taken by
// something else, and another VAM elsewhere on the machine is not ours.
procedure StopVam(Dir: String);
var
  Rc: Integer;
begin
  if not DirExists(Dir) then exit;
  StringChangeEx(Dir, '''', '''''', True);
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
       '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "Get-Process | ' +
       'Where-Object { $_.Path -and $_.Path.StartsWith(''' + Dir + '\'', ''OrdinalIgnoreCase'') } | ' +
       'Stop-Process -Force; Start-Sleep -Seconds 1"',
       '', SW_HIDE, ewWaitUntilTerminated, Rc);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopVam(ExpandConstant('{app}'));
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data: String;
begin
  if CurUninstallStep = usUninstall then
    StopVam(ExpandConstant('{app}'));
  if CurUninstallStep = usPostUninstall then
  begin
    Data := ExpandConstant('{app}\data');
    if DirExists(Data) then
      if SuppressibleMsgBox(FmtMessage(CustomMessage('DeleteData'), [Data]),
                            mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      begin
        DelTree(Data, True, True, True);
        RemoveDir(ExpandConstant('{app}'));
      end;
  end;
end;
