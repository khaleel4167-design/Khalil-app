# -*- mode: python ; coding: utf-8 -*-
# يبني Eman.exe (مجلد واحد) — يشتغل على GitHub Actions
import glob

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

hidden = collect_submodules("winrt") + collect_submodules("webview") + ["clr"]
datas = [("gui", "gui"), ("bin", "bin")] + collect_data_files("webview")
# FriBiDi: يحتاجه Pillow عشان يشبّك الحروف العربية صح
binaries = [(p, ".") for p in glob.glob("dll/*.dll")]

a = Analysis(
    ["main.py"],
    pathex=["vendor"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Eman",
    icon="eman.ico",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Eman", upx=False)
