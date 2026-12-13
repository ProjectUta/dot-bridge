# Dot Bridge

[中文](#zh) · [English](#en) · [日本語](#ja)

## zh

从 [最新 Release](https://github.com/ProjectUta/dot-bridge/releases/latest/download/INSTALL-WITH-AI.md) 下载已填好版本和校验值的文件。把下面整段复制给 Claude、Codex 或 Antigravity。

```text
请帮我安装 Dot Bridge。安装期间安全墙尚未生效。每个确认窗口都等我亲自点击。
只从这个官方 Release 地址下载，保存为 dot-bridge-{{VERSION}}.zip：
{{URL}}
解压前按系统核对 SHA-256，只用对应的一行命令。
Windows PowerShell
if ((Get-FileHash -Algorithm SHA256 -LiteralPath '.\dot-bridge-{{VERSION}}.zip').Hash -ne '{{SHA256}}') { throw 'SHA-256 mismatch' }
macOS
printf '%s  %s\n' '{{SHA256}}' 'dot-bridge-{{VERSION}}.zip' | shasum -a 256 -c -
核对通过后解压到新文件夹，进入该文件夹，只运行对应的安装脚本。
Windows  powershell -ExecutionPolicy Bypass -File .\install_windows.ps1
macOS    bash install_mac.sh
不要更改 PATH 或其他系统设置，不要安装其他软件。
任何步骤出错或校验不符，立即停下，把输出给我看。
```

## en

Get the file with the version and checksum from the [latest Release](https://github.com/ProjectUta/dot-bridge/releases/latest/download/INSTALL-WITH-AI.md). Copy the whole block to Claude, Codex or Antigravity.

```text
Help me install Dot Bridge. The safety wall is not active yet. Let me click every confirmation myself.
Download only from this official Release URL and save as dot-bridge-{{VERSION}}.zip:
{{URL}}
Before extracting, verify SHA-256 with the command for my system.
Windows PowerShell
if ((Get-FileHash -Algorithm SHA256 -LiteralPath '.\dot-bridge-{{VERSION}}.zip').Hash -ne '{{SHA256}}') { throw 'SHA-256 mismatch' }
macOS
printf '%s  %s\n' '{{SHA256}}' 'dot-bridge-{{VERSION}}.zip' | shasum -a 256 -c -
Only if it matches, extract into a new folder, enter it and run only the installer for my system.
Windows  powershell -ExecutionPolicy Bypass -File .\install_windows.ps1
macOS    bash install_mac.sh
Do not change PATH or other system settings or install other software.
On any error or hash mismatch, stop immediately and show me the output.
```

## ja

[最新の Release](https://github.com/ProjectUta/dot-bridge/releases/latest/download/INSTALL-WITH-AI.md) からバージョンとハッシュ値が入ったファイルを入手し、以下をまとめて Claude、Codex、Antigravity のいずれかに貼り付けてください。

```text
Dot Bridge のインストールを手伝ってください。インストール中はまだ安全ウォールが無効です。確認画面では毎回、私がクリックするまで待ってください。
ダウンロード元は次の公式 Release URL だけです。dot-bridge-{{VERSION}}.zip として保存してください。
{{URL}}
展開する前に、私の OS に合うコマンドで SHA-256 を照合してください。
Windows PowerShell
if ((Get-FileHash -Algorithm SHA256 -LiteralPath '.\dot-bridge-{{VERSION}}.zip').Hash -ne '{{SHA256}}') { throw 'SHA-256 mismatch' }
macOS
printf '%s  %s\n' '{{SHA256}}' 'dot-bridge-{{VERSION}}.zip' | shasum -a 256 -c -
一致した場合だけ新しいフォルダに展開し、そこに移動して該当するインストーラーだけを実行してください。
Windows  powershell -ExecutionPolicy Bypass -File .\install_windows.ps1
macOS    bash install_mac.sh
PATH や他のシステム設定を変更したり、他のソフトをインストールしたりしないでください。
エラーやハッシュの不一致があれば、すぐに中止して出力を見せてください。
```
