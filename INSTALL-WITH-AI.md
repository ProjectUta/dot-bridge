# Dot Bridge {{VERSION}} · Windows

## zh

```text
请确认目录，用官方 Setup 安装或原地升级。运行前核对 SHA-256。
{{URL}}
if ((Get-FileHash -Algorithm SHA256 -LiteralPath 'DotBridge-Setup-{{VERSION}}.exe').Hash -ne '{{SHA256}}') { throw 'SHA-256 mismatch' }
不匹配立即停止。由我打开 Dot Bridge.exe 并完成登录。不要索取密钥或验证码。
```

## en

```text
Confirm the folder and use official Setup for installation or upgrade. Check SHA-256 before running.
{{URL}}
if ((Get-FileHash -Algorithm SHA256 -LiteralPath 'DotBridge-Setup-{{VERSION}}.exe').Hash -ne '{{SHA256}}') { throw 'SHA-256 mismatch' }
Stop on mismatch. Let me open Dot Bridge.exe and sign in. Never request keys or codes.
```

## ja

```text
保存先を確認し、公式 Setup でインストールまたは更新してください。実行前に SHA-256 を確認してください。
{{URL}}
if ((Get-FileHash -Algorithm SHA256 -LiteralPath 'DotBridge-Setup-{{VERSION}}.exe').Hash -ne '{{SHA256}}') { throw 'SHA-256 mismatch' }
不一致なら中止してください。Dot Bridge.exe の起動とログインは自分で行います。鍵や認証コードを求めないでください。
```
