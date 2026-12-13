"""模拟运行、睡眠、校时和重启的测试时钟。

调用它得到 health.now() 那样的时间戳 {wall, awake, cont}：
- advance：醒着过了这么久，三个钟一起走；
- sleep：睡眠、休眠，墙钟和连续时间走，醒着时间不走；
- set_wall、shift_wall：改时钟、换时区，只动墙钟；
- reboot：关机再开机，醒着时间和连续时间从头开始，墙钟照走。
"""


class FakeClock:
    def __init__(self, wall=1_800_000_000.0, awake=5000.0, cont=6000.0):
        self.wall, self.awake, self.cont = float(wall), float(awake), float(cont)

    def __call__(self):
        return {"wall": self.wall, "awake": self.awake, "cont": self.cont}

    def advance(self, seconds):
        self.wall += seconds
        self.awake += seconds
        self.cont += seconds
        return self()

    def sleep(self, seconds):
        self.wall += seconds
        self.cont += seconds
        return self()

    def set_wall(self, wall):
        self.wall = float(wall)
        return self()

    def shift_wall(self, seconds):
        self.wall += seconds
        return self()

    def reboot(self, down=60.0, *, awake=0.0, cont=None):
        """关机 down 秒后开机，醒着 awake 秒（连续时间默认同 awake）。"""
        self.wall += down
        self.awake = float(awake)
        self.cont = float(awake if cont is None else cont)
        return self()

    def ago(self, seconds):
        """现在之前 seconds 个醒着秒的时间戳（中间没睡过、没改时钟）。"""
        return {"wall": self.wall - seconds, "awake": self.awake - seconds, "cont": self.cont - seconds}
