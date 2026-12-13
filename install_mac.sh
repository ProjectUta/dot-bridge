#!/bin/bash
set -euo pipefail

# 卸载脚本也载入这些路径与归属检查。
die() {
    printf '%s失败：%s\n' "${action:-安装}" "$*" >&2
    exit 1
}

exists() {
    [[ -e $1 || -L $1 ]]
}

valid_path_text() {
    local LC_ALL=C
    [[ $1 != *[[:cntrl:]]* && $1 != *$'\xef\xbf\xbe'* && $1 != *$'\xef\xbf\xbf'* ]] &&
        printf '%s' "$1" | /usr/bin/iconv -f UTF-8 -t UTF-8 >/dev/null 2>&1
}

physical_dir() (
    unset CDPATH
    cd -P -- "$1" && printf '%s/' "$PWD"
)

# 先逐段检查，再折叠空段和点。不能让链接/. 或链接// 隐藏链接。
plain_directory_path() {
    local rest=${1#/} part path=''
    [[ $1 == /* ]] && valid_path_text "$1" || die "需要不含控制字符的 UTF-8 绝对路径"
    while [[ -n $rest ]]; do
        part=${rest%%/*}
        if [[ $rest == */* ]]; then rest=${rest#*/}; else rest=''; fi
        case "$part" in
            ''|.) continue ;;
            ..) die "路径不能包含 ..：$1" ;;
        esac
        path="$path/$part"
        [[ ! -L $path ]] || die "路径含符号链接：$path"
        if exists "$path"; then
            [[ -d $path ]] || die "路径不是目录：$path"
        fi
    done
    printf '%s' "${path:-/}"
}

