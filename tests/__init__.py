"""本机群聊安全墙的标准库测试。"""
from swall import health

# 测试进程里不许真的设 faulthandler 自限或 SIGTERM 处理；忘了注入的测试会抛 ForbiddenInTests（TST-2）。
health.TEST_MODE = True
