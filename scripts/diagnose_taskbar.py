"""Read HM Launch icon resources and window handles without changing shell settings."""
from pathlib import Path
from ctypes import wintypes as wt
import ctypes as ct

from windows_icons import api, pointer, resources, user, window_icon
from smoke import main_window
from verify import TARGET


def report(window, ico):
    send = api(user, "SendMessageTimeoutW", pointer, pointer, wt.UINT, wt.WPARAM, wt.LPARAM,
               wt.UINT, wt.UINT, ct.POINTER(pointer))
    for kind, name in enumerate(("ICON_SMALL", "ICON_BIG", "ICON_SMALL2")):
        result = pointer()
        if send(window, 0x7f, kind, 0, 2, 2000, ct.byref(result)):
            print(name, "set" if result.value else "missing")
            if result.value and kind < 2:
                try:
                    window_icon(window, ico, kind)
                except ValueError as error:
                    print(name, error)
        else:
            print(name, "unavailable")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[3]
    exe = Path.home() / "AppData/Local/HM Launch/HM Launch.exe"
    expected = resources(root / TARGET / "HM Launch.exe")
    print("Installed icons match build:", resources(exe) == expected)
    find = api(user, "FindWindowW", pointer, wt.LPCWSTR, wt.LPCWSTR)
    instance = find("eu.hmlabs.hmlaunch-sic", "eu.hmlabs.hmlaunch-siw")
    pid = wt.DWORD()
    if instance:
        user.GetWindowThreadProcessId(pointer(instance), ct.byref(pid))
    window = main_window(pid.value) if pid.value else None
    if window:
        report(window, (root / "apps/app/icons/hm-launch.ico").read_bytes())
    else:
        print("No visible HM Launch window in this session")
