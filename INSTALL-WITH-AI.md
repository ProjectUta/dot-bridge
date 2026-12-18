# Dot Bridge

[中文](#zh) · [English](#en) · [日本語](#ja)

## zh

从 [最新 Release](https://github.com/ProjectUta/dot-bridge/releases/latest/download/INSTALL-WITH-AI.md) 下载已填好版本和校验值的文件。把下面整段复制给 Claude、Codex 或 Antigravity。

```text
请逐步帮我安装 Dot Bridge。每次只问一个问题，等我回答再继续。从一开始就遵守第 6 步。Windows 也可以改用官方 exe。
1. 问我使用 Windows 还是 macOS。先不要假定安装状态。只从下面的官方 Release 地址下载为 dot-bridge-{{VERSION}}.zip，解压前用对应的命令核对 SHA-256。
{{URL}}
Windows PowerShell
if ((Get-FileHash -Algorithm SHA256 -LiteralPath '.\dot-bridge-{{VERSION}}.zip').Hash -ne '{{SHA256}}') { throw 'SHA-256 mismatch' }
macOS
printf '%s  %s\n' '{{SHA256}}' 'dot-bridge-{{VERSION}}.zip' | shasum -a 256 -c -
仅在校验通过后解压到新文件夹并进入。只运行对应的安装脚本，先做只读检测。
Windows  powershell -ExecutionPolicy Bypass -File .\install_windows.ps1 -Detect
macOS    bash install_mac.sh --detect
2. 已安装时告诉我目录、版本（优先 version，其次 commit）和后端，问“在原位置升级吗？”不同意就停止。未安装时问安装位置，默认 Windows 为 %LOCALAPPDATA%\GroupchatSafetyWall，macOS 为 ~/groupchat-safety-wall。
3. 问我选择 Claude (claude)、Codex (codex)、Antigravity (agy) 还是先跳过 (none)。跳过时不做 AI 分析，本地检查仍运行。也可选 api-openai、api-anthropic、api-gemini。升级明确提供“保留当前设置”。选择保留时从第 5 步的命令中省略 -Backend <backend> 或 --backend <backend>，保留尚未确认的选择。
4. 问我登录系统时是否启动 Dot Bridge。首次默认开启，升级默认沿用检测到的 tray。
5. 汇总系统、版本、位置、后端和登录时启动的选择，说明安装器会按需下载私有 Python 和依赖。说明 Dot Bridge 运行时每分钟后台扫描、退出后不扫描，报告继承的 SAFETY_WALL_PYTHON 路径，设置未知或冲突立即停止。等我明确确认后才非交互运行下方对应命令。用已确认的绝对路径和后端替换占位符，-Tray 一组开关只保留一个，去掉括号和竖线。
Windows  powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File .\install_windows.ps1 -InstallDir "<dir>" -Backend <backend> (-Tray | -NoTray) -InstallPython -OpenWizard
macOS    bash install_mac.sh --install-dir "<dir>" --backend <backend> (--tray | --no-tray) --open-wizard </dev/null
6. 系统确认、引导、登录和密钥输入都由我亲自完成。不要索取秘密。任何报错或校验不符，立即停止，把输出给我看。不要更改 PATH 或其他系统设置，不要安装其他软件。
7. 未完成设置时确认安装引导窗口已打开，告诉我其余步骤在窗口里完成。若启动失败，展示原始提示。
```

## en

Get the file with the version and checksum from the [latest Release](https://github.com/ProjectUta/dot-bridge/releases/latest/download/INSTALL-WITH-AI.md). Copy the whole block to Claude, Codex or Antigravity.

```text
Help me install Dot Bridge step by step. Ask one question at a time and wait for my answer. Apply step 6 throughout. On Windows I can also use the official exe.
1. Ask whether I use Windows or macOS. Do not assume installation status. Download only from this official Release URL as dot-bridge-{{VERSION}}.zip and verify SHA-256 before extraction using the matching command.
{{URL}}
Windows PowerShell
if ((Get-FileHash -Algorithm SHA256 -LiteralPath '.\dot-bridge-{{VERSION}}.zip').Hash -ne '{{SHA256}}') { throw 'SHA-256 mismatch' }
macOS
printf '%s  %s\n' '{{SHA256}}' 'dot-bridge-{{VERSION}}.zip' | shasum -a 256 -c -
Only on a match, extract into a new folder and enter it. Run only the matching installer, first in read-only detection mode.
Windows  powershell -ExecutionPolicy Bypass -File .\install_windows.ps1 -Detect
macOS    bash install_mac.sh --detect
2. If installed, tell me the folder, version (version, then commit) and backend. Ask “Upgrade in place?” Stop if I decline. For a fresh install ask where to install. Defaults are %LOCALAPPDATA%\GroupchatSafetyWall on Windows and ~/groupchat-safety-wall on macOS.
3. Ask which backend to use. Offer Claude (claude), Codex (codex), Antigravity (agy) or skip for now (none). Skipping disables AI analysis and keeps local checks. Also offer api-openai, api-anthropic, api-gemini and, for upgrades, “Keep current”. For that choice omit -Backend <backend> or --backend <backend> from step 5 so a pending decision stays pending.
4. Ask whether Dot Bridge starts at sign-in. Default to on for a fresh install or the detected tray setting on upgrade.
5. Summarize the OS, version, folder, backend and start-at-sign-in choice. Explain that setup may fetch private Python and dependencies. Disclose background scans every minute while Dot Bridge is running (none after quitting it) and any inherited SAFETY_WALL_PYTHON path. Stop on unknown or conflicting settings. Wait for my explicit confirmation before running the matching non-interactive command. Substitute the absolute folder and backend, keeping exactly one tray flag without parentheses or pipe.
Windows  powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File .\install_windows.ps1 -InstallDir "<dir>" -Backend <backend> (-Tray | -NoTray) -InstallPython -OpenWizard
macOS    bash install_mac.sh --install-dir "<dir>" --backend <backend> (--tray | --no-tray) --open-wizard </dev/null
6. Leave OS prompts, wizard choices, sign-in and secrets to me. Never ask for a key or code. On any error or hash mismatch, stop immediately and show me the output. Do not change PATH or other system settings or install other software.
7. If setup is incomplete, confirm that the setup wizard opened and tell me to finish in that window. If it failed to open, show the original message.
```

## ja

[最新の Release](https://github.com/ProjectUta/dot-bridge/releases/latest/download/INSTALL-WITH-AI.md) からバージョンとハッシュ値が入ったファイルを入手し、以下をまとめて Claude、Codex、Antigravity のいずれかに貼り付けてください。

```text
Dot Bridge のインストールを手伝ってください。一度に一つだけ質問し、私の回答を待ってから次に進んでください。最初から手順 6 を守ってください。Windows では公式の exe も選べます。
1. Windows と macOS のどちらを使っているか聞いてください。導入状況は検出結果で判断してください。次の公式 Release URL からのみ dot-bridge-{{VERSION}}.zip としてダウンロードし、展開前に該当するコマンドで SHA-256 を照合してください。
{{URL}}
Windows PowerShell
if ((Get-FileHash -Algorithm SHA256 -LiteralPath '.\dot-bridge-{{VERSION}}.zip').Hash -ne '{{SHA256}}') { throw 'SHA-256 mismatch' }
macOS
printf '%s  %s\n' '{{SHA256}}' 'dot-bridge-{{VERSION}}.zip' | shasum -a 256 -c -
一致した場合だけ新しいフォルダに展開し、そこに移動してください。実行するのは対応するインストーラーだけです。まず読み取り専用で検出してください。
Windows  powershell -ExecutionPolicy Bypass -File .\install_windows.ps1 -Detect
macOS    bash install_mac.sh --detect
2. インストール済みなら場所、バージョン（version 優先、次に commit）、バックエンドを伝え、「同じ場所でアップグレードしますか？」と聞き、断ったら中止してください。新規なら場所を聞いてください。既定は Windows が %LOCALAPPDATA%\GroupchatSafetyWall、macOS が ~/groupchat-safety-wall です。
3. Claude (claude)、Codex (codex)、Antigravity (agy)、今はスキップ (none) のどれにするか聞いてください。スキップすると AI 分析を行わず、ローカルチェックは続きます。api-openai、api-anthropic、api-gemini、更新時は「現在の設定を維持」も選べます。維持する場合は手順 5 の -Backend <backend> または --backend <backend> を省略し、未確定の選択は保留にします。
4. ログイン時に Dot Bridge を起動するか聞いてください。新規ならオン、更新時は検出した tray の値を既定にします。
5. OS、バージョン、場所、バックエンド、ログイン時に起動するかをまとめ、必要に応じて専用 Python と依存パッケージを取得することを説明してください。Dot Bridge の動作中は毎分バックグラウンドでスキャンし、終了後はスキャンしないことと SAFETY_WALL_PYTHON の継承値を説明し、設定不明や矛盾があれば中止してください。私が明示的に承認してから、絶対パスとバックエンドを置き換え、括弧と縦線を外してトレイの指定を一つだけ残し、対応するコマンドを非対話で実行してください。
Windows  powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File .\install_windows.ps1 -InstallDir "<dir>" -Backend <backend> (-Tray | -NoTray) -InstallPython -OpenWizard
macOS    bash install_mac.sh --install-dir "<dir>" --backend <backend> (--tray | --no-tray) --open-wizard </dev/null
6. OS の確認、ウィザード、ログイン、秘密情報の入力は私に任せてください。エラーやハッシュの不一致があれば直ちに中止し、出力を見せてください。PATH や他のシステム設定を変更したり、他のソフトをインストールしたりしないでください。
7. 設定未完了ならセットアップウィザードが開いたことを確認し、残りはその画面で進めるよう伝えてください。起動に失敗したら元のメッセージを見せてください。
```
