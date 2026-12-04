"""
تحميل يوتيوب وتيك توك عن طريق yt-dlp.exe الرسمي (عشان يقدر يحدّث نفسه).
نستخدم deno لفك حماية يوتيوب و ffmpeg لدمج الصوت والصورة.
"""
import json
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import winsys
from .resources import bin_dir
from .settings import local_dir

YT_ID = re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def _exe(name: str) -> str:
    return name + ".exe" if winsys.IS_WIN else name


def ytdlp_path() -> Path:
    """نسخة قابلة للتحديث في ‎%LOCALAPPDATA%\\Eman\\bin"""
    d = local_dir() / "bin"
    d.mkdir(exist_ok=True)
    mine = d / _exe("yt-dlp")
    bundled = bin_dir() / _exe("yt-dlp")
    if not mine.exists() and bundled.exists():
        shutil.copyfile(bundled, mine)
    return mine if mine.exists() else bundled


def deno_path() -> Path:
    return bin_dir() / _exe("deno")


def extract_url(text: str) -> str | None:
    m = re.search(r"https?://\S+", text or "")
    return m.group(0).rstrip(".,)\"'") if m else None


def _common() -> list[str]:
    args = [str(ytdlp_path()), "--no-playlist", "--encoding", "utf-8", "--color", "no_color"]
    if bin_dir().joinpath(_exe("ffmpeg")).exists():
        args += ["--ffmpeg-location", str(bin_dir())]
    if deno_path().exists():
        args += ["--js-runtimes", f"deno:{deno_path()}"]
    proxy = winsys.system_proxy()
    if proxy:
        args += ["--proxy", proxy]
    return args


# ------------------------------------------------------------------ المعلومات

def quick_info(url: str) -> dict | None:
    """العنوان والصورة بسرعة من oEmbed بدون تشغيل yt-dlp"""
    yt = YT_ID.search(url)
    if yt:
        vid = yt.group(1)
        endpoint = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(
            f"https://www.youtube.com/watch?v={vid}", safe="")
    elif "tiktok.com" in url.lower():
        endpoint = "https://www.tiktok.com/oembed?url=" + urllib.parse.quote(url, safe="")
        vid = None
    else:
        return None
    try:
        req = urllib.request.Request(endpoint, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=8) as r:
            j = json.loads(r.read().decode("utf-8"))
    except Exception:
        return None
    return {
        "url": f"https://www.youtube.com/watch?v={vid}" if vid else url,
        "title": j.get("title") or "بدون عنوان",
        "thumb": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else j.get("thumbnail_url"),
        "uploader": j.get("author_name"),
        "duration": 0,
        "heights": [2160, 1440, 1080, 720, 480, 360] if vid else [],
    }


def _norm_h(h: int) -> int:
    for lim, val in ((2000, 2160), (1400, 1440), (1000, 1080), (700, 720), (470, 480), (350, 360), (230, 240)):
        if h >= lim:
            return val
    return 144


def _json_info(url: str) -> dict:
    r = winsys.run_hidden(_common() + ["-J", url], timeout=180)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace"))
    return json.loads(r.stdout.decode("utf-8", "replace"))


def _heights(j: dict) -> list[int]:
    return sorted({_norm_h(f.get("height") or 0) for f in j.get("formats", [])
                   if (f.get("vcodec") or "none") != "none" and (f.get("height") or 0) > 0}, reverse=True)


def full_info(url: str) -> dict:
    j = _json_info(url)
    return {
        "url": url, "title": j.get("title") or "بدون عنوان", "thumb": j.get("thumbnail"),
        "uploader": j.get("uploader"), "duration": int(j.get("duration") or 0), "heights": _heights(j),
    }


def _fsize(f: dict, duration: float) -> int:
    n = f.get("filesize") or f.get("filesize_approx")
    if n:
        return int(n)
    tbr = f.get("tbr") or 0
    return int(tbr * 125 * duration) if tbr and duration else 0


