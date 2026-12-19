"""A device alarm stored while signed out must not keep asking to sign in once the login is back."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swall import devices
from swall.state import Store


class StaleLoginWarningTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "data")
        with self.store.edit() as state:
            state["devices"] = dict(status="alarm", warning=devices.LOGIN_NEEDED,
                                    repo=dict(key="Fern/devices", me="laptop"))

    def status(self, signed_in):
        with patch.object(devices, "_signed_in", return_value=signed_in):
            with patch.dict("os.environ", {"DOT_BRIDGE_LANG": "zh"}):
                return devices.status(self.store)

    def test_login_advice_stays_while_signed_out(self):
        result = self.status(False)
        self.assertEqual(result["status"], "alarm")
        self.assertIn("GitHub", result["warning"])

    def test_restored_login_asks_for_a_resync_and_keeps_messaging_paused(self):
        result = self.status(True)
        self.assertEqual(result["status"], "alarm")
        self.assertNotIn("GitHub", result["warning"])
        self.assertEqual(devices.RESYNC, "请重新同步设备")
        with self.store.edit() as state:
            self.assertEqual(state["devices"]["warning"], devices.LOGIN_NEEDED)  # display only, state untouched


if __name__ == "__main__":
    unittest.main()
