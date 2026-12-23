# Contributing to Dot Bridge

Work from the repository root with Python and Git on your PATH. The program starts in `main.py`, with application code in `swall/` and group templates in `bridge-template/`. See the [design index](docs/specs/README.md) for background.

## Keep the repository public-safe

- Use fictional data in examples and tests. Keep personal names, account handles, email addresses, private repository names, local paths, logs, session files and secrets out of every change.
- Never create or use a `.bridge/` directory here. Exercise group operations in temporary repositories with test fixtures.
- Review the full diff, including new files. Run `python release/public_check.py --include-untracked` to check new files before staging. Ignored files are excluded from this extra check.
- Run `python release/public_check.py` after staging. It checks the working copies of all tracked paths. Resolve every hit before merging. The checker uses split literals so its own source is checked too. The rules catch known patterns and still require human review.
- Inspect new or changed binary files and their metadata before adding their lowercase SHA-256 digest, two spaces and repository-relative path to [reviewed-binaries.txt](release/reviewed-binaries.txt). A rename requires a new entry.

## Test changes

Run focused tests during development, for example `python -m unittest tests.test_install_docs tests.test_ui`. Before merging to `main`, run both full suites and the public check.

```sh
python -m unittest discover -s tests
python -m unittest discover -s release/tests
python release/public_check.py
```

Platform-specific tests may skip. Check changes to installers on each affected operating system. Release tests use a temporary Git repository and a stand-in compiler.

## Add an AI

The supported AIs are listed once, in `swall/tools.py` (`IDS` and `NAMES`). Add the new one there and run `python -m unittest tests.test_ai_list` first: it names every table, script and text that still lacks it. [Section 2.8 of the AI backend design](docs/specs/SPEC-ai-backend.md) lists these places and the behavior that the test cannot check.

## Build a release

1. Check [package-manifest.txt](release/package-manifest.txt). Each entry is a root-relative file or a directory ending in `/` that includes every tracked descendant. Keep release tooling, contributor files and design notes out of the package.
2. Run `python release/bridge_catalog.py`. If a template changed intentionally, run `python release/bridge_catalog.py --notes "Describe the change"`, review `swall/bridge_templates.json` and include it in the release commit.
3. Test the intended commit and run the public check. From that checkout, build into a new or empty output directory. Supply a semantic version without a leading `v`.

```sh
python release/release.py HEAD dist/1.2.3 --version 1.2.3
```

For a Windows installer, use Inno Setup **6.7.4** with its Japanese language file. The Simplified Chinese translation ships in `release/setup/`. Set `ISCC` to the compiler executable and use this PowerShell command instead.

```powershell
python release/release.py HEAD dist/1.2.3 --version 1.2.3 --setup-exe "$env:ISCC"
```

Build on Windows x64. The builder checks the working tree and requested Git snapshot, then uses the snapshot’s manifest, binary reviews and installer sources. It compiles the two launchers with Framework64 csc, downloads CPython, MinGit and gh from the pins in `release/windows.json`, verifies sizes and hashes, and installs the locked UI dependencies into the staged interpreter. The client uses system Evergreen WebView2.

The Windows code ZIP (`dot-bridge-windows-<version>.zip`) contains the launchers and code receipt. Full Setup extracts the same files plus the runtime. The macOS package (`dot-bridge-<version>.zip`) holds the same code with the scripts of `release/package-manifest-mac.txt`; every Mac installs and updates from it by that name. The rendered guide verifies the Setup executable and the macOS package. Use `--previous-manifest <release.json>` to reuse previously published component archives when their versions and hashes match. The Python component's version is CPython's plus a digest of its archive and of `requirements-ui*.txt`, so new packages reach installed copies.

Verify the code ZIP, the macOS package and Setup against their checksum files. Review all three languages in `RELEASE-NOTES.md`. Publish the release assets, including new runtime archives, the guide and the signed manifest, under the matching tag.

## Sign a release for in-app updates

Install `cryptography` in a developer environment with `python -m pip install cryptography` for signing, key generation and the release tests. It is not a client dependency. Run key generation on a trusted machine, with a new output path outside any repository (the tool refuses a path inside a Git checkout). Every maintainer who publishes releases uses their own key; the project also keeps one offline backup key.

```sh
python release/keys.py generate <private-file.pem>
```

By default the key file is not encrypted, so releasing needs no typing: the file itself is the secret. Keep it in your user profile, outside Git, CI and release attachments, and back it up. Add `--passphrase` to encrypt it instead; signing then prompts for it. The printed JSON and sibling `.pub` file contain the base64 raw Ed25519 public key and its `key_id` (first 16 lowercase hex digits of its SHA-256). Review the fingerprints independently. Add each maintainer's public record and the backup's to the array in `swall/update_keys.json` **before building the first client that should trust them**. An empty list rejects every update. To rotate, ship the new list signed with a still trusted key. Remove a retired entry or mark it `"revoked": true`. Keep the backup offline.

```sh
python release/release.py HEAD dist/1.2.3 --version 1.2.3 --sign-key <private-file.pem> --notes-file notes.md --min-upgrade-from 0.10.0 --previous-manifest <last release.json>
```

Add `--setup-exe` as above for Windows. A signed release needs `--previous-manifest` with the last published `release.json` (or `--first-release` for the very first one), so that a runtime component changed under an unchanged version stops the build. An encrypted key prompts for its passphrase locally. The optional UTF-8 notes file uses three nonempty Markdown sections headed `## zh`, `## en`, `## ja`. Without it, the localized generated release notes are used. Omit the minimum version for no lower bound. The package contains a file hash receipt at `swall/update_snapshot.json` covering all other ZIP entries. The manifest also hashes the receipt itself.

Publish `release.json` and `release.json.sig` alongside the attachments above. The signature file is JSON with `key_id` and `signature` (base64 Ed25519 over the exact manifest bytes). Preserve those bytes, including the final newline. A build without a signing key has `"unsigned": true` and no signature file. Such builds are for manual installation only. Users of 0.9.x must manually install a trusted M7 build once.
