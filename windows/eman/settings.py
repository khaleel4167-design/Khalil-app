"""إعدادات التطبيق ومجلداته في ‎%APPDATA%\\Eman."""
import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    d = Path(base) / "Eman"
    d.mkdir(parents=True, exist_ok=True)
    return d


def local_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    d = Path(base) / "Eman"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class Style:
    theme: int = 4            # لون البطاقة (آخر واحد = زجاجي)
    use_photo: bool = True    # صورتها خلفية أو لون
    card_size: int = 1        # 0 صغيرة، 1 كبيرة
    dates: int = 0            # 0 هجري وميلادي، 1 هجري، 2 ميلادي
    font: int = 0
    pos_y: float = 0.62
    pos_x: int = 1            # 0 يمين، 1 وسط، 2 يسار
    arabic_digits: bool = True
    extra_text: str = ""
    hijri_adjust: int = 0
    auto_daily: bool = True
    target: int = 0           # 0 القفل وسطح المكتب، 1 القفل، 2 سطح المكتب


@dataclass
class State:
    last_key: str = ""            # آخر يوم تركّبت فيه الخلفية ("" = مو مفعّلة)
    last_at: float = 0.0
    last_file: str = ""           # آخر صورة ركّبناها (عشان نعرف إن الخلفية الحالية حقّتنا)
    lock_mode: str = ""           # "winrt" أو "csp" (بصلاحية المسؤول)
    orig_desktop: str = ""        # نسخة من خلفية سطح المكتب الأصلية
    orig_desktop_style: str = ""
    orig_lock: str = ""           # نسخة من صورة شاشة القفل الأصلية


def _load(path: Path, cls):
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in raw.items() if k in names})
    except Exception:
        return cls()


def _save(path: Path, obj) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(obj), ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def load_style() -> Style:
    return _load(data_dir() / "style.json", Style)


def save_style(s: Style) -> None:
    _save(data_dir() / "style.json", s)


def load_state() -> State:
    return _load(data_dir() / "state.json", State)


def save_state(s: State) -> None:
    _save(data_dir() / "state.json", s)


def photo_file() -> Path:
    return data_dir() / "photo.jpg"


def out_dir() -> Path:
    d = data_dir() / "out"
    d.mkdir(exist_ok=True)
    return d


def originals_dir() -> Path:
    d = data_dir() / "original"
    d.mkdir(exist_ok=True)
    return d
