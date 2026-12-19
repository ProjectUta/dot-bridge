"""Install-relative defaults shared by device previews and file operations."""
from .device_attachments import basename
from .state import safe_child


def receive_folder(store):
    return safe_child(store.data.parent, "文件")  # i18n: wire


def staging_folder(store, *parts):
    return safe_child(store.data, "device-staging", *parts)


def clone_folder(store, repo):
    return store.data.parent / "项目" / basename(repo)  # i18n: wire
