# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all
datas, binaries, hiddenimports = [], [], []
for package in ("customtkinter", "sounddevice", "_sounddevice_data"):
    d,b,h=collect_all(package)
    datas+=d; binaries+=b; hiddenimports+=h
a=Analysis(["main.py"],pathex=[],binaries=binaries,datas=datas,hiddenimports=hiddenimports,
           hookspath=[],runtime_hooks=[],excludes=[],noarchive=False)
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,a.binaries,a.datas,[],name="Messager_LAN",debug=False,
        strip=False,upx=False,console=False,disable_windowed_traceback=False)
