"""软件目录与本地数据文件路径。

用户数据存放在 %APPDATA%\\Just Do It,与安装目录解耦:
安装/更新/卸载覆盖程序文件时不会碰到数据。
旧便携版(程序目录内 .sticky_tasks)与改名前的旧数据目录
(%APPDATA%\\MyToDo)在首次启动时一次性迁入。
"""

import os
import shutil
import sys
from pathlib import Path

APP_DIR_NAME = "Just Do It"
OLD_APP_DIR_NAME = "MyToDo"
LEGACY_DIR_NAME = ".sticky_tasks"
_DATA_FILES = ("tasks.json", "settings.json")


def software_dir() -> Path:
    """返回源码入口或打包后可执行文件所在目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _migrate_legacy_data(target: Path) -> None:
    """新数据目录为空时,从旧位置复制 tasks/settings 过来。

    来源按顺序:程序目录旁旧便携版的 .sticky_tasks、改名前的
    旧数据目录 %APPDATA%\\MyToDo。只迁一次:目标目录已有任何
    文件即跳过;只复制不删除旧文件,失败静默(不影响启动,
    用户仍得到全新空数据)。
    """
    try:
        if any(target.iterdir()):
            return
    except FileNotFoundError:
        pass
    except OSError:
        return
    sources = (
        software_dir() / LEGACY_DIR_NAME,
        target.parent / OLD_APP_DIR_NAME,
    )
    for name in _DATA_FILES:
        for src_dir in sources:
            src = src_dir / name
            if src.is_file():
                try:
                    target.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, target / name)
                except OSError:
                    pass
                break


def data_dir() -> Path:
    """用户数据目录(%APPDATA%\\Just Do It),取用时顺带做旧数据迁移。"""
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    target = Path(base) / APP_DIR_NAME
    _migrate_legacy_data(target)
    return target


DATA_DIR = data_dir()
TASKS_FILE = DATA_DIR / "tasks.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
