"""تطبيق الخلفية، الرجوع للأصلية، والتحديث اليومي."""
import shutil
import time
from pathlib import Path

from PIL import Image

from . import hijri, render, winsys
from .settings import (Style, State, load_state, load_style, originals_dir, out_dir, photo_file,
                       save_state)

IMPORT_OK, IMPORT_FAILED, IMPORT_OURS = 0, 1, 2


def _is_ours(path: str) -> bool:
    try:
        return bool(path) and Path(path).resolve().is_relative_to(out_dir().resolve())
    except Exception:
        return False


def _backup_originals(st: State) -> None:
    """أول مرة بس: ناخذ نسخة من خلفية سطح المكتب وشاشة القفل عشان نقدر نرجعها"""
    if not st.orig_desktop:
        cur = winsys.get_desktop_wallpaper()
        if cur and not _is_ours(cur):
            dest = originals_dir() / ("desktop" + (Path(cur).suffix or ".jpg"))
            try:
                shutil.copyfile(cur, dest)
                st.orig_desktop = str(dest)
                st.orig_desktop_style = winsys.get_desktop_style()
            except Exception as e:  # noqa: BLE001
                winsys.log(f"desktop backup failed: {e!r}")
    if not st.orig_lock:
        dest = originals_dir() / "lock.jpg"
        if winsys.backup_lock_winrt(dest):
            st.orig_lock = str(dest)


def _new_file(day: hijri.DayInfo) -> Path:
    d = out_dir()
    # اسم جديد كل مرة عشان ويندوز ما يعرض نسخة قديمة محفوظة عنده
    p = d / f"eman-{day.key.split('/')[0]}-{int(time.time())}.png"
    old = sorted(d.glob("eman-*.png"), key=lambda f: f.stat().st_mtime)
    for f in old[:-2]:
        try:
            f.unlink()
        except OSError:
            pass
    return p


def apply(style: Style | None = None, allow_elevation: bool = True) -> dict:
    """يصمم خلفية اليوم ويركّبها. يرجّع نتيجة كل جزء."""
    s = style or load_style()
    st = load_state()
    day = hijri.today(s.hijri_adjust)
    w, h = winsys.screen_size()
    img = render.render_wallpaper(s, day, w, h)
    path = _new_file(day)
    img.save(path, "PNG", optimize=False)

    _backup_originals(st)
    res = {"desktop": None, "lock": None, "need_admin": False}

    if s.target in (0, 2):
        res["desktop"] = winsys.set_desktop_wallpaper(str(path))
    if s.target in (0, 1):
        ok = False
        if st.lock_mode != "csp":
            ok = winsys.set_lock_winrt(str(path))
            if ok:
                st.lock_mode = "winrt"
        if not ok:
            if winsys.is_admin():
                ok = winsys.csp_set(str(path))
                if ok:
                    st.lock_mode = "csp"
            elif allow_elevation:
                # ويندوز رفض: نطلب صلاحية المسؤول مرة وحدة، والمهمة اليومية بعدها تشتغل بنفس الصلاحية
                ok = winsys.run_elevated("--csp-enable", str(path))
                if ok:
                    st.lock_mode = "csp"
                else:
                    res["need_admin"] = True
        res["lock"] = ok

    any_ok = bool(res["desktop"]) or bool(res["lock"])
    if any_ok:
        st.last_key = day.key
        st.last_at = time.time()
        st.last_file = str(path)
    save_state(st)

    if any_ok and s.auto_daily:
        if st.lock_mode != "csp":  # في وضع المسؤول المهمة تنشأ مع الصلاحية
            winsys.install_task(highest=False)
    elif not s.auto_daily:
        winsys.remove_task()
    res["ok"] = any_ok
    return res


def ensure_today() -> bool:
    """يتأكد إن خلفية اليوم مركّبة (من المهمة اليومية أو عند فتح التطبيق)"""
    s = load_style()
    st = load_state()
    if not s.auto_daily or not st.last_key:
        return False
    if st.last_key == hijri.today(s.hijri_adjust).key:
        return False
    apply(s, allow_elevation=False)
    return True


def restore() -> dict:
    """يشيل البطاقة ويرجّع الخلفيات الأصلية، ويوقف التحديث اليومي"""
    st = load_state()
    s = load_style()
    out = {"desktop": None, "lock": None}
    if s.target in (0, 2) or st.orig_desktop:
        src = st.orig_desktop if st.orig_desktop and Path(st.orig_desktop).exists() else ""
        if not src and photo_file().exists():
            src = str(photo_file())
        out["desktop"] = winsys.set_desktop_wallpaper(src, st.orig_desktop_style or "10") if src else False
    if st.lock_mode == "csp":
        out["lock"] = winsys.csp_clear() if winsys.is_admin() else winsys.run_elevated("--csp-clear")
    elif st.lock_mode == "winrt":
        src = st.orig_lock if st.orig_lock and Path(st.orig_lock).exists() else ""
        if not src and photo_file().exists():
            src = str(photo_file())
        out["lock"] = winsys.set_lock_winrt(src) if src else False
    winsys.remove_task()
    st.last_key = ""
    st.last_at = 0
    if out["lock"]:
        st.lock_mode = ""
    save_state(st)
    out["ok"] = bool(out["desktop"]) or bool(out["lock"]) or (out["desktop"] is None and out["lock"] is None)
    return out


def import_current() -> int:
    """ياخذ خلفية سطح المكتب الحالية كصورة للبطاقة"""
    cur = winsys.get_desktop_wallpaper()
    st = load_state()
    if cur and _is_ours(cur):
        # الخلفية الحالية من التطبيق: نرجع للنسخة الأصلية اللي حفظناها
        if st.orig_desktop and Path(st.orig_desktop).exists():
            cur = st.orig_desktop
        else:
            return IMPORT_OURS
    if not cur:
        return IMPORT_FAILED
    return IMPORT_OK if save_photo(cur) else IMPORT_FAILED


def save_photo(src: str) -> bool:
    try:
        im = Image.open(src)
        im.load()
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        im.save(photo_file(), "JPEG", quality=95)
        return True
    except Exception as e:  # noqa: BLE001
        winsys.log(f"save photo failed: {e!r}")
        return False
