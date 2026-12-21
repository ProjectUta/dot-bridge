# Dot Bridge {{VERSION}}

## zh

```text
先问我用 Windows 还是 macOS。运行前核对 SHA-256，不匹配立即停止。不要索取密钥或验证码，登录由我完成。
Windows：请确认目录，用官方 Setup 安装或原地升级。
{{URL}}
if ((Get-FileHash -Algorithm SHA256 -LiteralPath 'DotBridge-Setup-{{VERSION}}.exe').Hash -ne '{{SHA256}}') { throw 'SHA-256 mismatch' }
由我打开 Dot Bridge.exe。
macOS：只从下面的地址下载 dot-bridge-{{VERSION}}.zip，核对后解压到新文件夹并进入，先运行 bash install_mac.sh --detect。已安装时告诉我目录和版本，问我是否在原位置升级。再运行 bash install_mac.sh，选择由我在终端里完成。
{{MAC_URL}}
printf '%s  %s\n' '{{MAC_SHA256}}' 'dot-bridge-{{VERSION}}.zip' | shasum -a 256 -c -
```

## en

```text
First ask whether I use Windows or macOS. Check SHA-256 before running and stop on mismatch. Never request keys or codes; I sign in myself.
Windows: confirm the folder and use official Setup for installation or upgrade.
{{URL}}
if ((Get-FileHash -Algorithm SHA256 -LiteralPath 'DotBridge-Setup-{{VERSION}}.exe').Hash -ne '{{SHA256}}') { throw 'SHA-256 mismatch' }
Let me open Dot Bridge.exe.
macOS: download dot-bridge-{{VERSION}}.zip only from the address below, verify it, extract it into a new folder and enter it, then run bash install_mac.sh --detect first. If installed, tell me the folder and version and ask whether to upgrade in place. Then run bash install_mac.sh and let me make the choices in the terminal.
{{MAC_URL}}
printf '%s  %s\n' '{{MAC_SHA256}}' 'dot-bridge-{{VERSION}}.zip' | shasum -a 256 -c -
```

## ja

```text
まず Windows と macOS のどちらを使うか確認してください。実行前に SHA-256 を確認し、不一致なら中止してください。鍵や認証コードを求めないでください。ログインは自分で行います。
Windows：保存先を確認し、公式 Setup でインストールまたは更新してください。
{{URL}}
if ((Get-FileHash -Algorithm SHA256 -LiteralPath 'DotBridge-Setup-{{VERSION}}.exe').Hash -ne '{{SHA256}}') { throw 'SHA-256 mismatch' }
Dot Bridge.exe は自分で起動します。
macOS：dot-bridge-{{VERSION}}.zip は下記のアドレスからだけ入手し、確認後に新しいフォルダーへ展開して移動し、まず bash install_mac.sh --detect を実行してください。インストール済みならフォルダーとバージョンを伝え、同じ場所で更新するか確認してください。続いて bash install_mac.sh を実行し、選択はターミナルで自分で行います。
{{MAC_URL}}
printf '%s  %s\n' '{{MAC_SHA256}}' 'dot-bridge-{{VERSION}}.zip' | shasum -a 256 -c -
```
