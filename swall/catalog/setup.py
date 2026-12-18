"""Setup wizard, AI backend, runtime, Git, migration and update texts. Pure data."""

MESSAGES = {
    # What the installer's self-test prints (scan.install_selftest).
    "install_check_python": (
        "Python {version}：{path}",
        "Python {version}: {path}",
        "Python {version}：{path}",
    ),
    "install_check_venv_ok": (
        "venv 检查通过",
        "Virtual environment: OK",
        "仮想環境：問題なし",
    ),
    "install_check_venv_other": (
        "未使用本安装的 venv",
        "Not running from this installation's virtual environment",
        "このインストールの仮想環境で動いていません",
    ),
    "install_check_gh": (
        "gh 路径：{path}",
        "gh: {path}",
        "gh：{path}",
    ),
    "install_check_gh_missing": (
        "尚未安装 gh，请在安装引导中完成 GitHub CLI 设置。",
        "gh is not installed yet. Set up GitHub CLI in Setup.",
        "gh はまだインストールされていません。セットアップで GitHub CLI を設定してください。",
    ),
    "install_check_gh_failed": (
        "gh 检查失败：{detail}",
        "gh check failed: {detail}",
        "gh を確認できませんでした：{detail}",
    ),
    "install_check_no_baseline": (
        "[{group}] 尚无匹配的已审基准，跳过名单检查",
        "[{group}] No matching reviewed version yet. Skipping the member check",
        "[{group}] 一致する確認済みの版がまだないため、メンバーの確認を省きます",
    ),
    "install_check_member": (
        "[{group}] 已审名单 {sha}：已加入",
        "[{group}] Reviewed member list {sha}: you are a member",
        "[{group}] 確認済みのメンバーリスト {sha}：参加中",
    ),
    "install_check_not_member": (
        "[{group}] 已审名单 {sha}：本人不在活跃成员名单中",
        "[{group}] Reviewed member list {sha}: you are not an active member",
        "[{group}] 確認済みのメンバーリスト {sha}：参加中のメンバーに含まれていません",
    ),
    "install_check_roster_unreadable": (
        "[{group}] 无法读取已审名单，请在 Dot Bridge 中检查群组",
        "[{group}] Cannot read the reviewed member list. Check the group in Dot Bridge",
        "[{group}] 確認済みのメンバーリストを読み取れません。Dot Bridge でグループを確認してください",
    ),
    "install_check_backend_later": (
        "{backend} 请在安装引导中设置。",
        "Set up {backend} in Setup.",
        "{backend} はセットアップで設定してください。",
    ),
    "install_check_backend_missing": (
        "{backend} 尚未安装，请在安装引导中设置。",
        "{backend} is not installed. Choose a backend in Setup.",
        "{backend} はインストールされていません。セットアップで設定してください。",
    ),
    "install_check_path": (
        "{label} 路径：{path}",
        "{label}: {path}",
        "{label}：{path}",
    ),
    "install_check_webview_ok": (
        "pywebview 导入通过",
        "pywebview: OK",
        "pywebview：問題なし",
    ),
    "install_check_webview_failed": (
        "pywebview 导入失败：{detail}",
        "Cannot import pywebview: {detail}",
        "pywebview を読み込めません：{detail}",
    ),
    "setup_update_confirm_required": (
        "需要再次确认后才能开始安装。",
        "Explicit confirmation is required before installing.",
        "インストールを開始するには再確認が必要です。",
    ),
    "setup_update_preview_changed": (
        "更新预览已过期或当前版本暂不可安装，请重试。",
        "Update preview changed or cannot be installed. Please retry.",
        "更新プレビューが変更されたか、インストールできません。再試行してください。",
    ),
    "setup_update_download_failed": (
        "下载安装包失败，请检查网络后重试。",
        "Failed to download the update package. Check your network and retry.",
        "パッケージのダウンロードに失敗しました。ネットワークを確認して再試行してください。",
    ),
    "setup_update_launch_failed": (
        "启动安装程序失败，请重试。",
        "Could not launch the installer. Please retry.",
        "インストーラーを起動できませんでした。再試行してください。",
    ),
    "setup_update_analysis_unavailable": ("分析不可用。", "Analysis unavailable.", "分析を利用できません。"),
    # The product name is the title of the update notice in every language.
    "setup_update_notice_title": ("Dot Bridge", "Dot Bridge", "Dot Bridge"),
}

