"""
كل ما يخص ويندوز: الشاشة، خلفية سطح المكتب، شاشة القفل، المهمة اليومية، المجلدات.
شاشة القفل نجربها أول بطريقة ويندوز العادية (بدون صلاحيات)، ولو رفض ويندوز
نستخدم إعداد PersonalizationCSP اللي يحتاج صلاحية المسؤول مرة وحدة.
"""
import asyncio
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

IS_WIN = sys.platform == "win32"
CREATE_NO_WINDOW = 0x08000000
TASK_NAME = r"Eman\DailyDate"

if IS_WIN:
    import winreg  # noqa: E402

    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32
    kernel32 = ctypes.windll.kernel32


def run_hidden(args, **kw):
    kw.setdefault("capture_output", True)
    if IS_WIN:
        kw.setdefault("creationflags", CREATE_NO_WINDOW)
    return subprocess.run(args, **kw)


# ------------------------------------------------------------------ الشاشة

def dpi_aware():
    if not IS_WIN:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def screen_size() -> tuple[int, int]:
    if not IS_WIN:
        return 1920, 1080
    dpi_aware()
    w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    return (w, h) if w > 0 and h > 0 else (1920, 1080)


# ------------------------------------------------------------------ سطح المكتب

SPI_GETDESKWALLPAPER = 0x0073
SPI_SETDESKWALLPAPER = 0x0014


def get_desktop_wallpaper() -> str:
    if not IS_WIN:
        return ""
    buf = ctypes.create_unicode_buffer(1024)
    user32.SystemParametersInfoW(SPI_GETDESKWALLPAPER, len(buf), buf, 0)
    p = buf.value
    if p and Path(p).exists():
        return p
    t = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Themes" / "TranscodedWallpaper"
    return str(t) if t.exists() else ""


def get_desktop_style() -> str:
    if not IS_WIN:
        return ""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as k:
            return str(winreg.QueryValueEx(k, "WallpaperStyle")[0])
    except Exception:
        return ""


def set_desktop_wallpaper(path: str, style: str = "10") -> bool:
    """style 10 = تعبئة الشاشة"""
    if not IS_WIN:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop", 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "WallpaperStyle", 0, winreg.REG_SZ, style or "10")
            winreg.SetValueEx(k, "TileWallpaper", 0, winreg.REG_SZ, "0")
    except Exception:
        pass
    return bool(user32.SystemParametersInfoW(SPI_SETDESKWALLPAPER, 0, str(path), 0x01 | 0x02))


# ------------------------------------------------------------------ شاشة القفل (بدون صلاحيات)

def _run(coro):
    return asyncio.run(coro)


def set_lock_winrt(path: str) -> bool:
    if not IS_WIN:
        return False
    try:
        from winrt.windows.storage import StorageFile
        from winrt.windows.system.userprofile import LockScreen

        async def go():
            f = await StorageFile.get_file_from_path_async(str(Path(path).resolve()))
            await LockScreen.set_image_file_async(f)

        _run(go())
        return True
    except Exception as e:  # noqa: BLE001
        log(f"lock winrt failed: {e!r}")
        return False


def backup_lock_winrt(dest: Path) -> bool:
    """ينسخ صورة شاشة القفل الحالية قبل ما نغيّرها"""
    if not IS_WIN:
        return False
    try:
        from winrt.windows.storage.streams import DataReader
        from winrt.windows.system.userprofile import LockScreen

        async def go():
            stream = LockScreen.get_image_stream()
            size = int(stream.size)
            reader = DataReader(stream.get_input_stream_at(0))
            await reader.load_async(size)
            buf = reader.read_buffer(size)
            return bytes(memoryview(buf))

        data = _run(go())
        if data:
            dest.write_bytes(data)
            return True
    except Exception as e:  # noqa: BLE001
        log(f"lock backup failed: {e!r}")
    return False


# ------------------------------------------------------------------ شاشة القفل (بصلاحية المسؤول)

CSP_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\PersonalizationCSP"


def is_admin() -> bool:
    if not IS_WIN:
        return False
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False


def csp_set(path: str) -> bool:
    try:
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, CSP_KEY, 0,
                                winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
            winreg.SetValueEx(k, "LockScreenImagePath", 0, winreg.REG_SZ, str(path))
            winreg.SetValueEx(k, "LockScreenImageUrl", 0, winreg.REG_SZ, str(path))
            winreg.SetValueEx(k, "LockScreenImageStatus", 0, winreg.REG_DWORD, 1)
        return True
    except Exception as e:  # noqa: BLE001
        log(f"csp set failed: {e!r}")
        return False


def csp_clear() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CSP_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
            for name in ("LockScreenImagePath", "LockScreenImageUrl", "LockScreenImageStatus"):
                try:
                    winreg.DeleteValue(k, name)
                except FileNotFoundError:
                    pass
        return True
    except FileNotFoundError:
        return True
    except Exception as e:  # noqa: BLE001
        log(f"csp clear failed: {e!r}")
        return False


class SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE),
    ]


def self_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, str(Path(__file__).resolve().parent.parent / "main.py")]


