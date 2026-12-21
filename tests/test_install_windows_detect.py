"""The interactive backend question of install_windows.ps1, run in Windows PowerShell on fake folders.

PowerShell parses the script, takes out Read-SafetyWallBackend and the block that detects the backends, and runs them
with Read-Host answering from a list, PATH and the home folders pointing into a temporary folder. Nothing is
installed; only install_snapshot.py --available-backends runs (upstream review S-1, S-2, S-4)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"

# ASCII only: Windows PowerShell reads a script without a BOM in the ANSI code page.
HARNESS = r"""
param([string]$Base, [string]$Py, [string]$Work, [string]$Cases)
$ErrorActionPreference = 'Stop'
$P = [System.Management.Automation.Language.Parser]
$tokens = $null; $errors = $null
$ast = $P::ParseFile((Join-Path $Base 'install_windows.ps1'), [ref]$tokens, [ref]$errors)
$fn = @($ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
        $n.Name -eq 'Read-SafetyWallBackend' }, $true))
$block = @($ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.IfStatementAst] -and
        $n.Clauses[0].Item1.Extent.Text -eq "-not `$PSBoundParameters.ContainsKey('Backend')" }, $true))
$script:installLanguage = 'zh'
. (Join-Path $Base 'swall\tray\text_windows.ps1')
Invoke-Expression $fn[0].Extent.Text
Invoke-Expression ("function Invoke-Detect {`r`n`$PendingChoice = `$false; `$Backend = `$null`r`n" +
                   $block[0].Extent.Text + "`r`n[pscustomobject]@{ Backend = `$Backend; Pending = [bool]`$PendingChoice } }")
function Read-Host {
    param([Parameter(Position = 0)][object]$Prompt)
    $script:prompts += [string]$Prompt
    if ($script:answers.Count -eq 0) { throw 'no answer left' }
    $first = $script:answers[0]
    $script:answers = @($script:answers | Select-Object -Skip 1)
    return $first
}
$python = $Py
$helper = Join-Path $Base 'install_snapshot.py'
$interactive = $true
$results = @()
foreach ($case in (Get-Content -LiteralPath $Cases -Encoding UTF8 -Raw | ConvertFrom-Json)) {
    $folder = Join-Path $Work $case.name
    $env:USERPROFILE = Join-Path $folder 'home'
    $env:LOCALAPPDATA = Join-Path $folder 'local'
    $env:APPDATA = Join-Path $folder 'roaming'
    $env:PATH = (@($case.path | ForEach-Object { Join-Path $folder $_ }) + @(Join-Path $folder 'empty')) -join ';'
    $script:workingDir = Join-Path $folder 'install'
    $workingDir = $script:workingDir
    $script:installLanguage = $case.lang
    $script:answers = @($case.answers); $script:prompts = @()
    $row = [ordered]@{ name = $case.name; out = @(); warnings = @(); backend = $null; pending = $null; error = $null }
    try {
        foreach ($item in @(Invoke-Detect 3>&1)) {
            if ($item -is [System.Management.Automation.WarningRecord]) { $row.warnings += $item.Message }
            elseif ($item -is [string]) { $row.out += $item }
            else { $row.backend = $item.Backend; $row.pending = $item.Pending }
        }
    } catch { $row.error = $_.Exception.Message }
    $row.prompts = @($script:prompts)
    $row.left = $script:answers.Count
    $results += [pscustomobject]$row
}
[IO.File]::WriteAllText((Join-Path $Work 'result.json'), (ConvertTo-Json -InputObject @($results) -Depth 4),
                        (New-Object System.Text.UTF8Encoding $false))
