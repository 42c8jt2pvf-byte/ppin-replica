"""开机自启：只动 HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run 下的 ``PPinReplica`` 一个值。

- ``set_autostart(True, cmd)`` 写，``set_autostart(False, cmd)`` 删，其余键一概不碰；
- ``is_autostart()`` 只读，返回 bool，读不到就是 False；
- ``launch_command()`` 拼 ``"<python.exe>" "<entry main.py>"``，打包成 exe 时只给 exe 本身。

命令行整串带引号写进注册表，路径里有空格也不会被 Windows 拆坏。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

RUN_KEY: str = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME: str = "PPinReplica"
ENTRY_NAME: str = "main.py"


def _winreg():
    """延迟导入 winreg，非 Windows 上 import 本模块不炸。"""
    import winreg  # noqa: PLC0415

    return winreg


def _is_windows() -> bool:
    return os.name == "nt"


def entry_script() -> str:
    """入口脚本的绝对路径：优先 argv[0]，``python -m ppin`` 时回落到根目录 main.py。

    argv[0] 是 ``ppin/__main__.py`` 的话不能直接当入口——那样 sys.path[0] 变成包目录，
    ``from ppin.cli import main`` 会 import 失败，必须回到和包同级的 main.py。
    """
    root = Path(__file__).resolve().parent.parent
    argv0 = (sys.argv[0] or "").strip()
    direct = Path(argv0) if argv0.endswith(".py") else None
    if direct is not None and direct.is_file() and direct.name != "__main__.py":
        return str(direct.resolve())
    main = root / ENTRY_NAME
    if main.is_file():
        return str(main)
    if direct is not None and direct.is_file():
        return str(direct.resolve())
    return ""


def launch_command(exe: str | None = None, entry: str | None = None) -> str:
    """开机自启用的完整命令行。默认 ``sys.executable`` + 入口脚本路径。"""
    exe = exe or sys.executable
    if getattr(sys, "frozen", False):  # PyInstaller 之类的单文件发行版
        return f'"{exe}"'
    script = entry if entry is not None else entry_script()
    if not script:
        return f'"{exe}"'
    return f'"{exe}" "{script}"'


def console_free_exe(exe: str | None = None) -> str:
    """同目录有 pythonw.exe 就用它，自启时不留黑框；没有就原样返回。"""
    exe = exe or sys.executable
    p = Path(exe)
    if p.name.lower() == "python.exe":
        w = p.with_name("pythonw.exe")
        if w.is_file():
            return str(w)
    return exe


def _quote(cmd: str) -> str:
    """注册表里的命令行：整串没引号且有空格时包一层。"""
    cmd = cmd.strip()
    if not cmd:
        return ""
    if cmd.startswith('"') or " " not in cmd:
        return cmd
    return f'"{cmd}"'


def set_autostart(enabled: bool, exe: str) -> bool:
    """写/删自启项。成功（含「本来就没有」）返回 True。"""
    if not _is_windows():
        return False
    cmd = _quote(exe)
    if enabled and not cmd:
        return False
    winreg = _winreg()
    try:
        key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
    except OSError:
        return False
    try:
        if enabled:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError:
                pass  # 本来就没开，算成功
            except OSError:
                return False
        return True
    except OSError:
        return False
    finally:
        try:
            winreg.CloseKey(key)
        except OSError:
            pass


def get_autostart_command() -> str | None:
    """当前注册表里的命令行，没有则 None。"""
    if not _is_windows():
        return None
    winreg = _winreg()
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_QUERY_VALUE)
    except OSError:
        return None
    try:
        value, _type = winreg.QueryValueEx(key, VALUE_NAME)
    except OSError:
        return None
    finally:
        try:
            winreg.CloseKey(key)
        except OSError:
            pass
    return str(value) if value else None


def is_autostart() -> bool:
    """自启项是否存在。只读，任何异常都当没开。"""
    if not _is_windows():
        return False
    try:
        return bool(get_autostart_command())
    except OSError:
        return False