DIAGNOSTICS = {
    # runtime.py: private Git and gh packages
    "无法确定 Windows 架构": ("Could not determine the Windows architecture.", "Windows のアーキテクチャを判別できません。"),
    "只能安装 git 或 gh": ("Only git or gh can be installed.", "インストールできるのは git か gh だけです。"),
    "下载超出大小限制": ("The download exceeds the size limit.", "ダウンロードがサイズの上限を超えました。"),
    "下载不完整（download truncated），请重试": (
        "The download was incomplete (download truncated). Try again.",
        "ダウンロードが不完全です（download truncated）。再試行してください。",
    ),
    "下载大小与清单不符": ("The download size does not match the manifest.", "ダウンロードのサイズがマニフェストと一致しません。"),
    "下载超时，请重试": ("The download timed out. Try again.", "ダウンロードがタイムアウトしました。再試行してください。"),
    "归档链接越界或与文件冲突": (
        "A link in the archive points outside the package or conflicts with a file.",
        "アーカイブ内のリンクがパッケージ外を指しているか、ファイルと競合しています。",
    ),
    "归档硬链接目标无效": ("Invalid hard link target in the archive.", "アーカイブ内のハードリンクの参照先が無効です。"),
    "归档链接最终指向包外": ("A link in the archive resolves outside the package.", "アーカイブ内のリンクが最終的にパッケージ外を指しています。"),
    "归档链接无效或越界": (
        "A link in the archive is invalid or points outside the package.",
        "アーカイブ内のリンクが無効か、パッケージ外を指しています。",
    ),
    "归档包含链接或特殊文件，已拒绝安装": (
        "The archive contains links or special files. Installation was refused.",
        "アーカイブにリンクまたは特殊ファイルが含まれるため、インストールを拒否しました。",
    ),
    "归档含不安全路径": ("The archive contains an unsafe path.", "アーカイブに安全でないパスが含まれています。"),
    "归档路径重复": ("The archive contains duplicate paths.", "アーカイブ内のパスが重複しています。"),
    "归档展开超出限制": ("The archive expands beyond the limit.", "アーカイブの展開サイズが上限を超えました。"),
    "归档缺少程序入口": ("The archive has no program to run.", "アーカイブに実行するプログラムがありません。"),
    "程序版本与清单不匹配": ("The program version does not match the manifest.", "プログラムのバージョンがマニフェストと一致しません。"),
    "缺少 git-remote-https": ("git-remote-https is missing.", "git-remote-https がありません。"),
    "dugite-native Git 自检失败，请检查签名、Gatekeeper、隔离属性和 HTTPS 组件": (
        "The dugite-native Git self-check failed. Check the signature, Gatekeeper, quarantine attributes and "
        "HTTPS components.",
        "dugite-native Git の自己診断に失敗しました。署名、Gatekeeper、隔離属性、HTTPS コンポーネントを確認してください。",
    ),
    "本地运行时缺少匹配的安装记录": ("The local runtime has no matching install record.", "ローカルのランタイムに一致するインストール記録がありません。"),
    "私有程序版本不匹配": ("The private program version does not match.", "専用プログラムのバージョンが一致しません。"),
    # runtime.detect appends this to the reason a private dugite-native Git cannot be used.
    "{detail}，请检查 dugite-native 签名、Gatekeeper 和隔离属性": (
        "{detail} Check the dugite-native signature, Gatekeeper and quarantine attributes.",
        "{detail}dugite-native の署名、Gatekeeper、隔離属性を確認してください。",
    ),
    # The general "找不到可用的 {name}" would take the whole sentence as the name, so this one is exact.
    "找不到可用的 git，请检查 dugite-native 签名、Gatekeeper 和隔离属性": (
        "No usable git found. Check the dugite-native signature, Gatekeeper and quarantine attributes.",
        "git が見つかりません。dugite-native の署名、Gatekeeper、隔離属性を確認してください。",
    ),
    "运行时目录不允许链接": ("The runtime folder cannot be a link.", "ランタイムのフォルダーにリンクは使えません。"),
    "目标目录已有其他文件": ("The destination folder already contains other files.", "インストール先のフォルダーに別のファイルがあります。"),
    "目标目录已变化": ("The destination folder changed.", "インストール先のフォルダーが変更されました。"),

    # toolrun.py
    "无法确定 Windows 系统目录": ("Could not determine the Windows system folder.", "Windows のシステムフォルダーを判別できません。"),
    "工具名称无效": ("Invalid tool name.", "ツール名が無効です。"),
    "{field} 需要绝对路径": ("{field} must be an absolute path.", "{field} には絶対パスを指定してください。"),
    "请安装 Dot Bridge 私有 Git 或使用独立发行包": (
        "Install the private Git for Dot Bridge or use the standalone package.",
        "Dot Bridge 専用の Git をインストールするか、スタンドアロン版を使ってください。",
    ),
    "私有 Git 链接指向包外": ("The private Git link points outside its package.", "専用 Git のリンクがパッケージ外を指しています。"),
    "程序目录含 PATH 分隔符": ("The program folder contains a PATH separator.", "プログラムのフォルダーに PATH の区切り文字が含まれています。"),
    "Dot Bridge 的 Git 配置不允许链接": ("The Dot Bridge Git configuration cannot be a link.", "Dot Bridge の Git 設定にリンクは使えません。"),
    "私有 Git 主目录不允许链接或 netrc": (
        "The private Git home folder cannot be a link or contain netrc.",
        "専用 Git のホームフォルダーにリンクや netrc は使えません。",
    ),

    # gitio.py
    "origin 地址不唯一": ("origin has more than one URL.", "origin の URL が複数あります。"),
    "无效的 Git 对象 ID": ("Invalid Git object ID.", "Git オブジェクト ID が無効です。"),
    "Git cat-file 批量输出超限": ("Git cat-file batch output exceeds the limit.", "Git cat-file の一括出力が上限を超えました。"),
    "Git 对象不存在：{name}": ("Git object not found: {name}", "Git オブジェクトがありません：{name}"),
    "Git cat-file 未返回预期的 blob：{name}": (
        "Git cat-file did not return the expected blob: {name}",
        "Git cat-file が想定した blob を返しませんでした：{name}",
    ),
    "Git blob 数据不完整：{name}": ("Incomplete Git blob data: {name}", "Git blob のデータが不完全です：{name}"),
    "Git cat-file 批量输出含多余数据": ("Git cat-file batch output has extra data.", "Git cat-file の一括出力に余分なデータがあります。"),
    "Git 目录清单过大": ("The Git folder listing is too large.", "Git のフォルダー一覧が大きすぎます。"),

    # identity.py
    "缺少有效的 Git 提交身份，请打开 Dot Bridge 安装引导，检查 Git 配置并登录 GitHub。": (
        "No valid Git commit identity. Open Dot Bridge Setup, check the Git configuration and sign in to GitHub.",
        "有効な Git のコミット作成者情報がありません。Dot Bridge のセットアップを開き、Git の設定を確認して "
        "GitHub にログインしてください。",
    ),
    "无法读取私有 Git 配置": ("Could not read the private Git configuration.", "専用の Git 設定を読み取れません。"),

    # migration.py
    "群键迁移目标冲突：{name}": ("Two groups would move to the same key: {name}", "移行先のグループキーが重複しています：{name}"),
    "群组键重复": ("Duplicate group keys.", "グループキーが重複しています。"),
    "旧群名 {name} 对应多个群，请先核对归属": (
        "The old group name {name} matches more than one group. Check which group it belongs to first.",
        "旧グループ名 {name} が複数のグループに該当します。先に所属を確認してください。",
    ),
    "旧群复合键格式无效": ("Invalid old compound group key.", "旧グループの複合キーの形式が無効です。"),
    "迁移期间配置已更改，请重试": ("The configuration changed during migration. Try again.", "移行中に設定が変更されました。再試行してください。"),
    "旧群 {name} 记录的 github 与当前配置不一致": (
        "The github value recorded for the old group {name} does not match the current configuration.",
        "旧グループ {name} に記録された github が現在の設定と一致しません。",
    ),
    "旧版全局备注无法归属到唯一群组，请先核对归属": (
        "Old shared nicknames cannot be assigned to a single group. Check which group they belong to first.",
        "旧形式の共通ニックネームを 1 つのグループに割り当てられません。先に所属を確認してください。",
    ),
    "旧版备注格式不一致": ("Old nicknames are stored in mixed formats.", "旧形式のニックネームの形式が混在しています。"),
    "旧待审信与目标群的待审信冲突": (
        "An old letter to review conflicts with one in the target group.",
        "旧形式のレビュー待ちの手紙が移行先グループの手紙と競合しています。",
    ),
    "目标群的缓存或交接单已存在": (
        "The target group's cache or handoff file already exists.",
        "移行先グループのキャッシュまたは引き継ぎファイルが既に存在します。",
    ),
    "群键迁移失败：{detail}": ("Group key migration failed: {detail}", "グループキーの移行に失敗しました：{detail}"),

    # setupapi.py
    "无效的命令路径": ("Invalid command path.", "コマンドのパスが無効です。"),
    "请确认有效的终端命令": ("Confirm a valid terminal command.", "有効なターミナルのコマンドを確認してください。"),
    "无效的引导任务": ("Invalid setup task.", "セットアップのタスクが無効です。"),
    "请确认安装 Git 或 gh": ("Confirm installing Git or gh.", "Git または gh のインストールを確定してください。"),
    "请确认使用共享的 GitHub 登录": ("Confirm using the shared GitHub sign-in.", "共有の GitHub ログインを使うことを確定してください。"),

    # apibackends.py and credstore.py
    # Same wording as i18n.py's openai_label, which the client uses for this label.
    "OpenAI 兼容 API": ("OpenAI-compatible API", "OpenAI 互換 API"),
    "无效的 API 服务商": ("Invalid API provider.", "API プロバイダーが無効です。"),
    "请求内容中不能包含 API 密钥": ("The request must not contain the API key.", "リクエストに API キーを含めることはできません。"),
    "当前系统不支持 Dot Bridge API 凭据库": (
        "This system does not support the Dot Bridge API credential store.",
        "このシステムは Dot Bridge の API 認証情報ストアに対応していません。",
    ),
    "无法核对凭据所属的安装目录": (
        "Could not verify which install folder the credentials belong to.",
        "認証情報が属するインストールフォルダーを確認できません。",
    ),
    "系统凭据无效，请重新保存密钥": ("The saved credential is invalid. Save the key again.", "保存された認証情報が無効です。キーを保存し直してください。"),
    # The last characters of a saved key, as the setup wizard shows them.
    "尾号 {tail}": ("•••• {tail}", "•••• {tail}"),

    # backends.py
    "JSON 对象包含重复字段": ("A JSON object has a duplicate key.", "JSON オブジェクトのキーが重複しています。"),
    "JSON 含非标准数值": ("The JSON contains a non-standard number.", "JSON に標準外の数値が含まれています。"),
    "settings.json ai_backend 无效，请备份后修复": (
        "Invalid ai_backend in settings.json. Back up the file, then fix it.",
        "settings.json の ai_backend が無効です。バックアップしてから修正してください。",
    ),
    # Gives the same text as i18n.py's "无法启动 {backend}：{detail}" with the batch wrapper reason.
    "无法启动 {backend}：禁止使用批处理包装程序": (
        "Could not start {backend}: Batch wrappers are prohibited.",
        "{backend} を起動できません：バッチラッパーは使用できません。",
    ),

    # updates.py
    "JSON 内容不是对象": ("The JSON content is not an object.", "JSON の内容がオブジェクトではありません。"),
    "更新签名校验失败": ("Update signature verification failed.", "更新の署名検証に失敗しました。"),
    "更新缺少签名": ("The update is not signed.", "更新に署名がありません。"),
    "版本号无效": ("Invalid version number.", "バージョン番号が無効です。"),
    "更新清单无效": ("The update manifest is invalid.", "更新マニフェストが無効です。"),
    "更新清单的发布时间不是 UTC 时间": ("The release time in the update manifest is not UTC.", "更新マニフェストの公開日時が UTC ではありません。"),
    "更新清单的发布时间无效": ("The release time in the update manifest is invalid.", "更新マニフェストの公開日時が無効です。"),
    "更新说明无效": ("Invalid release notes.", "リリースノートが無効です。"),
    "更新的文件清单无效": ("Invalid file list in the update.", "更新のファイル一覧が無効です。"),
    "更新缺少发布文件": ("The update is missing release files.", "更新にリリースファイルがありません。"),
    "更新的发布文件信息无效": ("Invalid release file details in the update.", "更新のリリースファイル情報が無効です。"),
    "update_source 必须是 owner/name": ("update_source must be owner/name.", "update_source は owner/name の形式にしてください。"),
    "GitHub 发布地址无效": ("Invalid GitHub release URL.", "GitHub のリリース URL が無効です。"),
    "更新信息过大": ("The update information is too large.", "更新情報が大きすぎます。"),
    "GitHub 发布信息无效": ("Invalid GitHub release information.", "GitHub のリリース情報が無効です。"),
    "GitHub 发布中有重名文件": ("The GitHub release has files with the same name.", "GitHub のリリースに同じ名前のファイルがあります。"),
    "没有已验证的更新": ("No verified update is available.", "検証済みの更新はありません。"),
    "安装程序没有启动": ("The installer did not start.", "インストーラーが起動しませんでした。"),
    "更新目录无效": ("Invalid update folder.", "更新用のフォルダーが無効です。"),
    "安装包大小与更新清单不符": ("The package size does not match the update manifest.", "パッケージのサイズが更新マニフェストと一致しません。"),
    "安装包 SHA-256 与更新清单不符": (
        "The package SHA-256 does not match the update manifest.",
        "パッケージの SHA-256 が更新マニフェストと一致しません。",
    ),
    "更新 ZIP 包无效": ("Invalid update ZIP.", "更新の ZIP が無効です。"),
}

# Template field for "尾号 {tail}": up to four characters of a key.
FIELDS = {"tail": ".{1,4}"}