def run_elevated(*args: str, timeout_ms: int = 120000) -> bool:
    """يشغّل التطبيق نفسه بصلاحية المسؤول (يطلع لها طلب موافقة من ويندوز)"""
    if not IS_WIN:
        return False
    cmd = self_command()
    params = subprocess.list2cmdline(cmd[1:] + list(args))
    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = cmd[0]
    info.lpParameters = params
    info.nShow = 0
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        return False  # رفضت الموافقة
    kernel32.WaitForSingleObject(info.hProcess, timeout_ms)
    code = wintypes.DWORD()
    kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    kernel32.CloseHandle(info.hProcess)
    return code.value == 0


# ------------------------------------------------------------------ المهمة اليومية

def _task_xml(highest: bool) -> str:
    user = f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".lstrip("\\")
    cmd = self_command()
    exe = cmd[0]
    args = subprocess.list2cmdline(cmd[1:] + ["--daily"])
    start = datetime.now().strftime("%Y-%m-%dT00:01:00")
    level = "HighestAvailable" if highest else "LeastPrivilege"
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Eman: updates the Hijri date wallpaper every day</Description></RegistrationInfo>
  <Triggers>
    <CalendarTrigger><StartBoundary>{start}</StartBoundary><ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>
    <LogonTrigger><UserId>{user}</UserId></LogonTrigger>
    <SessionStateChangeTrigger><StateChange>SessionUnlock</StateChange><UserId>{user}</UserId></SessionStateChangeTrigger>
  </Triggers>
  <Principals><Principal id="Author"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>{level}</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>true</Hidden>
    <ExecutionTimeLimit>PT10M</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author"><Exec><Command>{exe}</Command><Arguments>{args}</Arguments></Exec></Actions>
</Task>"""


def install_task(highest: bool = False) -> bool:
    if not IS_WIN:
        return False
    fd, tmp = tempfile.mkstemp(suffix=".xml")
    os.close(fd)
    try:
        Path(tmp).write_text(_task_xml(highest), encoding="utf-16")
        r = run_hidden(["schtasks", "/Create", "/TN", TASK_NAME, "/XML", tmp, "/F"])
        if r.returncode != 0:
            log(f"schtasks create failed: {r.stdout!r} {r.stderr!r}")
        return r.returncode == 0
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def remove_task() -> bool:
    if not IS_WIN:
        return False
    r = run_hidden(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"])
    return r.returncode == 0


def task_exists() -> bool:
    if not IS_WIN:
        return False
    return run_hidden(["schtasks", "/Query", "/TN", TASK_NAME]).returncode == 0


# ------------------------------------------------------------------ المجلدات والحافظة

_FOLDERS = {
    "videos": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
    "music": "{4BD8D571-6D19-48D3-BE97-422220080E43}",
}


class GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8)]


def known_folder(kind: str) -> Path:
    fallback = Path.home() / ("Videos" if kind == "videos" else "Music")
    if not IS_WIN:
        return fallback
    try:
        guid = GUID()
        ctypes.windll.ole32.CLSIDFromString(_FOLDERS[kind], ctypes.byref(guid))
        p = ctypes.c_wchar_p()
        if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(p)) == 0:
            out = Path(p.value)
            ctypes.windll.ole32.CoTaskMemFree(p)
            return out
    except Exception:
        pass
    return fallback


def open_path(p: str | Path, select: bool = False):
    if not IS_WIN:
        return
    if select:
        subprocess.Popen(["explorer", "/select,", str(p)])
    else:
        os.startfile(str(p))  # noqa: S606


def clipboard_text() -> str:
    if not IS_WIN:
        return ""
    CF_UNICODETEXT = 13
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    if not user32.OpenClipboard(None):
        return ""
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        ptr = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(ptr) if ptr else ""
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


# ------------------------------------------------------------------ بروكسي النظام

def system_proxy() -> str:
    """
    بروكسي ويندوز (برامج VPN مثل v2rayN و Hiddify تشتغل بهالطريقة).
    المتصفح يستخدمه تلقائياً، بس yt-dlp لازم نعطيه إياه بنفسنا.
    """
    if not IS_WIN:
        return ""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings") as k:
            if not winreg.QueryValueEx(k, "ProxyEnable")[0]:
                return ""
            server = str(winreg.QueryValueEx(k, "ProxyServer")[0]).strip()
    except Exception:
        return ""
    if not server:
        return ""
    if "=" in server:  # مثل http=127.0.0.1:10809;https=...;socks=...
        parts = dict(p.split("=", 1) for p in server.split(";") if "=" in p)
        for key, scheme in (("https", "http"), ("http", "http"), ("socks", "socks5")):
            if parts.get(key):
                v = parts[key]
                return v if "://" in v else f"{scheme}://{v}"
        return ""
    return server if "://" in server else f"http://{server}"


# ------------------------------------------------------------------ سجل للأخطاء

def log(msg: str):
    try:
        from .settings import local_dir
        p = local_dir() / "eman.log"
        if p.exists() and p.stat().st_size > 512 * 1024:
            shutil.move(str(p), str(p.with_suffix(".old.log")))
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except Exception:
        pass
