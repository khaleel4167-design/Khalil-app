"""
إيمان للويندوز.
  Eman.exe                 الواجهة
  Eman.exe --daily         تحديث تاريخ اليوم (من المهمة المجدولة)
  Eman.exe --selftest F    فحص سريع يكتب النتيجة في ملف (للبناء على GitHub)
  Eman.exe --csp-enable P  (بصلاحية المسؤول) شاشة القفل عن طريق إعداد ويندوز
  Eman.exe --csp-clear     (بصلاحية المسؤول) إلغاء الإعداد السابق
"""
import sys
import threading
import traceback
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))

from eman import winsys  # noqa: E402


def selftest(out: str) -> int:
    lines, ok = [], True

    def check(name, fn):
        nonlocal ok
        try:
            lines.append(f"[ok] {name}: {fn()}")
        except Exception as e:  # noqa: BLE001
            ok = False
            lines.append(f"[FAIL] {name}: {e!r}\n{traceback.format_exc()}")

    from eman import downloader, hijri, render
    from eman.resources import bin_dir
    from eman.settings import Style

    check("hijri", lambda: hijri.today(0))
    check("raqm (Arabic shaping)", lambda: render.RAQM or (_ for _ in ()).throw(RuntimeError("no raqm")))
    check("render", lambda: render.render_wallpaper(Style(use_photo=False), hijri.today(0), 1920, 1080).size)
    check("screen", winsys.screen_size)
    check("yt-dlp", downloader.engine_version)
    check("deno", lambda: winsys.run_hidden([str(bin_dir() / "deno.exe"), "--version"]).stdout.decode()[:40])
    check("ffmpeg", lambda: winsys.run_hidden([str(bin_dir() / "ffmpeg.exe"), "-version"]).stdout.decode()[:40])
    check("winrt", lambda: __import__("winrt.windows.system.userprofile", fromlist=["LockScreen"]).LockScreen)
    check("webview", lambda: __import__("webview").__version__ if hasattr(__import__("webview"), "__version__") else "ok")
    lines.append("SELFTEST " + ("OK" if ok else "FAILED"))
    Path(out).write_text("\n".join(lines), encoding="utf-8")
    return 0 if ok else 1


def dltest(url: str, out: str) -> int:
    """يجرّب التحميل بنفس كود التطبيق، ويتأكد إن اختيار 4K يجيب 2160"""
    import json
    from eman import downloader

    lines = []
    r = winsys.run_hidden(downloader._common() + ["--simulate", "-f", downloader.format_for(2160),
                                                  "--print", "%(height)s %(vcodec)s %(format_id)s", url], timeout=300)
    lines.append("4K choice: " + (r.stdout.decode("utf-8", "replace").strip() or r.stderr.decode("utf-8", "replace")[-400:]))
    ev, res = threading.Event(), {}
    d = downloader.Download({"url": url, "title": "test"}, False, 360, True,
                            lambda p, *_: lines.append(f"progress {p:.0f}") if p in (0, 100) else None,
                            lambda r2: (res.update(r2), ev.set()))
    d.start()
    ev.wait(900)
    lines.append("download: " + json.dumps(res, ensure_ascii=False))
    Path(out).write_text("\n".join(lines), encoding="utf-8")
    return 0 if res.get("ok") else 1


def gui(smoke: str | None = None) -> int:
    import webview

    from eman import downloader, wallpaper
    from eman.api import Api
    from eman.resources import gui_dir

    # نسخة وحدة بس من التطبيق
    if winsys.IS_WIN:
        import ctypes
        ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\EmanAppSingleInstance")
        if ctypes.windll.kernel32.GetLastError() == 183 and not smoke:
            return 0

    # بالخلفية: خلفية اليوم + تحديث محرك التحميل كل 3 أيام
    threading.Thread(target=lambda: _safe(wallpaper.ensure_today), daemon=True).start()
    threading.Thread(target=lambda: _safe(downloader.auto_update_if_old), daemon=True).start()

    api = Api()
    win = webview.create_window(
        "إيمان", url=str(gui_dir() / "index.html"), js_api=api,
        width=1180, height=820, min_size=(920, 660), background_color="#FBF7F0", text_select=True)
    api._window = win

    def on_start():
        if smoke:
            import time
            booted, today = False, ""
            for _ in range(60):
                time.sleep(1)
                try:
                    booted = bool(win.evaluate_js("window.__booted === true"))
                    today = win.evaluate_js("document.querySelector('#today').textContent") or ""
                except Exception:  # noqa: BLE001
                    pass
                if booted:
                    break
            preview = ""
            try:
                win.evaluate_js("document.querySelector('[data-tab=lock]').click()")
                for _ in range(30):
                    time.sleep(1)
                    preview = win.evaluate_js("(document.querySelector('#preview').src || '').slice(0, 30)") or ""
                    if preview.startswith("data:image"):
                        break
            except Exception:  # noqa: BLE001
                pass
            ok = booted and preview.startswith("data:image")
            Path(smoke).write_text(f"booted={booted}\ntoday={today}\npreview={preview}\n" +
                                   ("GUI OK" if ok else "GUI FAILED"), encoding="utf-8")
            win.destroy()

    webview.start(on_start, gui="edgechromium", http_server=True, private_mode=False,
                  storage_path=str(Path(__import__("eman.settings", fromlist=["local_dir"]).local_dir()) / "webview"))
    return 0


def _safe(fn):
    try:
        fn()
    except Exception:  # noqa: BLE001
        winsys.log(traceback.format_exc())


def main() -> int:
    a = sys.argv[1:]
    try:
        if a[:1] == ["--daily"]:
            from eman import wallpaper
            winsys.dpi_aware()
            wallpaper.ensure_today()
            return 0
        if a[:1] == ["--selftest"]:
            return selftest(a[1] if len(a) > 1 else "selftest.txt")
        if a[:1] == ["--csp-enable"] and len(a) > 1:
            from eman.settings import load_style
            ok = winsys.csp_set(a[1])
            if ok and load_style().auto_daily:
                winsys.install_task(highest=True)
            return 0 if ok else 1
        if a[:1] == ["--csp-clear"]:
            ok = winsys.csp_clear()
            winsys.remove_task()
            return 0 if ok else 1
        if a[:1] == ["--dltest"] and len(a) > 2:
            return dltest(a[1], a[2])
        if a[:1] == ["--smoke"]:
            return gui(smoke=a[1] if len(a) > 1 else "smoke.txt")
        return gui()
    except Exception:  # noqa: BLE001
        winsys.log(traceback.format_exc())
        return 1


if __name__ == "__main__":
    sys.exit(main())
