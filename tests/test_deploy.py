"""Local installation tests use disposable directories and no personal settings."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from tools import deploy


class Deployment(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "新电脑 缠图"
        for name in deploy.REQUIRED:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"{}")
        self.config = self.root / "行情接口配置.json"
        self.key = self.root / ".local" / "同花顺API密钥.txt"

    def test_initial_and_repeat_install(self):
        deploy.prepare(self.root)
        self.assertEqual(self.config.read_bytes(), b"{}")
        self.assertEqual(self.key.read_bytes(), b"")
        saved = [self.config, self.key, self.key.parent / "ashare.sqlite"]
        for file in saved:
            file.write_bytes(b"existing-test-value")
        deploy.prepare(self.root)
        self.assertTrue(all(p.read_bytes() == b"existing-test-value" for p in saved))

    def test_incomplete_folder(self):
        (self.root / "web" / "index.html").unlink()
        with self.assertRaisesRegex(ValueError, "index.html"):
            deploy.prepare(self.root)
        self.assertFalse(self.config.exists())

    def test_bundled_install_never_uses_index(self):
        online = deploy.install_args(self.root)
        self.assertIn("--require-hashes", online)
        self.assertIn("https://pypi.org/simple", online)
        (self.root / "wheels").mkdir()
        offline = deploy.install_args(self.root)
        self.assertIn("--require-hashes", offline)
        self.assertIn("--no-index", offline)
        self.assertIn(str(self.root / "wheels"), offline)
        self.assertNotIn("--index-url", offline)

    def test_runtime_requirements(self):
        with mock.patch.object(deploy.sysconfig, "get_platform", return_value="win-amd64"), \
             mock.patch.object(deploy.sysconfig, "get_config_var", return_value=0), \
             mock.patch.object(deploy.sys, "version_info", (3, 11)):
            self.assertTrue(deploy.supported())
            with mock.patch.object(deploy.sys, "version_info", (3, 10)):
                self.assertFalse(deploy.supported())
            with mock.patch.object(deploy.sysconfig, "get_platform", return_value="win32"):
                self.assertFalse(deploy.supported())
            with mock.patch.object(deploy.sysconfig, "get_config_var", return_value=1):
                self.assertFalse(deploy.supported())