# 用文件系统身份比较，覆盖大小写不敏感卷和其他目录别名。
is_ancestor() {
    local current=$2
    while :; do
        [[ $1 -ef $current ]] && return 0
        [[ $current == / ]] && return 1
        current=${current%/*}
        current=${current:-/}
    done
}

# LaunchAgent 的 PATH；卸载脚本调用 gh 时也用它（Homebrew 的 gh 不在系统目录里）。
agent_search_path() {
    printf '%s' "$home_dir/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
}

init_mac_paths() {
    local raw_script_dir=$1
    [[ -n ${HOME:-} ]] || die "HOME 未设置或为空"
    home_dir=$(plain_directory_path "$HOME") || exit 1
    [[ -d $home_dir && ! $home_dir -ef / ]] || die "HOME 必须是有效的非根目录"
    home_dir=$(physical_dir "$home_dir") || die "无法解析 HOME"
    home_dir=${home_dir%/}
    valid_path_text "$home_dir" || die "HOME 含不支持的字符"
    valid_path_text "$raw_script_dir" || die "脚本路径含不支持的字符"
    script_dir=$(physical_dir "$raw_script_dir") || die "无法解析脚本目录"
    script_dir=${script_dir%/}
    valid_path_text "$script_dir" || die "脚本目录含不支持的字符"
    install_dir="$home_dir/groupchat-safety-wall"
    label=com.rabbitdobi.groupchatsafetywall
}

check_target_path() {
    install_dir=$(plain_directory_path "$install_dir") || exit 1
    if [[ -d $install_dir ]]; then
        install_dir=$(physical_dir "$install_dir") || die "无法解析安装目录"
        install_dir=${install_dir%/}
    fi
    valid_path_text "$install_dir" || die "安装目录含不支持的字符"
    [[ -n $install_dir && ! $install_dir -ef / ]] || die "不能使用根目录"
    if is_ancestor "$install_dir" "$home_dir"; then
        die "不能使用家目录或其上级目录"
    fi
    if is_ancestor "$install_dir" "$script_dir"; then
        [[ ( $action == 卸载 || $action == 托盘 ) && $install_dir -ef $script_dir &&
           ! -e $script_dir/install_windows.ps1 && ! -L $script_dir/install_windows.ps1 ]] ||
            die "不能使用源码目录或其上级目录"
    elif is_ancestor "$script_dir" "$install_dir" ||
         [[ $install_dir == "$script_dir/"* ]]; then
        die "不能在源码目录内安装或卸载"
    fi
    [[ $label =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*$ && ${#label} -le 220 ]] ||
        die "Label 含无效字符或太长"
    agent_dir=$(plain_directory_path "$home_dir/Library/LaunchAgents") || exit 1
    if is_ancestor "$install_dir" "$agent_dir" || is_ancestor "$agent_dir" "$install_dir" ||
       [[ $agent_dir == "$install_dir/"* || $install_dir == "$agent_dir/"* ]]; then
        die "安装目录不能包含 LaunchAgents 或位于其中"
    fi
    marker="$install_dir/.safety-wall-install"
    plist_path="$agent_dir/$label.plist"
    record="$agent_dir/.safety-wall-$label.record"
    domain="gui/$(/usr/bin/id -u)"
    tray_label="$label.tray"
    tray_plist="$agent_dir/$tray_label.plist"
    dotbridge_record="$agent_dir/.safety-wall-$label.dotbridge.record"
    apps_dir=$(plain_directory_path "$home_dir/Applications") || exit 1
    dotbridge_app="$apps_dir/Dot Bridge.app"
    legacy_record="$agent_dir/.safety-wall-$label.sage.record"
    legacy_name=Sage
    legacy_app="$apps_dir/$legacy_name.app"
    local app_path
    for app_path in "$dotbridge_app" "$legacy_app"; do
        if is_ancestor "$install_dir" "$app_path" || is_ancestor "$app_path" "$install_dir" ||
           [[ $app_path == "$install_dir/"* || $install_dir == "$app_path/"* ]]; then
            die "安装目录与 $app_path 位置重叠"
        fi
    done
}

installation_identity() {
    local identity
    identity=$(/usr/bin/stat -f '%d:%i' "$install_dir") || return 1
    printf 'safety-wall-mac-v1\n%s\n%s\n%s\n' "$label" "$install_dir" "$identity"
}

plist_digest() {
    local digest
    digest=$(/usr/bin/shasum -a 256 < "$1") || return 1
    printf '%s\n' "${digest%% *}"
}

# Never run code from a detected installation or provision Python to query it.
marked_mac_dir() (
    local install_dir=$1 identity
    [[ $install_dir == /* && -d $install_dir ]] || return 1
    install_dir=$(plain_directory_path "$install_dir") || return 1
    local marker="$install_dir/.safety-wall-install"
    [[ -f $marker && ! -L $marker ]] || return 1
    identity=$(installation_identity) || return 1
    /usr/bin/cmp -s "$marker" <(printf '%s\n' "$identity")
)

find_mac_install() {
    local agents file saved job entry candidate item original=$label
    agents=$(plain_directory_path "$home_dir/Library/LaunchAgents") || exit 1
    existing_dir=''
    # Discover custom labels from the ownership receipts too.
    for file in "$agents/.safety-wall-$original.record" "$agents"/.safety-wall-*.record; do
        item=${file##*/.safety-wall-}
        item=${item%.record}
        [[ $item =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*$ && ${#item} -le 220 ]] || continue
        saved='' entry=''
        if [[ -f $file && ! -L $file && $(/usr/bin/sed -n '2p' "$file") == "$item" ]]; then
            saved=$(/usr/bin/sed -n '3p' "$file")
        elif [[ $item != "$original" ]]; then
            continue
        fi
        label=$item
        job="$agents/$label.plist"
        if [[ -f $job && ! -L $job ]]; then
            entry=$(/usr/libexec/PlistBuddy -c 'Print :ProgramArguments:1' "$job" 2>/dev/null) || entry=''
            if [[ $entry == -I ]]; then
                entry=$(/usr/libexec/PlistBuddy -c 'Print :ProgramArguments:2' "$job" 2>/dev/null) || entry=''
            fi
            if [[ $entry == /*/main.py ]]; then entry=${entry%/main.py}; else entry=''; fi
        fi
        for candidate in "$entry" "$saved"; do
            if marked_mac_dir "$candidate"; then
                if [[ -n $entry && -n $saved && $entry != "$saved" ]]; then
                    printf 'LaunchAgent 与安装记录不一致，使用已验证的目录 %s。\n' "$candidate" >&2
                fi
                existing_dir=$candidate
                return 0
            fi
        done
    done
    label=$original
}

print_mac_detection() {
    # System Perl and JSON::PP are available before the private Python.
    /usr/bin/perl -MJSON::PP -MEncode=decode -e '
        my $dir = shift;
        sub read_file {
            my ($file) = @_;
            return "" if -l $file || !-f $file;
            open my $fh, "<:raw", $file or return "";
            local $/;
            my $text = <$fh> // "";
            $text =~ s/^\xef\xbb\xbf//;
            return $text;
        }
        sub metadata {
            my $value = eval { decode_json(read_file(shift)) };
            return ref($value) eq "HASH" ? $value : {};
        }
        my $result = {installed => JSON::PP::false, dir => "", commit => "", backend => "", tray => JSON::PP::false};
        if (length $dir) {
            $result->{installed} = JSON::PP::true;
            $result->{dir} = decode("UTF-8", $dir);
            my $sha = read_file("$dir/installed_commit.txt");
            $sha =~ s/\s+$//;
            $result->{commit} = decode("UTF-8", $sha);
            my $settings = -l "$dir/data" ? {} : metadata("$dir/data/settings.json");
            $result->{tray} = JSON::PP::true if JSON::PP::is_bool($settings->{tray_enabled}) && $settings->{tray_enabled};
            for ($settings->{ai_backend}, metadata("$dir/config.json")->{ai_backend}) {
                next unless defined && /^(claude|codex|agy|none|api-openai|api-anthropic|api-gemini)\z/;
                $result->{backend} = $_;
                last;
            }
        }
        print encode_json($result), "\n";
    ' -- "$existing_dir"
}

# A retained installation needs independent ownership evidence for later removal.
retained_receipt() {
    local id
    id=$(/usr/bin/stat -f '%d-%i' "$install_dir") || return 1
    printf '%s/.safety-wall-retained-%s' "${record%/*}" "$id"
}

check_ownership() {
    local identity digest
    ownership_record=$record
    owned=0
    if exists "$install_dir/install_windows.ps1"; then
        die "不能接管源码或旧版部署目录：$install_dir"
    fi
    if exists "$marker" || exists "$record" || exists "$plist_path"; then
        if ! exists "$record" && ! exists "$plist_path" && [[ -d $install_dir ]]; then
            ownership_record=$(retained_receipt) || die "无法读取安装目录身份"
        fi
        [[ -f $marker && ! -L $marker && -f $ownership_record && ! -L $ownership_record ]] ||
            die "安装标记或 Label 的安装记录缺失，无法确认归属"
        identity=$(installation_identity) || die "无法读取安装目录身份"
        /usr/bin/cmp -s "$marker" <(printf '%s\n' "$identity") ||
            die "安装标记与目录或 Label 不匹配"
        digest=$(/usr/bin/tail -n 1 "$ownership_record") || die "无法读取安装记录"
        [[ $digest =~ ^[a-f0-9]{64}$ ]] &&
            /usr/bin/cmp -s "$ownership_record" <(printf '%s\n%s\n' "$identity" "$digest") ||
            die "安装记录与目录或 Label 不匹配"
        if exists "$plist_path"; then
            [[ -f $plist_path && ! -L $plist_path && $(plist_digest "$plist_path") == "$digest" ]] ||
                die "同名 plist 与安装记录不匹配"
        fi
        owned=1
    fi
}

# launchctl print 返回 113（ENOSERVICE）才表示没有对应任务。
check_service() {
    local output status program first_argument isolated=''
    loaded=0
    if output=$(/bin/launchctl print "$domain/$label" 2>&1); then
        [[ $owned == 1 && -f $plist_path ]] || die "同名 LaunchAgent 无归属记录"
        program=$(/usr/libexec/PlistBuddy -c 'Print :ProgramArguments:0' "$plist_path") ||
            die "无法读取已有任务的解释器路径"
        first_argument=$(/usr/libexec/PlistBuddy -c 'Print :ProgramArguments:1' "$plist_path") ||
            die "无法读取已有任务的参数"
        if [[ $first_argument == -I ]]; then isolated=-I; fi
        SW_PLIST="$plist_path" SW_PROGRAM="$program" SW_OPTION="$isolated" SW_ENTRY="$install_dir/main.py" SW_COMMAND="${1:-scan}" /usr/bin/awk '
            BEGIN {
                path = "\tpath = " ENVIRON["SW_PLIST"]
                program = "\tprogram = " ENVIRON["SW_PROGRAM"]
            }
            $0 == path { found_path = 1 }
            $0 == program { found_program = 1 }
            /^\targuments = \{$/ {
                getline; a = ($0 == "\t\t" ENVIRON["SW_PROGRAM"])
                getline
                if (ENVIRON["SW_OPTION"] != "") {
                    a = a && ($0 == "\t\t" ENVIRON["SW_OPTION"])
                    getline
                }
                b = ($0 == "\t\t" ENVIRON["SW_ENTRY"])
                getline; c = ($0 == "\t\t" ENVIRON["SW_COMMAND"])
                getline; d = ($0 == "\t}")
                found_args = a && b && c && d
            }
            END { exit !(found_path && found_program && found_args) }
        ' <<< "$output" || die "运行中的同名 LaunchAgent 与安装记录不匹配"
        loaded=1
    else
        status=$?
        [[ $status == 113 ]] || die "查询 LaunchAgent 失败（${status}）：$output"
    fi
}

lock_changes() {
    local lock="$agent_dir/.safety-wall.lock"
    /bin/mkdir -- "$lock" || die "无法锁定安装记录，请检查是否有其他安装或卸载正在运行"
    change_lock=$lock
}

probe_python() {
    local candidate=$1
    [[ $candidate == /* && -f $candidate && -x $candidate ]] && valid_path_text "$candidate" || return 1
    if [[ $candidate -ef /usr/bin/python3 ]]; then
        printf '%s\n' '系统 /usr/bin/python3 不受支持。' >&2
        return 1
    fi
    /usr/bin/env -i "HOME=$home_dir" "PATH=$agent_path" "USER=$account" "LOGNAME=$account" \
        /usr/bin/perl -e 'alarm 8; exec @ARGV or die "$ARGV[0]: $!\n"' "$candidate" -IB - "$candidate" <<'PY'
import sys
from pathlib import Path

requested = Path(sys.argv[1])
executable = Path(sys.executable)
prefixes = {Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()}
resolved = (requested.resolve(), executable.resolve(), *prefixes)
if Path("/usr/bin/python3") in resolved:
    sys.exit("系统 /usr/bin/python3 不受支持。")
if any((parent / "conda-meta").is_dir() for path in resolved for parent in (path, *path.parents)):
    sys.exit("Anaconda/conda 的 Python 不受支持。")
conda_names = {"conda", ".conda", "anaconda", "anaconda3", "miniconda", "miniconda3",
               "miniforge", "miniforge3", "mambaforge", "micromamba"}
if any(prefix.name.lower() in conda_names and
       any((prefix / command).exists() for command in ("bin/conda", "condabin/conda"))
       for prefix in prefixes):
    sys.exit("Anaconda/conda 的 Python 不受支持。")
if not (3, 10) <= sys.version_info[:2] <= (3, 14):
    sys.exit("锁定的 PyObjC 需要 Python 3.10 至 3.14。")
import venv
if any(ord(c) < 32 or ord(c) in (127, 0xFFFE, 0xFFFF) for c in str(executable)):
    sys.exit("解释器路径含不支持的字符。")
print(executable)
PY
}

# 找不到可用的 Python 时，下载 python-build-standalone 的 install_only 包，装进安装目录的 runtime/。
# 版本和 SHA-256 写死在这里（随本脚本一起审），下载后核对，对不上就拒装。不需要管理员，不改 PATH。
# 升级：换下面四行（发行号、版本、两个架构的校验值），取自该发行版的 SHA256SUMS。
mac_python_release=20261210
mac_python_version=3.13.18
mac_python_sha256_aarch64=0456916ef8313e4d40a058d37220d164f74826c2cae6f519d0b4329a8474c902
mac_python_sha256_x86_64=0507f9185a86ce1178326d63eb55464fc042e27fcdcafab3c0cbbcb3d9adf5b4

# Rosetta 下的 uname -m 是 x86_64，按硬件选，Apple 芯片一律用原生的 aarch64 包。
mac_python_arch() {
    if [[ $(/usr/sbin/sysctl -n hw.optional.arm64 2>/dev/null) == 1 ]]; then
        printf 'aarch64'
    else
        printf 'x86_64'
    fi
}

mac_python_name() {
    printf 'cpython-%s+%s-%s-apple-darwin' "$mac_python_version" "$mac_python_release" "$(mac_python_arch)"
}

bundled_python() {
    printf '%s/runtime/%s/bin/python%s' "${1:-$install_dir}" "$(mac_python_name)" "${mac_python_version%.*}"
}

# 测试会替换这个函数，不联网。
fetch_python_archive() {
    # -q 必须是第一个参数，curl 才不读用户的 ~/.curlrc。
    /usr/bin/curl -q --proto '=https' --proto-redir '=https' --tlsv1.2 -fsSL --retry 2 \
        --connect-timeout 20 -o "$2" "$1"
}

# runtime 到 bin 的每一级都必须是安装目录里的普通目录，解释器本身也必须是普通文件，
# 不能借符号链接跑到别处：probe_python 的 -f、-x 会跟着链接走并执行目标。
bundled_python_dirs_plain() {
    local path=$install_dir part
    for part in runtime "$(mac_python_name)" bin; do
        path="$path/$part"
        [[ -d $path && ! -L $path ]] || return 1
    done
    path=$(bundled_python)
    [[ -f $path && ! -L $path ]] || return 1
}

download_python() {
    local arch name expected url archive digest
    arch=$(mac_python_arch)
    name=$(mac_python_name)
    case "$arch" in
        aarch64) expected=$mac_python_sha256_aarch64 ;;
        *) expected=$mac_python_sha256_x86_64 ;;
    esac
    url="https://github.com/astral-sh/python-build-standalone/releases/download/$mac_python_release/${name/+/%2B}-install_only.tar.gz"
    printf '没有找到可用的 Python 3.10 至 3.14，下载独立 Python %s（%s）：\n%s\n' \
        "$mac_python_version" "$arch" "$url" >&2
    python_download=$(/usr/bin/mktemp -d "${TMPDIR:-/tmp}/safety-wall-python.XXXXXXXX") ||
        die "无法创建下载用的临时目录"
    archive="$python_download/python.tar.gz"
    fetch_python_archive "$url" "$archive" ||
        die "下载 Python 失败，请检查网络后重试，或用 --python 指定解释器"
    digest=$(/usr/bin/shasum -a 256 < "$archive") || die "无法计算下载文件的校验值"
    digest=${digest%% *}
    [[ $digest == "$expected" ]] ||
        die "下载的 Python 校验值不符（应为 $expected，实为 $digest），已拒绝安装"
    /bin/mkdir -- "$python_download/extract"
    /usr/bin/tar -xzf "$archive" -C "$python_download/extract" || die "无法解压下载的 Python"
    [[ -d $python_download/extract/python && ! -L $python_download/extract/python ]] ||
        die "下载的 Python 包结构不对"
    /bin/mv -- "$python_download/extract/python" "$python_download/$name"
    /bin/rm -rf -- "$archive" "$python_download/extract"
    select_python "$python_download/$name/bin/python${mac_python_version%.*}" ||
        die "下载的 Python 未通过检查"
    printf '校验通过（SHA-256 %s），安装时放进 %s/runtime/\n' "$digest" "$install_dir" >&2
}

# 持有 LaunchAgents 锁、建 venv 之前调用：把下载的 Python 移进安装目录，之后都用这一份。
place_python() {
    local name runtime
    [[ -n $python_download ]] || return 0
    name=$(mac_python_name)
    runtime=$(plain_directory_path "$install_dir/runtime") || exit 1
    ! exists "$runtime/$name" ||
        die "已有 $runtime/$name 但不能用，请删除它后重新安装"
    /bin/mkdir -p -- "$runtime"
    # 先登记再移动：移动中途被打断时，回滚也会删掉移了一半的目录。
    runtime_added="$runtime/$name"
    /bin/mv -- "$python_download/$name" "$runtime/$name"
    /bin/rm -rf -- "$python_download"
    python_download=''
    select_python "$runtime/$name/bin/python${mac_python_version%.*}" ||
        die "安装目录里的 Python 未通过检查"
}

select_python() {
    local candidate executable
    candidate=$1
    executable=$(probe_python "$candidate") || return 1
    [[ $executable == /* ]] && valid_path_text "$executable" || return 1
    # shim 可能返回其他可执行文件。复检最终写进 plist 的路径。
    if [[ $executable != "$candidate" ]]; then
        [[ $(probe_python "$executable") == "$executable" ]] || return 1
    fi
    python_path=$executable
}

search_python_path() {
    local name=$1 dir
    for dir in "${path_dirs[@]}"; do
        [[ $dir == /* && -d $dir ]] || continue
        select_python "${dir%/}/$name" && return 0
    done
    return 1
}

find_python() {
    local version candidate uv_dir
    local -a path_dirs
    IFS=: read -r -d '' -a path_dirs < <(printf '%s\0' "$search_path")
    # Bash 3.2 把空数组视为未设置。
    path_dirs+=('')
    if (( explicit_python )); then
        case "$python_choice" in
            /*) select_python "$python_choice" || die "指定的解释器未通过检查" ;;
            */*) die "--python 路径须为绝对路径" ;;
            *) search_python_path "$python_choice" || die "指定的解释器未通过检查" ;;
        esac
        return
    fi
    # 本安装以前下载过的 Python 优先：venv 建在它上面，换解释器会让依赖锁更新时 venv 换底。
    # 先核对归属（标记、记录、目录身份），再执行目录里的解释器；对不上的这里就停，和稍后的检查结果一样。
    # 本版本的 runtime 目录在就必须能用：坏了直接停下，不悄悄改用 PATH 上的 Python 让 venv 换底。
    if exists "$marker"; then
        check_ownership
        if (( owned )) && exists "$install_dir/runtime/$(mac_python_name)"; then
            bundled_python_dirs_plain && select_python "$(bundled_python)" ||
                die "安装目录里的 Python 存在但不能用：$install_dir/runtime/$(mac_python_name)。请删除这个目录后重新安装，或用 --python 指定解释器"
            return
        fi
    fi
    shopt -s nullglob
    uv_dir=${UV_PYTHON_INSTALL_DIR:-${XDG_DATA_HOME:-$home_dir/.local/share}/uv/python}
    for version in 3.14 3.13 3.12 3.11 3.10; do
        search_python_path "python$version" 2>/dev/null && return
        for candidate in "$uv_dir"/cpython-"$version"-*/bin/python"$version" \
            "$uv_dir"/cpython-"$version".*-*/bin/python"$version" \
            "/Library/Frameworks/Python.framework/Versions/$version/bin/python$version"; do
            select_python "$candidate" 2>/dev/null && return
        done
    done
    for candidate in python3 python; do
        search_python_path "$candidate" 2>/dev/null && return
    done
    download_python
}

render_plist() {
    /usr/bin/env -i "HOME=$home_dir" "PATH=$agent_path" "$python_path" -IB - \
        "$install_dir/venv/bin/python" "$label" "$install_dir" "$agent_path" "${1:-scan}" <<'PY'
import plistlib
import sys
from pathlib import Path

python, label, directory, path, command = sys.argv[1:]
root = Path(directory)
logs = root / "data" / "logs"
job = {
    "Label": label + ".tray" if command == "tray" else label,
    "ProgramArguments": [python, "-I", str(root / "main.py"), command],
    "WorkingDirectory": str(root),
    "EnvironmentVariables": {"PATH": path},
    "RunAtLoad": True,
}
if command == "tray":
    job.update(KeepAlive={"SuccessfulExit": False}, ProcessType="Interactive")
else:
    job.update(StartInterval=60, StandardOutPath=str(logs / "launchd.out.log"),
               StandardErrorPath=str(logs / "launchd.err.log"))
plistlib.dump(job, sys.stdout.buffer, sort_keys=False)
PY
}

# The scan record retains its original format. Its companion binds the tray
# plist and application digests to that same directory, inode and scan label.
dotbridge_app_digest() (
    local bundle=$1 name="${2:-Dot Bridge}" path
    for path in "$bundle" "$bundle/Contents" "$bundle/Contents/MacOS" "$bundle/Contents/Resources"; do
        [[ -d $path && ! -L $path ]] || return 1
    done
    local count files=(Contents/Info.plist "Contents/MacOS/$name" "Contents/Resources/$name.icns")
    count=$(/usr/bin/find "$bundle" -print | /usr/bin/wc -l)
    [[ -x "$bundle/Contents/MacOS/$name" ]] || return 1
    # 10 项：带审核窗口用的 python 链接、pyvenv.cfg 和 lib 链接；7 项：此前装的，只有启动脚本。
    if (( count == 10 )); then
        [[ -L $bundle/Contents/MacOS/python3 && -L $bundle/Contents/lib ]] || return 1
        files+=(Contents/pyvenv.cfg)
    elif (( count != 7 )); then
        return 1
    fi
    for path in "${files[@]}"; do
        [[ -f $bundle/$path && ! -L $bundle/$path ]] || return 1
    done
    cd -P -- "$bundle"
    {
        /usr/bin/shasum -a 256 "${files[@]}"
        if (( count == 10 )); then
            printf 'python3 -> %s\nlib -> %s\n' "$(/usr/bin/readlink Contents/MacOS/python3)" "$(/usr/bin/readlink Contents/lib)"
        fi
    } | /usr/bin/shasum -a 256 | /usr/bin/cut -d ' ' -f 1
)

check_tray_service() {
    local label=$tray_label plist_path=$tray_plist owned=$dotbridge_owned loaded
    check_service tray
    tray_loaded=$loaded
}

check_dotbridge() {
    local identity entry digest
    dotbridge_owned=0 app_owned=0 tray_digest=- app_digest=-
    legacy_owned=0 legacy_app_owned=0 legacy_digest=-
    # Both records refer to the same tray job. Prefer the current record
    # for the plist, but only use each bundle's own digest for its removal.
    for entry in "$legacy_record" "$dotbridge_record"; do
        exists "$entry" || continue
        [[ $owned == 1 && -f $entry && ! -L $entry ]] || die "Dot Bridge 安装记录归属不明"
        identity=$(installation_identity) || die "无法读取目录身份"
        tray_digest=$(/usr/bin/sed -n '5p' "$entry")
        digest=$(/usr/bin/sed -n '6p' "$entry")
        [[ ( $tray_digest == - || $tray_digest =~ ^[a-f0-9]{64}$ ) &&
           ( $digest == - || $digest =~ ^[a-f0-9]{64}$ ) ]] &&
            /usr/bin/cmp -s "$entry" <(printf '%s\n%s\n%s\n' "$identity" "$tray_digest" "$digest") ||
            die "Dot Bridge 安装记录与目录或 Label 不匹配"
        dotbridge_owned=1
        if [[ $entry == "$legacy_record" ]]; then
            legacy_owned=1 legacy_digest=$digest
            if exists "$legacy_app" && [[ $(dotbridge_app_digest "$legacy_app" "$legacy_name") == "$digest" ]]; then
                legacy_app_owned=1
            fi
        else
            app_digest=$digest
        fi
    done
    if exists "$tray_plist"; then
        [[ $dotbridge_owned == 1 && -f $tray_plist && ! -L $tray_plist && $(plist_digest "$tray_plist") == "$tray_digest" ]] ||
            die "同名托盘 plist 与安装记录不匹配"
    fi
    if exists "$dotbridge_app" && [[ $dotbridge_owned == 1 && $(dotbridge_app_digest "$dotbridge_app") == "$app_digest" ]]; then
        app_owned=1
    fi
    check_tray_service
}

owns_mac_python() {
    local pid=$1 command=$2 line cwd executable suffix launcher owner status
    [[ $pid =~ ^[0-9]+$ ]] || return 1
    read -r owner status < <(/bin/ps -p "$pid" -o uid= -o stat=) || return 1
    [[ $owner == "$EUID" && $status != Z* ]] || return 1
    executable=$(/bin/ps -ww -p "$pid" -o comm=) || return 1
    [[ ${executable##*/} =~ ^[Pp]ython([0-9]+(\.[0-9]+)*t?)?$ ]] || return 1
    line=$(/bin/ps -ww -p "$pid" -o command=) || return 1
    if [[ $command == ui ]]; then
        while [[ $line == *" --stay" || $line == *" --client" || $line == *" --wait" ]]; do line=${line% *}; done
    fi
    case "$line" in
        *" $install_dir/main.py $command") suffix=" $install_dir/main.py $command" ;;
        *" main.py $command"|*" ./main.py $command")
            cwd=$(/usr/sbin/lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | /usr/bin/sed -n 's/^n//p')
            [[ $cwd -ef $install_dir ]] || return 1
            if [[ $line == *" ./main.py $command" ]]; then suffix=" ./main.py $command"; else suffix=" main.py $command"; fi ;;
        *) return 1 ;;
    esac
    launcher=${line%"$suffix"}
    while [[ $launcher =~ [[:space:]]-[IBSEsu]+$ ]]; do launcher=${launcher% *}; done
    [[ $launcher == "$executable" || $launcher -ef $executable || $launcher == "$install_dir/venv/bin/python" ||
       $launcher =~ ^[Pp]ython([0-9]+(\.[0-9]+)*t?)?$ ]]
}

stop_owned_python() {
    local pid=$1 command=$2 i
    owns_mac_python "$pid" "$command" || return 0
    kill -TERM "$pid" 2>/dev/null || ! owns_mac_python "$pid" "$command" || die "无法停止 $command"
    for ((i=0; i<50; i++)); do owns_mac_python "$pid" "$command" || return 0; /bin/sleep 0.1; done
    ! owns_mac_python "$pid" "$command" || die "$command 没有退出"
}

stop_review_windows() {
    local install_dir=$1 pid candidates
    # ui.lock is a JSON PID record, not a kernel lock. Check live invocations
    # (including a window still starting) before signalling this user's Python.
    candidates=$(/usr/bin/pgrep -U "$(/usr/bin/id -u)" -f 'main\.py[[:space:]]+ui([[:space:]]|$)') ||
        [[ $? == 1 ]] || die "无法查询审核窗口"
    for pid in $candidates; do stop_owned_python "$pid" ui; done
}

stop_dotbridge_tray() {
    local pid lock="$install_dir/data/tray.lock"
    printf '停止本安装的托盘 %s\n' "$tray_label"
    (( ! dry_run )) || return 0
    if (( tray_loaded )); then /bin/launchctl bootout "$domain/$tray_label" || die "无法停止托盘 LaunchAgent"; fi
    # Manually started trays also hold the same kernel lock. Restrict the
    # process match to its open file, user and exact entry point/subcommand.
    [[ -f $lock && ! -L $lock ]] || return 0
    for pid in $(/usr/sbin/lsof -t "$lock" 2>/dev/null); do
        stop_owned_python "$pid" tray
    done
}

publish_dotbridge() (
    # Caller holds the LaunchAgents change lock and has stopped the old tray.
    local install_entry=$1 work app_work='' new_digest=- new_app_digest=$app_digest
    local saved_record=0 saved_plist=0 saved_app=0 wrote_record=0 wrote_plist=0 wrote_app=0 boot=0
    local saved_legacy_record=0 saved_legacy_app=0
    work=$(/usr/bin/mktemp -d "$agent_dir/.dotbridge-update.XXXXXXXX")
    restore_dotbridge() {
        local rc=$? failed=0
        trap - EXIT
        if (( rc )); then
            if (( boot )); then
                if (check_dotbridge && (( tray_loaded ))); then /bin/launchctl bootout "$domain/$tray_label" || failed=1; fi
            fi
            if (( wrote_plist )); then /bin/rm -f -- "$tray_plist" || failed=1; fi
            if (( saved_plist )); then /bin/mv -- "$work/old.plist" "$tray_plist" || failed=1; fi
            if (( wrote_record )); then /bin/rm -f -- "$dotbridge_record" || failed=1; fi
            if (( saved_record )); then /bin/mv -- "$work/old.record" "$dotbridge_record" || failed=1; fi
            if (( wrote_app )); then /bin/mv -- "$dotbridge_app" "$app_work/failed.app" || failed=1; fi
            if (( saved_app )); then /bin/mv -- "$app_work/old.app" "$dotbridge_app" || failed=1; fi
            if (( saved_legacy_app )); then /bin/mv -- "$app_work/legacy.app" "$legacy_app" || failed=1; fi
            if (( saved_legacy_record )); then /bin/mv -- "$work/legacy.record" "$legacy_record" || failed=1; fi
        fi
        if (( failed )); then printf 'Dot Bridge 恢复未完成，备份在 %s、%s\n' "$work" "$app_work" >&2
        else /bin/rm -rf -- "$work"; [[ -z $app_work ]] || /bin/rm -rf -- "$app_work"; fi
        exit "$rc"
    }
    trap restore_dotbridge EXIT
    trap 'exit 1' HUP INT TERM
    check_ownership
    check_dotbridge
    if (( install_entry )); then
        ! exists "$dotbridge_app" || (( app_owned )) || die "已有 Dot Bridge.app 与安装记录不匹配"
        /bin/mkdir -p -- "$apps_dir"
        app_work=$(/usr/bin/mktemp -d "$apps_dir/.dotbridge-update.XXXXXXXX")
        "$python_path" -IB "$install_dir/install_snapshot.py" --dotbridge-app "$install_dir" "$app_work/new.app"
        new_app_digest=$(dotbridge_app_digest "$app_work/new.app") || die "无法核对 Dot Bridge.app"
    fi
    if [[ $tray_choice == on ]]; then
        render_plist tray > "$work/new.plist"
        /usr/bin/plutil -lint "$work/new.plist" >/dev/null
        new_digest=$(plist_digest "$work/new.plist")
    fi
    { installation_identity; printf '%s\n%s\n' "$new_digest" "$new_app_digest"; } > "$work/new.record"
    if (( install_entry && legacy_owned )); then
        # Keep backups until both registration and the preference write succeed.
        if (( legacy_app_owned )); then
            [[ $(dotbridge_app_digest "$legacy_app" "$legacy_name") == "$legacy_digest" ]] || die "旧版应用内容已更改"
            /bin/mv -- "$legacy_app" "$app_work/legacy.app"; saved_legacy_app=1
        elif exists "$legacy_app"; then
            printf '保留与安装记录不匹配的旧版入口 %s\n' "$legacy_app" >&2
        fi
        /bin/mv -- "$legacy_record" "$work/legacy.record"; saved_legacy_record=1
    fi
    if exists "$dotbridge_record"; then /bin/mv -- "$dotbridge_record" "$work/old.record"; saved_record=1; fi
    if exists "$tray_plist"; then /bin/mv -- "$tray_plist" "$work/old.plist"; saved_plist=1; fi
    if (( install_entry )); then
        if (( app_owned )); then /bin/mv -- "$dotbridge_app" "$app_work/old.app"; saved_app=1; fi
        /bin/mv -- "$app_work/new.app" "$dotbridge_app"; wrote_app=1
    fi
    /bin/mv -- "$work/new.record" "$dotbridge_record"; wrote_record=1
    if [[ $tray_choice == on ]]; then
        /bin/mv -- "$work/new.plist" "$tray_plist"; wrote_plist=1
        boot=1
        /bin/launchctl bootstrap "$domain" "$tray_plist"
    fi
    "$python_path" -IB "$install_dir/install_snapshot.py" --tray-setting "$install_dir" "$tray_choice"
)

check_install_contents() (
    local entry
    shopt -s dotglob nullglob
    if (( ! owned )); then
        for entry in "$install_dir"/*; do
            case "${entry##*/}" in
                config.json|data|empty-hooks) ;;
                *) die "已有目录含未登记的文件：$entry" ;;
            esac
        done
    fi
    for entry in data data/logs empty-hooks; do
        if exists "$install_dir/$entry"; then
            [[ -d $install_dir/$entry && ! -L $install_dir/$entry ]] ||
                die "需要普通目录：$install_dir/$entry"
        fi
    done
    for entry in "$install_dir/empty-hooks"/*; do
        die "empty-hooks 必须为空：$entry"
    done
)

cleanup_install() {
    local status=$? item restore_failed=0
    trap - EXIT
    trap '' HUP INT TERM
    if (( updating && ! committed )); then
        if (( bootstrap_attempted )); then
            # bootstrap 若部分成功，先确认并移除本次加载的任务。
            local current
            if check_service_for_rollback; then
                /bin/launchctl bootout "$domain/$label" || restore_failed=1
            else
                current=$?
                if (( current != 113 )); then restore_failed=1; fi
            fi
        fi
        for item in "${release_files[@]}"; do
            if ! exists "$stage/new/$item"; then
                if ! /bin/mv -- "$install_dir/$item" "$stage/new/$item"; then
                    restore_failed=1
                    continue
                fi
            fi
            if exists "$stage/old/$item"; then
                /bin/mv -- "$stage/old/$item" "$install_dir/$item" || restore_failed=1
            fi
        done
        if [[ -f $stage/environment/changed ]]; then
            "$python_path" -IB "$script_dir/install_venv.py" "$install_dir" \
                --backup "$stage/environment" --restore || restore_failed=1
        fi
        # venv 已还原到旧底，本次下载放进来的 Python 不再有人用。
        if [[ -n $runtime_added ]]; then
            /bin/rm -rf -- "$runtime_added" || restore_failed=1
            /bin/rmdir -- "$install_dir/runtime" 2>/dev/null || :
        fi
        if [[ $marker -ef $stage/new/.safety-wall-install ]]; then
            /bin/rm -f -- "$marker" || restore_failed=1
        fi
        for item in "$plist_path" "$record"; do
            if [[ ! -e $agent_stage/new/${item##*/} ]]; then
                if [[ -e $agent_stage/old/${item##*/} ]]; then
                    /bin/mv -f -- "$agent_stage/old/${item##*/}" "$item" || restore_failed=1
                else
                    /bin/rm -f -- "$item" || restore_failed=1
                fi
            fi
        done
        if (( stopped )) && (( ! restore_failed )); then
            /bin/launchctl bootstrap "$domain" "$plist_path" || restore_failed=1
        fi
        if (( tray_stopped && ! restore_failed )); then
            /bin/launchctl bootstrap "$domain" "$tray_plist" || restore_failed=1
        fi
        if (( restore_failed )); then
            printf '自动恢复未完成，备份位于 %s 和 %s\n' "$stage" "$agent_stage" >&2
        fi
    fi
    if (( ! restore_failed )); then
        [[ -z $stage ]] || /bin/rm -rf -- "$stage"
        [[ -z $agent_stage ]] || /bin/rm -rf -- "$agent_stage"
    fi
    [[ -z $change_lock ]] || /bin/rmdir -- "$change_lock"
    [[ -z $python_download ]] || /bin/rm -rf -- "$python_download"
    exit "$status"
}

check_service_for_rollback() (
    owned=1
    if check_service; then
        (( loaded )) && return 0
        return 113
    fi
)

install_main() {
    local input_script_dir=${BASH_SOURCE[0]} search_path=${PATH:-} account agent_path
    local python_choice=${SAFETY_WALL_PYTHON:-} explicit_python=0 python_path='' dry_run=0
    local repo sha backend='' choice requested_dir='' requested_label=''
    local tray_choice=ask tray_stopped=0 wizard=0 detect=0 existing_dir
    local home_dir script_dir install_dir label agent_dir marker plist_path record domain owned loaded
    local change_lock='' stage='' agent_stage='' item stopped=0 updating=0 committed=0 bootstrap_attempted=0
    local python_download='' runtime_added=''
    local -a release_files=(main.py swall bridge-template config.example.json README.md install_mac.sh uninstall_mac.sh
                            requirements-ui.txt requirements-ui-build.txt install_venv.py install_snapshot.py LICENSE NOTICE)
    local action=安装
    [[ $input_script_dir == */* ]] && input_script_dir=${input_script_dir%/*} || input_script_dir=.
    export PATH=/usr/bin:/bin:/usr/sbin:/sbin
    [[ -z $python_choice ]] || explicit_python=1
    while (( $# )); do
        case "$1" in
            -h|--help)
                cat <<'EOF'
用法：bash install_mac.sh [--detect] [--backend claude|codex|agy|none] [--open-wizard] [--tray | --no-tray] [--python 路径或命令] [--install-dir 绝对路径] [--label 名称] [--dry-run]
也可通过 SAFETY_WALL_PYTHON 指定 Python，--python 优先。
默认安装到 ~/groupchat-safety-wall，Label 为 com.rabbitdobi.groupchatsafetywall。
--tray / --no-tray 启用或关闭托盘登录启动。重装默认保留已有选择。
--dry-run 预览配置、Claude 设置、扫描及托盘任务、Dot Bridge.app 入口。
EOF
                return 0
                ;;
            --backend|--me|--python|--install-dir|--label)
                [[ -n ${2:-} && $2 != --* ]] || die "$1 需要非空参数"
                case "$1" in
                    --backend)
                        case "$2" in
                            claude|codex|agy|none|api-openai|api-anthropic|api-gemini) backend=$2 ;;
                            *) die "--backend 必须是 claude、codex、agy、none 或已配置的 API 后端" ;;
                        esac ;;
                    --me) printf '%s\n' '已忽略 --me，请在添加群组时指定身份。' >&2 ;;
                    --python) python_choice=$2; explicit_python=1 ;;
                    --install-dir) requested_dir=$2 ;;
                    --label) requested_label=$2 ;;
                esac
                shift 2
                ;;
            --tray|--no-tray)
                [[ $tray_choice == ask ]] || die "--tray 和 --no-tray 只能选一个"
                if [[ $1 == --tray ]]; then tray_choice=on; else tray_choice=off; fi
                shift ;;
            --detect) detect=1; shift ;;
            --open-wizard) wizard=2; shift ;;
            --dry-run) dry_run=1; shift ;;
            *) die "未知参数 $1，请查看 --help" ;;
        esac
    done

    init_mac_paths "${input_script_dir:-/}"
    label=${requested_label:-$label}
    [[ $label =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*$ && ${#label} -le 220 ]] || die "Label 含无效字符或太长"
    find_mac_install
    if (( detect )); then print_mac_detection; return; fi
    if [[ -n $existing_dir ]]; then
        if [[ -n $requested_dir && ! $requested_dir -ef $existing_dir ]]; then
            die "已安装在 $existing_dir，每个用户只能有一份。升级请省略目录或指定 $existing_dir；换位置请先卸载。"
        fi
        [[ -z $requested_label || $label == "$requested_label" ]] || die "已有安装使用 Label $label，请沿用原设置"
        install_dir=$existing_dir
        if [[ -z $requested_dir && -t 0 && $dry_run == 0 ]]; then
            printf '将在原位置升级 %s，回车继续：' "$install_dir" >&2
            IFS= read -r choice || die "未确认升级"
        fi
    elif [[ -z $requested_dir && -t 0 && $dry_run == 0 ]]; then
        printf '安装到哪里？回车使用默认位置 %s：' "$install_dir" >&2
        IFS= read -r requested_dir || die "无法读取目录"
    fi
    install_dir=${requested_dir:-$install_dir}
    check_target_path
    [[ $home_dir != *:* ]] || die "HOME 中的冒号无法写入 LaunchAgent 的 PATH"
    account=$(/usr/bin/id -un)
    agent_path=$(agent_search_path)
    # 下载到临时目录的 Python 在中途失败时删掉；成功安装时 place_python 已把它移走。
    trap '[[ -z ${python_download:-} ]] || /bin/rm -rf -- "$python_download"' EXIT
    find_python
    if [[ -z $backend ]]; then
        backend=$("$python_path" -IB "$script_dir/install_snapshot.py" --configured-backend "$install_dir") || exit 1
        if [[ -n $backend ]]; then
            printf '沿用已配置的 AI 后端：%s\n' "$backend"
        fi
    fi
    if [[ -z $backend && ! -t 0 ]]; then
        backend=none
        printf '%s\n' '非交互安装未指定后端，先跳过 AI 分析（none），可在安装引导中选择。'
    elif [[ -z $backend ]]; then
        printf '%s\n' '选择你使用的 AI 助手：1) Claude  2) Codex  3) Antigravity (agy)  4) 先跳过（不做 AI 分析，本地检查照常运行）' >&2
        IFS= read -r choice || die "无法读取选择，请使用 --backend"
        case "$choice" in
            1) backend=claude ;;
            2) backend=codex ;;
            3) backend=agy ;;
            4) backend=none ;;
            *) die "无效选择，请输入 1、2、3 或 4" ;;
        esac
    fi
    if [[ $wizard == 0 && -t 0 && $tray_choice != off ]]; then wizard=1; fi
    tray_choice=$("$python_path" -IB "$script_dir/install_snapshot.py" --tray-choice "$install_dir" "$tray_choice") || exit 1
    local -a setup_args=(--search-path "$agent_path:$search_path")
    repo=$script_dir
    while [[ -n $repo && ! -e $repo/.git ]]; do repo=${repo%/*}; done
    if [[ -n $repo ]]; then
        sha=$(PATH="$agent_path:$search_path" "$python_path" -IB "$script_dir/install_snapshot.py" --snapshot-head "$repo" "$install_dir") || die "无法确定已审阅的提交"
    fi
    if (( dry_run )); then
        check_ownership
        check_dotbridge
        ! exists "$dotbridge_app" || (( app_owned )) || die "已有 Dot Bridge.app 与安装记录不匹配"
        if (( legacy_app_owned )); then printf '替换旧版入口 %s\n' "$legacy_app"; fi
        stop_dotbridge_tray
        printf '替换已有程序文件前，停止本安装的审核窗口：%s\n' "$install_dir"
        printf '安装入口 %s，tray_enabled=%s\n' "$dotbridge_app" "$tray_choice"
        if [[ $tray_choice == on ]]; then
            printf '注册并启动 %s\n' "$tray_label"
            render_plist tray
        else printf '移除本安装的 %s\n' "$tray_label"; fi
        "$python_path" -IB "$script_dir/install_snapshot.py" --config-only "$install_dir" \
            "$script_dir/config.example.json" "$backend" "${setup_args[@]}"
        render_plist
        if [[ -n $python_download ]]; then
            printf '实际安装时把下载的 Python 放进 %s/runtime/%s，venv 建在它上面\n' "$install_dir" "$(mac_python_name)"
            /bin/rm -rf -- "$python_download"
        fi
        # 局部变量随 return 消失，trap 留到脚本退出时会读不到它。
        trap - EXIT
        return
    fi

    umask 077
    check_ownership
    check_install_contents
    /bin/mkdir -p -- "$agent_dir"
    trap cleanup_install EXIT
    trap 'exit 1' HUP INT TERM
    lock_changes
    check_target_path
    check_ownership
    check_install_contents
    check_service
    check_dotbridge
    ! exists "$dotbridge_app" || (( app_owned )) || die "已有 Dot Bridge.app 与安装记录不匹配"

    /bin/mkdir -p -- "$install_dir/data/logs" "$install_dir/empty-hooks"
    stage=$(/usr/bin/mktemp -d "$install_dir/.safety-wall-update.XXXXXXXX")
    agent_stage=$(/usr/bin/mktemp -d "$agent_dir/.safety-wall-update.XXXXXXXX")
    /bin/mkdir -- "$stage/new" "$stage/old" "$agent_stage/new" "$agent_stage/old"
    if [[ -n $repo ]]; then
        PATH="$agent_path:$search_path" "$python_path" -IB "$script_dir/install_snapshot.py" --stage-mac "$install_dir" "$repo" "$sha" "$script_dir" "$stage/new" "${release_files[@]}"
    else
        # A standalone distribution has no Git object database or claimed SHA.
        for item in "${release_files[@]}"; do
            /usr/bin/rsync -r --exclude='__pycache__/' --exclude='*.pyc' --exclude='*.pyo' -- "$script_dir/$item" "$stage/new/"
        done
    fi
    # 安装的提交号（同 Windows）：health 的 code 靠它在更新后清零连续计数。
    # 独立发行包没有 Git 提交，写空文件，免得留下上一次的旧提交号。
    if [[ -n $repo ]]; then printf '%s\n' "$sha" > "$stage/new/installed_commit.txt"
    else : > "$stage/new/installed_commit.txt"; fi
    release_files+=(installed_commit.txt)
    for item in "${release_files[@]}"; do
        exists "$stage/new/$item" || die "未能准备发行文件：$item"
    done
    "$python_path" -IB "$stage/new/install_snapshot.py" --config-only "$install_dir" \
        "$stage/new/config.example.json" "$backend" "${setup_args[@]}" \
        --output "$stage/new/config.json"
    release_files+=(config.json)
    render_plist > "$agent_stage/new/${plist_path##*/}"
    /usr/bin/plutil -lint "$agent_stage/new/${plist_path##*/}" >/dev/null
    local digest
    digest=$(plist_digest "$agent_stage/new/${plist_path##*/}") || die "无法计算新 plist 的校验值"
    installation_identity > "$stage/new/.safety-wall-install"
    { /bin/cat "$stage/new/.safety-wall-install"; printf '%s\n' "$digest"; } > "$agent_stage/new/${record##*/}"
    for item in "$plist_path" "$record"; do
        if exists "$item"; then /bin/cp -p -- "$item" "$agent_stage/old/"; fi
    done
    check_ownership
    check_service
    check_dotbridge
    if (( loaded )); then
        /bin/launchctl bootout "$domain/$label" || die "无法卸载旧任务"
        stopped=1
    fi

    updating=1
    tray_stopped=$tray_loaded
    stop_dotbridge_tray
    place_python
    SAFETY_WALL_CLOSE_REVIEW=1 "$python_path" -IB "$stage/new/install_venv.py" "$install_dir" --backup "$stage/environment"
    if (( owned )); then
        printf '替换程序文件前，停止本安装的审核窗口：%s\n' "$install_dir"
        stop_review_windows "$install_dir"
    fi
    if (( ! owned )); then
        /bin/ln -- "$stage/new/.safety-wall-install" "$marker" || die "无法登记安装目录"
    fi
    for item in "${release_files[@]}"; do
        if exists "$install_dir/$item"; then /bin/mv -- "$install_dir/$item" "$stage/old/"; fi
        /bin/mv -- "$stage/new/$item" "$install_dir/$item"
    done
    /bin/mv -f -- "$agent_stage/new/${record##*/}" "$record"
    /bin/mv -f -- "$agent_stage/new/${plist_path##*/}" "$plist_path"
    bootstrap_attempted=1
    /bin/launchctl bootstrap "$domain" "$plist_path" || die "无法加载新任务"
    publish_dotbridge 1
    committed=1
    if [[ $ownership_record != "$record" ]]; then /bin/rm -f -- "$ownership_record"; fi
    printf '已安装 %s，扫描间隔为 60 秒。\n' "$label"
    local -a finish_args=(--finish "$install_dir")
    if (( wizard )); then
        if (( owned && wizard != 2 )); then finish_args+=(--wizard upgrade)
        else finish_args+=(--wizard fresh); fi
    fi
    PATH="$agent_path:$search_path" "$python_path" -IB "$install_dir/install_snapshot.py" "${finish_args[@]}"
    exit 0
}

tray_control() {
    local action=托盘 operation=$1 change_lock='' dry_run=0 agent_path python_path tray_choice restore_tray=0
    local quitting_pid=${2:-} input_dir=${BASH_SOURCE[0]}
    case "$operation" in enable) tray_choice=on ;; disable) tray_choice=off ;; *) die "未知的托盘操作" ;; esac
    [[ -z $quitting_pid || ( $operation == disable && $quitting_pid =~ ^[1-9][0-9]*$ ) ]] || die "无效的托盘进程"
    export PATH=/usr/bin:/bin:/usr/sbin:/sbin
    umask 077
    [[ $input_dir == */* ]] && input_dir=${input_dir%/*} || input_dir=.
    init_mac_paths "${input_dir:-/}"
    install_dir=$script_dir
    [[ -f $install_dir/.safety-wall-install && ! -L $install_dir/.safety-wall-install ]] || die "没有安装标记"
    label=$(/usr/bin/sed -n '2p' "$install_dir/.safety-wall-install")
    check_target_path
    lock_changes
    # EXIT runs after a function returns, so release explicitly on success.
    trap 'if (( restore_tray )) && (check_dotbridge && (( ! tray_loaded )) && [[ -f $tray_plist ]]); then
              /bin/launchctl bootstrap "$domain" "$tray_plist" || printf "请重新启用 %s\n" "$tray_label" >&2
          fi
          /bin/rmdir -- "$change_lock"' EXIT
    trap 'exit 1' HUP INT TERM
    check_ownership
    check_dotbridge
    (( owned )) || die "无法确认安装目录"
    agent_path=$(agent_search_path)
    python_path="$install_dir/venv/bin/python"
    restore_tray=$tray_loaded
    if [[ -z $quitting_pid ]]; then stop_dotbridge_tray; fi
    if (( dotbridge_owned )) || [[ $operation == enable ]]; then
        publish_dotbridge 0
    else
        "$python_path" -IB "$install_dir/install_snapshot.py" --tray-setting "$install_dir" off
    fi
    restore_tray=0
    if [[ -n $quitting_pid ]]; then
        printf 'DOTBRIDGE_DISABLED\n'
        if (( tray_loaded )); then
            local i
            for ((i=0; i<100; i++)); do kill -0 "$quitting_pid" 2>/dev/null || break; /bin/sleep 0.1; done
            /bin/launchctl bootout "$domain/$tray_label" || die "无法卸载已关闭的托盘任务"
        fi
    fi
    /bin/rmdir -- "$change_lock"
    trap - EXIT
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    if [[ ${1:-} == --owns-review && $# == 3 ]]; then install_dir=$2; owns_mac_python "$3" ui
    elif [[ ${1:-} == --close-review && $# == 2 ]]; then stop_review_windows "$2"
    elif [[ ${1:-} == --tray-control && ( $# == 2 || $# == 3 ) ]]; then shift; tray_control "$@"
    else install_main "$@"; fi
fi