"""


class NothingDetectedTests(unittest.TestCase):
    def test_both_install_scripts_say_the_same_and_name_no_assistant(self):
        # upstream review S-4: nothing here suggests installing an AI, in three languages, the same in both scripts.
        sentences = ("没有检测到 AI 助手，先跳过 AI 分析（none），可在安装引导中设置。",
                     "No AI assistant found. AI analysis paused until Setup.",
                     "AI アシスタントが見つかりません。セットアップまで分析を停止します。")
        for name in ("install_windows.ps1", "install_mac.sh"):
            with self.subTest(name=name):
                text = (ROOT / name).read_text("utf-8-sig")
                for sentence in sentences:
                    self.assertEqual(text.count(sentence), 1, sentence)
                self.assertNotRegex(text, "没有检测到 Claude|were not found|Antigravity が見つかりません")


@unittest.skipUnless(sys.platform == "win32" and POWERSHELL.is_file(), "Windows PowerShell")
class InteractiveQuestionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.work, ignore_errors=True)
        cases = []

        def case(name, files, answers, path=(), lang="zh"):
            folder = cls.work / name
            for sub in ("home", "local", "roaming", "install", "empty"):
                (folder / sub).mkdir(parents=True)
            for relative, content in files.items():
                (folder / relative).parent.mkdir(parents=True, exist_ok=True)
                (folder / relative).write_bytes(content)
            cases.append(dict(name=name, answers=list(answers), path=list(path), lang=lang))

        fallbacks = {r"home\.local\bin\claude.exe": b"", r"local\agy\bin\agy.exe": b""}
        case("nothing", {}, [])
        case("fallbacks", fallbacks, ["0", "4", "x", "2"])
        case("fallbacks-en", fallbacks, ["3"], lang="en")
        case("fallbacks-ja", fallbacks, ["1"], lang="ja")
        # Batch wrappers Dot Bridge refuses to start: never offered (S-2), not even Codex's without its package.
        case("wrappers", {r"bin\claude.cmd": b"@exit /b 0\r\n", r"bin\agy.bat": b"@exit /b 0\r\n",
                          r"bin\codex.cmd": b"@exit /b 0\r\n"}, [], path=["bin"])
        # Codex from npm: its shim with the package beside it and node on PATH is what Dot Bridge starts.
        case("npm-codex", {r"roaming\npm\codex.cmd": b"@exit /b 0\r\n",
                           r"roaming\npm\node_modules\@openai\codex\package.json": b'{"bin": {"codex": "bin/codex.js"}}',
                           r"roaming\npm\node_modules\@openai\codex\bin\codex.js": b"",
                           r"node\node.exe": b""}, ["1"], path=[r"roaming\npm", "node"])
        (cls.work / "cases.json").write_text(json.dumps(cases), "utf-8")
        harness = cls.work / "harness.ps1"
        harness.write_text(HARNESS, "ascii")
        subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                        str(harness), "-Base", str(ROOT), "-Py", sys.executable, "-Work", str(cls.work),
                        "-Cases", str(cls.work / "cases.json")], check=True, timeout=180, capture_output=True,
                       cwd=cls.work)
        cls.results = {row["name"]: row for row in json.loads((cls.work / "result.json").read_text("utf-8"))}

    def row(self, name):
        row = self.results[name]
        self.assertIsNone(row["error"], row)
        return row

    def test_nothing_detected_asks_nothing_and_names_no_assistant(self):
        row = self.row("nothing")
        self.assertEqual((row["backend"], row["pending"], row["prompts"]), ("none", True, []))
        self.assertEqual(row["out"], ["没有检测到 AI 助手，先跳过 AI 分析（none），可在安装引导中设置。"])
        for name in ("Claude", "Codex", "Antigravity"):
            self.assertNotIn(name, row["out"][0])

    def test_only_what_is_detected_is_numbered_and_wrong_answers_are_asked_again(self):
        row = self.row("fallbacks")
        self.assertEqual((row["backend"], row["pending"], row["left"]), ("agy", False, 0))
        self.assertIn("1) Claude  2) Antigravity  3) 先跳过", row["prompts"][0])
        self.assertNotIn("Codex", row["prompts"][0])
        self.assertEqual(len(row["prompts"]), 4)
        self.assertEqual(row["warnings"], ["无效选择，请输入 1 到 3 之间的数字。"] * 3)

    def test_the_question_follows_the_installer_language(self):
        row = self.row("fallbacks-en")
        self.assertEqual((row["backend"], row["pending"]), ("none", False))
        self.assertTrue(row["prompts"][0].startswith("Choose AI · 1) Claude  2) Antigravity  3) Skip"), row)
        row = self.row("fallbacks-ja")
        self.assertEqual(row["backend"], "claude")
        self.assertTrue(row["prompts"][0].startswith("AI を選択 · 1) Claude"), row)

    def test_wrappers_dot_bridge_refuses_are_not_offered(self):
        row = self.row("wrappers")
        self.assertEqual((row["backend"], row["pending"], row["prompts"]), ("none", True, []))

    def test_codex_from_npm_is_offered(self):
        row = self.row("npm-codex")
        self.assertEqual((row["backend"], row["pending"]), ("codex", False))
        self.assertIn("1) Codex  2) 先跳过", row["prompts"][0])


if __name__ == "__main__":
    unittest.main()
