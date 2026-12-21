"""Stage reproducible Windows metadata and dependency notices before freezing."""
from importlib.metadata import distribution
from pathlib import Path
import re
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1]


def prepare(version):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",version):
        raise ValueError("Expected major.minor.patch")
    work=ROOT/"build"/version
    target=work/"licenses"
    target.mkdir(parents=True,exist_ok=True)
    number=tuple(map(int,version.split(".")))+(0,)
    resource=f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={number}, prodvers={number}, mask=63, flags=0,
                    OS=0x40004, fileType=1, subtype=0, date=(0,0)),
  kids=[StringFileInfo([StringTable('041904B0', [
    StringStruct('FileDescription', 'PoE2Track'),
    StringStruct('FileVersion', '{version}.0'),
    StringStruct('InternalName', 'PoE2Track'),
    StringStruct('OriginalFilename', 'PoE2Track.exe'),
    StringStruct('ProductName', 'PoE2Track'),
    StringStruct('ProductVersion', '{version}')])]),
    VarFileInfo([VarStruct('Translation', [1049,1200])])])"""
    (work/"version.txt").write_text(resource,"utf8")
    for path in (ROOT/"tools/licenses").glob("*.txt"):
        shutil.copyfile(path,target/path.name)
    shutil.copyfile(Path(sys.base_prefix)/"LICENSE.txt",target/"Python.txt")
    for package in ("cryptography","cffi","pycparser"):
        dep=distribution(package)
        for notice in dep.files:
            if ".dist-info/licenses/LICENSE" in str(notice):
                shutil.copyfile(dep.locate_file(notice),target/(package+"-"+notice.name+".txt"))
    d=distribution("pyinstaller")
    name=next(f for f in d.files if str(f).endswith(".dist-info/licenses/COPYING.txt"))
    shutil.copyfile(d.locate_file(name),target/"pyinstaller.txt")
    qt=distribution("PySide6-Essentials").version
    (target/"Components.txt").write_text(f"""PoE2Track {version} · Windows x64
Qt, Qt for Python (PySide6 Essentials, Shiboken6) {qt}
Copyright The Qt Company Ltd. and contributors. LGPL v3.
Shared libraries are in _internal/PySide6 and _internal/shiboken6.
They can be replaced with compatible builds. The license texts are included here.
Source code for Qt and Qt for Python
https://download.qt.io/archive/qt/{qt.rsplit('.',1)[0]}/{qt}/
https://code.qt.io/cgit/pyside/pyside-setup.git/?h=v{qt}
Path of Building Community data license in _internal/data/PoB-LICENSE.md
Path of Exile game content © Grinding Gear Games.
This product isn't affiliated with or endorsed by Grinding Gear Games in any way.
""","utf8")


if __name__=="__main__":
    prepare(sys.argv[1])