def sizes(url: str) -> dict:
    """
    الحجم التقريبي لكل جودة قبل التحميل (بالبايت)، بنفس طريقة اختيار الصيغة وقت التحميل.
    يرجّع كمان الجودات المتوفرة فعلاً للفيديو.
    """
    j = _json_info(url)
    dur = float(j.get("duration") or 0)
    fmts = j.get("formats") or []
    vids = [f for f in fmts if (f.get("vcodec") or "none") != "none" and (f.get("acodec") or "none") == "none"
            and (f.get("height") or 0) > 0]
    muxed = [f for f in fmts if (f.get("vcodec") or "none") != "none" and (f.get("acodec") or "none") != "none"]
    auds = [f for f in fmts if (f.get("vcodec") or "none") == "none" and (f.get("acodec") or "none") != "none"]
    m4a = [f for f in auds if f.get("ext") == "m4a"] or auds
    best_a = max(m4a, key=lambda f: (f.get("abr") or 0, _fsize(f, dur)), default=None)
    a_size = _fsize(best_a, dur) if best_a else 0

    def pick(cands):
        return max(cands, key=lambda f: (f.get("height") or 0, f.get("tbr") or 0), default=None)

    out = {}
    for h in _heights(j):
        if h > 1080:
            c = (pick([f for f in vids if 1080 < f["height"] <= h and str(f.get("vcodec", "")).startswith("vp09")])
                 or pick([f for f in vids if 1080 < f["height"] <= h])
                 or pick([f for f in vids if f["height"] <= h and str(f.get("vcodec", "")).startswith("avc")])
                 or pick([f for f in vids if f["height"] <= h]))
        else:
            c = (pick([f for f in vids if f["height"] <= h and str(f.get("vcodec", "")).startswith("avc")])
                 or pick([f for f in vids if f["height"] <= h]))
        if c is not None:
            v = _fsize(c, dur)
            out[str(h)] = v + a_size if v else 0
        else:
            m = pick([f for f in muxed if (f.get("height") or 0) <= h])
            out[str(h)] = _fsize(m, dur) if m else 0
    best = pick(muxed) if not vids else pick(vids)
    best_size = (_fsize(best, dur) + (a_size if vids else 0)) if best else 0
    return {
        "heights": _heights(j),
        "video": out,
        "best": best_size,
        "m4a": a_size,
        "mp3": int(dur * 245 * 125) if dur else 0,  # MP3 بأعلى جودة تقريباً 245 كيلوبت/ث
        "duration": int(dur),
    }


def friendly(msg: str) -> str:
    m = msg or ""
    if any(k in m for k in ("Connection reset", "10054", "10060", "timed out", "SSL", "handshake")):
        return "الاتصال بيوتيوب انقطع. لو كنت في بلد يحجب يوتيوب شغّل VPN وجرب مرة ثانية."
    if "Sign in to confirm" in m or "bot" in m.lower():
        return "يوتيوب طلب تأكيد. اضغطي «تحديث محرك التحميل» تحت وجربي مرة ثانية."
    if any(k in m for k in ("getaddrinfo", "Unable to resolve", "timed out", "Connection")):
        return "تأكدي من اتصال الإنترنت وجربي مرة ثانية."
    if "Private video" in m:
        return "هذا الفيديو خاص وما ينفع يتحمّل."
    if "Unsupported URL" in m:
        return "هذا الرابط غير مدعوم."
    if "unavailable" in m.lower() or "not available" in m:
        return "الفيديو غير متوفر."
    lines = [ln for ln in m.splitlines() if "ERROR" in ln] or m.splitlines() or [m]
    return "صار خطأ: " + lines[0][:180]


def fetch(text: str) -> dict:
    url = extract_url(text)
    if not url:
        raise ValueError("ما لقيت رابط صحيح. انسخي رابط الفيديو من يوتيوب أو تيك توك.")
    return quick_info(url) or full_info(url)


# ------------------------------------------------------------------ التحميل

def format_for(height: int) -> str:
    h = height
    if h > 1080:
        # 2K و 4K يوتيوب يوفّرها بصيغة VP9/AV1 بس، نفضّل VP9 لأنه أوسع توافق
        return (f"bv*[height<={h}][height>1080][vcodec^=vp09]+ba[ext=m4a]/"
                f"bv*[height<={h}][height>1080][vcodec^=vp09]+ba/"
                f"bv*[height<={h}][height>1080]+ba[ext=m4a]/bv*[height<={h}][height>1080]+ba/"
                f"bv*[height<={h}][vcodec^=avc]+ba[ext=m4a]/bv*[height<={h}]+ba/b[height<={h}]/bv*+ba/b")
    if h > 0:
        return f"bv*[height<={h}][vcodec^=avc]+ba[ext=m4a]/bv*[height<={h}]+ba/b[height<={h}]/bv*+ba/b"
    return "bv*+ba[ext=m4a]/bv*+ba/b"


