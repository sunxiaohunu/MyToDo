"""开机自启注册表读写测试(用假 winreg,不碰真实注册表)。"""

import sys
from pathlib import Path

from sticky_tasks import autostart


class _FakeWinreg:
    """只实现 autostart 用到的那几个接口,值存在内存里。"""

    HKEY_CURRENT_USER = "HKCU"
    KEY_SET_VALUE = 1
    REG_SZ = 1

    def __init__(self):
        self.values = {}
        self.fail = False

    def OpenKey(self, root, path):
        if self.fail or path != autostart.RUN_KEY or not self.values:
            raise FileNotFoundError(path)
        return self

    def CreateKeyEx(self, root, path, reserved=0, access=0):
        if self.fail:
            raise OSError("access denied")
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def QueryValueEx(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], self.REG_SZ

    def SetValueEx(self, key, name, reserved, kind, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]


def test_set_and_clear_startup_entry(monkeypatch):
    fake = _FakeWinreg()
    monkeypatch.setattr(autostart, "winreg", fake)

    assert autostart.is_enabled() is False
    assert autostart.set_enabled(True) is True
    assert autostart.is_enabled() is True
    assert fake.values[autostart.APP_NAME] == autostart._command()

    assert autostart.set_enabled(False) is True
    assert autostart.is_enabled() is False


def test_set_startup_entry_reports_failure(monkeypatch):
    fake = _FakeWinreg()
    fake.fail = True
    monkeypatch.setattr(autostart, "winreg", fake)

    assert autostart.set_enabled(True) is False
    assert autostart.is_enabled() is False


def test_command_quotes_frozen_executable(monkeypatch, tmp_path):
    exe = tmp_path / "Just Do It.exe"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))

    assert autostart._command() == f'"{exe}"'


def test_command_uses_pythonw_for_source_run(monkeypatch, tmp_path):
    python = tmp_path / "python.exe"
    pythonw = tmp_path / "pythonw.exe"
    python.write_bytes(b"")
    pythonw.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    monkeypatch.setattr(sys, "executable", str(python))

    main_py = Path(autostart.__file__).resolve().parent.parent / "main.py"
    assert autostart._command() == f'"{pythonw}" "{main_py}"'
