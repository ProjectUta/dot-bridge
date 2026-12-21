"""Install-relative defaults shared by device previews and file operations."""
from .device_attachments import basename
from .locations import root_of_data
from .state import safe_child


def receive_folder(store):
    return safe_child(root_of_data(store.data), "文件")  # i18n: wire


def staging_folder(store, *parts):
    return safe_child(store.data, "device-staging", *parts)


def clone_folder(store, repo):
    return root_of_data(store.data) / "项目" / basename(repo)  # i18n: wire
