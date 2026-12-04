"""مسارات ملفات التطبيق (تشتغل من الكود ومن النسخة المجمّعة)."""
import sys
from pathlib import Path


def base_dir() -> Path:
    # PyInstaller يحط الملفات في _MEIPASS
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def font_path(name: str) -> Path:
    for p in (base_dir() / "gui" / "fonts" / name,
              base_dir() / "fonts" / name,
              base_dir().parent / "app" / "src" / "main" / "res" / "font" / name):
        if p.exists():
            return p
    return base_dir() / "fonts" / name


def gui_dir() -> Path:
    return base_dir() / "gui"


def bin_dir() -> Path:
    return base_dir() / "bin"
