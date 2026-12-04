"""الواجهة بين صفحة التطبيق (HTML) والكود."""
import base64
import io
import json
import threading
import time
from dataclasses import asdict, fields

from . import downloader, hijri, render, wallpaper, winsys
from .settings import Style, load_state, load_style, photo_file, save_style


def _style_from(d: dict) -> Style:
    names = {f.name: f.type for f in fields(Style)}
    base = asdict(load_style())
    for k, v in (d or {}).items():
        if k in names:
            base[k] = v
    s = Style(**base)
    s.pos_y = float(s.pos_y)
    s.extra_text = str(s.extra_text)[:40]
    return s


class Api:
    def __init__(self):
        self._window = None
        self._dl: downloader.Download | None = None
        self._busy = threading.Lock()

    # ---------- مساعد
    def _js(self, fn: str, payload):
        if self._window:
            try:
                self._window.evaluate_js(f"{fn}({json.dumps(payload, ensure_ascii=False)})")
            except Exception:
                pass

    # ---------- عام
    def init(self):
        s = load_style()
        st = load_state()
        day = hijri.today(s.hijri_adjust)
        d = lambda n: hijri.digits(n, True)  # noqa: E731
        w, h = winsys.screen_size()
        return {
            "style": asdict(s),
            "themes": [{"name": t.name, "top": f"#{t.top:06X}", "mid": f"#{t.mid:06X}", "bottom": f"#{t.bottom:06X}",
                        "accent": f"#{t.accent:06X}", "glass": t.glass} for t in render.THEMES],
            "fonts": [n for n, _ in render.FONTS],
            "today": f"{day.day_name} {d(day.hijri_day)} {day.hijri_month} {d(day.hijri_year)} هـ، الموافق "
                     f"{d(day.greg_day)} {day.greg_month} {d(day.greg_year)} م",
            "has_photo": photo_file().exists(),
            "active": bool(st.last_key),
            "last_at": st.last_at,
            "screen": [w, h],
            "lock_mode": st.lock_mode,
        }

    # ---------- شاشة القفل والخلفية
    def preview(self, style: dict):
        s = _style_from(style)
        sw, sh = winsys.screen_size()
        w = 760
        h = max(1, round(w * sh / sw))
        img = render.render_wallpaper(s, hijri.today(s.hijri_adjust), w, h)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=88)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

    def save_style(self, style: dict):
        save_style(_style_from(style))
        return True

    def pick_photo(self):
        import webview  # noqa: PLC0415
        res = self._window.create_file_dialog(
            webview.OPEN_DIALOG, allow_multiple=False,
            file_types=("Images (*.jpg;*.jpeg;*.png;*.bmp;*.webp)", "All files (*.*)"))
        if not res:
            return False
        return wallpaper.save_photo(res[0])

    def import_current(self):
        return wallpaper.import_current()

    def apply(self, style: dict):
        with self._busy:
            s = _style_from(style)
            save_style(s)
            return wallpaper.apply(s, allow_elevation=True)

    def restore(self):
        with self._busy:
            return wallpaper.restore()

    def open_lock_settings(self):
        winsys.open_path("ms-settings:lockscreen")

    # ---------- التحميل
    def paste(self):
        return winsys.clipboard_text()

    def fetch(self, text: str):
        try:
            return {"ok": True, "info": downloader.fetch(text)}
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": downloader.friendly(str(e))}

    def sizes(self, url: str):
        """أحجام الجودات (يشتغل بالخلفية بعد ما تطلع معلومات الفيديو)"""
        try:
            return {"ok": True, **downloader.sizes(url)}
        except Exception:  # noqa: BLE001
            return {"ok": False}

    def download(self, info: dict, audio: bool, height: int, mp3: bool):
        if self._dl and self._dl.proc and self._dl.proc.poll() is None:
            return False
        last = [0.0]

        def prog(p, eta, speed, note, done_b=0, total_b=0):
            now = time.time()
            if now - last[0] < 0.25 and p < 100:
                return
            last[0] = now
            self._js("onProgress", {"p": p, "eta": eta, "speed": speed, "note": note,
                                    "done": done_b, "total": total_b})

        def done(r):
            self._js("onDone", r)

        self._dl = downloader.Download(info, bool(audio), int(height or 0), bool(mp3), prog, done)
        self._dl.start()
        return True

    def cancel(self):
        if self._dl:
            self._dl.cancel()

    def open_file(self, path: str):
        winsys.open_path(path)

    def show_in_folder(self, path: str):
        winsys.open_path(path, select=True)

    def engine_version(self):
        return downloader.engine_version()

    def update_engine(self):
        return downloader.update_engine()