def _num(v: str) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


class Download:
    def __init__(self, info: dict, audio: bool, height: int, mp3: bool, on_progress, on_done):
        self.info, self.audio, self.height, self.mp3 = info, audio, height, mp3
        self.on_progress, self.on_done = on_progress, on_done
        self.proc: subprocess.Popen | None = None
        self.cancelled = False

    def out_dir(self) -> Path:
        d = winsys.known_folder("music" if self.audio else "videos") / "Eman"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def command(self) -> list[str]:
        args = _common() + [
            "--newline", "--progress", "--no-mtime", "-N", "4", "--windows-filenames",
            "--progress-template",
            "download:EMAN %(progress._percent_str)s|%(progress._eta_str)s|%(progress._speed_str)s|"
            "%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s",
            "--print", "after_move:EMANFILE %(filepath)s",
            "-o", str(self.out_dir() / "%(title).80B.%(ext)s"),
        ]
        if self.audio:
            args += ["-f", "ba/b" if self.mp3 else "ba[ext=m4a]/ba/b", "-x",
                     "--audio-format", "mp3" if self.mp3 else "m4a", "--audio-quality", "0"]
        else:
            args += ["-f", format_for(self.height), "--merge-output-format", "mp4"]
        return args + [self.info["url"]]

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        out_file, err_lines = None, []
        try:
            self.proc = subprocess.Popen(
                self.command(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                creationflags=winsys.CREATE_NO_WINDOW if winsys.IS_WIN else 0)
            for raw in self.proc.stdout:  # type: ignore[union-attr]
                line = raw.decode("utf-8", "replace").strip()
                if line.startswith("EMAN "):
                    pct, eta, speed, done_b, tot, est = (line[5:].split("|") + [""] * 6)[:6]
                    try:
                        p = float(pct.strip().rstrip("%"))
                    except ValueError:
                        p = 0.0
                    self.on_progress(p, eta.strip(), speed.strip(), "", _num(done_b), _num(tot) or _num(est))
                elif line.startswith("EMANFILE "):
                    out_file = line[9:].strip()
                else:
                    if "ERROR" in line:
                        err_lines.append(line)
                    if "[Merger]" in line or "[ExtractAudio]" in line:
                        self.on_progress(100.0, "", "", "يجهّز الملف…", 0, 0)
            code = self.proc.wait()
            if self.cancelled:
                self.on_done({"cancelled": True})
            elif code == 0 and out_file:
                try:
                    size = Path(out_file).stat().st_size
                except OSError:
                    size = 0
                self.on_done({"ok": True, "file": out_file, "audio": self.audio, "size": size})
            else:
                self.on_done({"ok": False, "error": friendly("\n".join(err_lines) or f"exit {code}")})
        except Exception as e:  # noqa: BLE001
            self.on_done({"ok": False, "error": friendly(str(e))})

    def cancel(self):
        self.cancelled = True
        if self.proc and self.proc.poll() is None:
            if winsys.IS_WIN:
                winsys.run_hidden(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"])
            else:
                self.proc.kill()


# ------------------------------------------------------------------ المحرك

def engine_version() -> str:
    try:
        r = winsys.run_hidden([str(ytdlp_path()), "--version"], timeout=60)
        return r.stdout.decode().strip() or "؟"
    except Exception:
        return "؟"


def update_engine() -> str:
    try:
        before = engine_version()
        r = winsys.run_hidden([str(ytdlp_path()), "-U"], timeout=300)
        after = engine_version()
        if r.returncode != 0 and before == after:
            return "فشل التحديث، تأكدي من الإنترنت"
        _mark_updated()
        return f"محدّث (الإصدار {after})" if before == after else f"تم التحديث (الإصدار {after})"
    except Exception:
        return "فشل التحديث، تأكدي من الإنترنت"


def _stamp() -> Path:
    return local_dir() / "engine_updated"


def _mark_updated():
    _stamp().write_text(str(time.time()))


def auto_update_if_old(days: int = 3):
    try:
        last = float(_stamp().read_text()) if _stamp().exists() else 0.0
    except ValueError:
        last = 0.0
    if time.time() - last > days * 86400:
        update_engine()
