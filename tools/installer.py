"""Build a per-user x64 MSI from a clean ZIP on Windows with Python 3.12."""
import argparse
import ctypes
import hashlib
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from zipfile import ZipFile

import msilib as msi
from msilib import add_data, schema, sequence

ROOT = Path(__file__).resolve().parents[1]
UPGRADE = uuid.UUID("42ada3e1-41e5-45da-8a11-988a2d301438")
CAB = "payload.cab"


def guid(name):
    value = uuid.uuid5(UPGRADE, name) if name else UPGRADE
    return "{" + str(value).upper() + "}"


def initialize(path, version):
    db = msi.init_database(str(path), schema, "PoE2Track", guid("v" + version), version, "PoE2Track")
    db.Close()
    # Neutral string pool must be changed before adding Russian strings.
    page = path.with_name("page.idt")
    page.write_bytes(b"\r\n\r\n1251\t_ForceCodepage\r\n")
    api = ctypes.windll.msi
    handle = ctypes.c_uint32()

    def check(code):
        if code:
            raise ctypes.WinError(code)

    check(api.MsiOpenDatabaseW(str(path), ctypes.c_void_p(1), ctypes.byref(handle)))
    try:
        check(api.MsiDatabaseImportW(handle, str(path.parent), page.name))
        check(api.MsiDatabaseCommit(handle))
    finally:
        api.MsiCloseHandle(handle)
    db = msi.OpenDatabase(str(path), msi.MSIDBOPEN_TRANSACT)
    view = db.OpenView("UPDATE `Property` SET `Value`='1049' WHERE `Property`='ProductLanguage'")
    view.Execute(None)
    view.Close()
    info = db.GetSummaryInformation(10)
    info.SetProperty(msi.PID_TEMPLATE, "x64;1049")
    info.SetProperty(msi.PID_WORDCOUNT, 10)  # compressed, long names, no elevation needed
    info.SetProperty(msi.PID_PAGECOUNT, 500)
    info.Persist()
    add_data(db, "Property", [
        ("UpgradeCode", guid(None)), ("ARPNOMODIFY", "1"), ("ARPPRODUCTICON", "PoE2Track.ico"),
        ("SecureCustomProperties", "OLDVERSIONS;NEWVERSIONS;INSTALLDIR;MENULINK;DESKLINK"), ("DefaultUIFont", "Normal"),
    ])
    add_data(db, "Upgrade", [
        (guid(None), None, version, None, 1, None, "OLDVERSIONS"),
        (guid(None), version, None, None, 2, None, "NEWVERSIONS"),
    ])
    add_data(db, "LaunchCondition", [
        ("Installed OR NOT NEWVERSIONS", "Уже установлена более новая версия PoE2Track."),
        ("Installed OR NOT ALLUSERS", "Установка доступна только для текущего пользователя."),
    ])
    return db


def unpack(archive, work):
    # Staging and cabinet names are short ASCII IDs regardless of original path.
    files = {}
    seen = set()
    with ZipFile(archive) as source:
        for entry in source.infolist():
            if entry.is_dir():
                continue
            root, _, name = entry.filename.partition("/")
            if (root != "PoE2Track" or name.casefold() in seen
                    or not (name in {"PoE2Track.exe", "README.md"} or name.startswith("_internal/"))
                    or any(not part or part[-1] in " ." or re.search(r'[\\:|*?<>"\x00-\x1f]', part)
                           or part.casefold() in {"local.json", "local.tmp", "preview"} for part in name.split("/"))):
                raise ValueError(f"Unexpected archive path: {entry.filename}")
            name.encode("cp1251")
            seen.add(name.casefold())
            staged = work / ("AppExe" if name == "PoE2Track.exe" else f"F{len(files):07X}")
            with source.open(entry) as src, staged.open("wb") as target:
                shutil.copyfileobj(src, target)
            files[name] = staged
    for name in ("PoE2Track.exe", "_internal/data/crest.ico", "_internal/builds/flash.zip",
                 "_internal/builds/bleed.zip", "_internal/demo.xml"):
        if name not in files:
            raise ValueError(f"Missing file: {name}")
    files["installed.flag"] = work / "Marker"
    files["installed.flag"].write_bytes(b"PoE2Track\r\n")
    return files


def filename(name, alias):
    if re.fullmatch(r"[a-zA-Z0-9_]{1,8}(\.[a-zA-Z0-9_]{1,3})?", name):
        return name
    return f"{alias}|{name}"


def render_banner(path):
    """Render the vector crest at print resolution instead of enlarging the 16px icon."""
    import math
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QGuiApplication, QPainter, QImage, QPen, QColor, QFont, QLinearGradient
    from PySide6.QtSvg import QSvgRenderer
    app = QGuiApplication.instance() or QGuiApplication([])
    image = QImage(1680, 324, QImage.Format.Format_RGB32)
    p = QPainter(image)
    try:
        p.scale(3, 3)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QLinearGradient(0, 0, 560, 108)
        for t, color in [(0, "#441924"), (.35, "#221416"), (.68, "#120f12"), (1, "#331820")]:
            bg.setColorAt(t, QColor(color))
        p.fillRect(0, 0, 560, 108, bg)
        p.setPen(QPen(QColor("#795036"), .8))
        for y in (5, 102):
            p.drawLine(0, y, 560, y)
        center = QPointF(486, 54)
        for radius in (21, 33, 39, 67, 72, 96):
            p.drawEllipse(center, radius, radius)
        for i in range(12):
            angle = i * math.pi / 6
            delta = QPointF(math.cos(angle), math.sin(angle))
            p.drawLine(center + delta * 21, center + delta * 98)
            for radius in (21, 39, 67):
                p.setBrush(QColor("#bb8350" if radius == 39 else "#531f22"))
                p.drawEllipse(center + delta * radius, 2.8, 2.8)
        svg = QSvgRenderer(str(ROOT / "data/crest.svg"))
        if not svg.isValid():
            raise ValueError("Invalid crest")
        svg.render(p, QRectF(22, 14, 80, 80))
        font = QFont("Georgia")
        font.setBold(True)
        font.setPixelSize(33)
        p.setFont(font)
        p.setPen(QColor("#f9d99d"))
        p.drawText(120, 56, "PoE2Track")
        font = QFont("Segoe UI")
        font.setPixelSize(12)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
        p.setFont(font)
        p.setPen(QColor("#d2b798"))
        p.drawText(122, 78, "PATH OF EXILE 2   /   БИЛДЫ")
    finally:
        p.end()
    if not image.scaled(1120, 216, mode=Qt.TransformationMode.SmoothTransformation).save(str(path), "BMP"):
        raise ValueError("Cannot render installer banner")


def payload(db, files, work):
    directories = {"": "INSTALLDIR"}
    rows = [
        ("TARGETDIR", None, "SourceDir"),
        ("LocalAppDataFolder", "TARGETDIR", "."),
        ("ProgramsDir", "LocalAppDataFolder", "Programs"),
        ("INSTALLDIR", "ProgramsDir", "POE2TR~1|PoE2Track"),
        ("DesktopFolder", "TARGETDIR", "."),
        ("ProgramMenuFolder", "TARGETDIR", "."),
    ]
    table = []
    for i, (name, staged) in enumerate(files.items(), 1):
        *parts, leaf = name.split("/")
        parent = ""
        for part in parts:
            folder = parent + "/" + part
            if folder not in directories:
                key = f"D{len(directories):07X}"
                rows.append((key, directories[parent], filename(part, key)))
                directories[folder] = key
            parent = folder
        table.append((staged.name, "C" + directories[parent], filename(leaf, staged.name),
                      staged.stat().st_size, None, None, 512, i))
    add_data(db, "Directory", rows)
    add_data(db, "Feature", [("Main", None, "PoE2Track", None, 1, 1, "INSTALLDIR", 0)])
    for path, key in directories.items():
        comp, reg = "C" + key, "R" + key
        add_data(db, "Component", [(comp, guid("folder:" + path), key, 260, None, reg)])
        add_data(db, "FeatureComponents", [("Main", comp)])
        add_data(db, "Registry", [(reg, 1, r"Software\PoE2Track\Installer", guid("folder:" + path),
                                    "[ProductVersion]", comp)])
        add_data(db, "RemoveFile", [(key, comp, None, key, 2)])
    add_data(db, "File", table)
    icon = str(files["_internal/data/crest.ico"])
    add_data(db, "Icon", [("PoE2Track.ico", msi.Binary(icon))])
    banner = work / "banner.bmp"
    render_banner(banner)
    add_data(db, "Binary", [("Banner", msi.Binary(str(banner)))])
    registry = r"Software\PoE2Track\Installer"
    add_data(db, "Registry", [("InstallPath", 1, registry, "InstallPath", "[INSTALLDIR]", "CINSTALLDIR")])
    add_data(db, "RegLocator", [("PreviousPath", 1, registry, "InstallPath", 2)])
    add_data(db, "AppSearch", [("SAVEDPATH", "PreviousPath")])
    add_data(db, "CustomAction", [("RestorePath", 51, "INSTALLDIR", "[SAVEDPATH]")])
    for key, folder, level in (("StartMenu", "ProgramMenuFolder", 1), ("Desktop", "DesktopFolder", 2)):
        comp, reg = "C" + key, "R" + key
        add_data(db, "Feature", [(key, None, key, None, 0, level, None, 0)])
        add_data(db, "Component", [(comp, guid("link:" + key), folder, 260, None, reg)])
        add_data(db, "FeatureComponents", [(key, comp)])
        add_data(db, "Registry", [(reg, 1, registry, key, "[ProductVersion]", comp)])
        add_data(db, "Shortcut", [
            (key, folder, "POE2TR~1|PoE2Track", comp, "[#AppExe]", None,
             "PoE2Track", None, "PoE2Track.ico", 0, 1, "INSTALLDIR")
        ])
    cabinet = str(work / CAB)
    msi.FCICreate(cabinet, [(str(path), path.name) for path in files.values()])
    msi.add_stream(db, CAB, cabinet)
    add_data(db, "Media", [(1, len(files), None, "#" + CAB, None, None)])


def wizard(db):
    add_data(db, "TextStyle", [
        ("Normal", "Segoe UI", 9, 0x332D28, 0),
        ("Label", "Segoe UI", 9, 0x2F204B, 1),
        ("Heading", "Segoe UI", 12, 0x2F204B, 1),
    ])

    def dialog(key, heading, body, buttons=()):
        y = 253 if key == "Welcome" else 192
        primary = buttons[0][0] if buttons else None
        add_data(db, "Dialog", [(key, 50, 50, 420, y+43, 7 if buttons else 1,
                                 "PoE2Track  [ProductVersion]", primary or "Title",
                                 primary, buttons[-1][0] if buttons else None)])
        controls = [
            (key, "Logo", "Bitmap", 0, 0, 420, 81, 3, None, "Banner", None, None),
            (key, "Title", "Text", 20, 92, 380, 19, 3, None, r"{\Heading}" + heading, None, None),
            (key, "Body", "Text", 20, 115, 380, 17 if key == "Welcome" else 42, 3, None, body, None, None),
            (key, "Line", "Line", 0, y, 420, 0, 3, None, None, None, None),
        ]
        for n, (button, label, events) in enumerate(buttons):
            controls.append((key, button, "PushButton", 406 - (len(buttons)-n)*103, y+10, 97, 22, 3,
                             None, label, "Path" if key == "Welcome" and button == "Cancel" else buttons[(n+1) % len(buttons)][0], None))
            add_data(db, "ControlEvent", [(key, button, event[0], event[1], event[2] if len(event)>2 else "1", j)
                                          for j, event in enumerate(events, 1)])
        if not buttons:
            controls.append((key, "Bar", "ProgressBar", 20, 155, 380, 12, 3, None, None, None, None))
            add_data(db, "EventMapping", [(key, "Bar", "SetProgress", "Progress")])
        add_data(db, "Control", controls)

    done = ("EndDialog", "Return")
    cancel = ("Cancel", "Отмена", [("EndDialog", "Exit")])
    finish = ("Finish", "Готово", [done])
    target = ("SetTargetPath", "INSTALLDIR")
    add_data(db, "CheckBox", [("MENULINK", "1"), ("DESKLINK", "1")])
    add_data(db, "Property", [("MENULINK", "1"), ("INSTALLLEVEL", "1")])
    dialog("Welcome", "Установка PoE2Track", "Перед установкой закройте запущенную копию программы.",
           [("Install", "Установить", [target, ("AddLocal", "StartMenu", "MENULINK"),
                                        ("Remove", "StartMenu", "NOT MENULINK"),
                                        ("AddLocal", "Desktop", "DESKLINK"),
                                        ("Remove", "Desktop", "NOT DESKLINK"), done]), cancel])
    key = "Welcome"
    add_data(db, "Control", [
        (key, "Folder", "Text", 20, 141, 380, 14, 3, None, r"{\Label}Папка установки", None, None),
        (key, "Path", "PathEdit", 20, 158, 296, 20, 3, "INSTALLDIR", None, "Browse", None),
        (key, "Browse", "PushButton", 322, 157, 78, 21, 3, None, "Обзор…", "Menu", None),
        (key, "Links", "Text", 20, 193, 380, 15, 3, None, r"{\Label}Создать ярлыки", None, None),
        (key, "Menu", "CheckBox", 20, 212, 165, 20, 3, "MENULINK", "В меню «Пуск»", "Desk", None),
        (key, "Desk", "CheckBox", 201, 212, 190, 20, 3, "DESKLINK", "На рабочем столе", "Install", None),
    ])
    add_data(db, "ControlEvent", [
        (key, "Browse", "[BackupPath]", "[INSTALLDIR]", "1", 1),
        (key, "Browse", "SpawnDialog", "ChooseFolder", "1", 2),
    ])
    name = "ChooseFolder"
    add_data(db, "Dialog", [(name, 50, 50, 380, 270, 7, "Выберите папку PoE2Track", "Folders", "OK", "Back")])
    add_data(db, "Control", [
        (name, "Drives", "DirectoryCombo", 14, 14, 199, 100, 3+7*65536, "INSTALLDIR", None, "Up", None),
        (name, "Up", "PushButton", 219, 12, 54, 20, 3, None, "Вверх", "New", None),
        (name, "New", "PushButton", 278, 12, 88, 20, 3, None, "Новая папка", "Folders", None),
        (name, "Folders", "DirectoryList", 14, 39, 352, 146, 3, "INSTALLDIR", None, "Path", None),
        (name, "Path", "PathEdit", 14, 192, 352, 20, 3, "INSTALLDIR", None, "OK", None),
        (name, "OK", "PushButton", 183, 231, 88, 22, 3, None, "Выбрать", "Back", None),
        (name, "Back", "PushButton", 278, 231, 88, 22, 3, None, "Отмена", "Drives", None),
    ])
    add_data(db, "ControlEvent", [
        (name, "Up", "DirectoryListUp", "0", "1", 1),
        (name, "New", "DirectoryListNew", "0", "1", 1),
        (name, "OK", *target, "1", 1), (name, "OK", *done, "1", 2),
        (name, "Back", "[INSTALLDIR]", "[BackupPath]", "1", 1),
        (name, "Back", *done, "1", 2),
    ])
    dialog("Maintenance", "PoE2Track уже установлен", "Закройте программу перед продолжением.\r\n"
           "При удалении личные настройки и сохранённые вещи останутся на компьютере.",
           [("Repair", "Восстановить", [("ReinstallMode", "amus"), ("Reinstall", "ALL"), done]),
            ("Uninstall", "Удалить", [("Remove", "ALL"), done]), cancel])
    dialog("ProgressDlg", "PoE2Track", "Подождите, пока Windows завершит операцию.")
    dialog("ExitDialog", "Готово", "PoE2Track установлен.\r\n[INSTALLDIR]", [finish])
    add_data(db, "Control", [
        ("ExitDialog", "Removed", "Text", 20, 115, 380, 42, 2, None,
         "PoE2Track удалён. Личные настройки и данные персонажа сохранены.", None, None),
    ])
    add_data(db, "ControlCondition", [
        ("ExitDialog", "Body", "Hide", 'REMOVE~="ALL"'),
        ("ExitDialog", "Removed", "Show", 'REMOVE~="ALL"'),
    ])
    dialog("UserExit", "Операция отменена", "Мастер завершил работу.", [finish])
    dialog("FatalError", "Не удалось завершить операцию",
           "Закройте PoE2Track, проверьте свободное место и повторите попытку.", [finish])


def actions(db):
    common = [("FindRelatedProducts", None, 200), ("LaunchConditions", None, 300),
              ("AppSearch", None, 400), ("RestorePath", "SAVEDPATH AND NOT INSTALLDIR", 500),
              ("CostInitialize", None, 800), ("FileCost", None, 900), ("CostFinalize", None, 1000)]
    add_data(db, "InstallUISequence", common + [
        ("Welcome", "NOT Installed AND NOT REMOVE", 1100),
        ("Maintenance", "Installed AND NOT REMOVE AND NOT REINSTALL", 1110),
        ("ProgressDlg", None, 1250), ("ExecuteAction", None, 1300),
        ("ExitDialog", None, -1),
        ("FatalError", None, -3), ("UserExit", None, -2),
    ])
    selected = set("""InstallValidate InstallInitialize ProcessComponents UnpublishFeatures
        RemoveShortcuts RemoveRegistryValues RemoveFiles RemoveFolders CreateFolders InstallFiles
        CreateShortcuts WriteRegistryValues RegisterUser RegisterProduct PublishFeatures
        PublishProduct InstallFinalize""".split())
    add_data(db, "InstallExecuteSequence", common + [
        ("RemoveExistingProducts", "OLDVERSIONS", 1501),
        *(row for row in sequence.InstallExecuteSequence if row[0] in selected),
    ])
    add_data(db, "AdminExecuteSequence", sequence.AdminExecuteSequence)
    add_data(db, "AdminUISequence", sequence.AdminUISequence)


def verify(package, files):
    db = msi.OpenDatabase(str(package), msi.MSIDBOPEN_READONLY)
    try:
        def query(sql):
            view = db.OpenView(sql)
            view.Execute(None)
            out = []
            while row := view.Fetch():
                out.append(tuple(row.GetString(i+1) for i in range(row.GetFieldCount())))
            view.Close()
            return out
        labels = query("SELECT `Text` FROM `Control` WHERE `Control`='Install'")
        if labels != [("Установить",)]:
            raise ValueError(f"Unexpected MSI localization: {labels}")
        if set(query("SELECT `Shortcut`, `Directory_` FROM `Shortcut`")) != {
                ("StartMenu", "ProgramMenuFolder"), ("Desktop", "DesktopFolder")}:
            raise ValueError("Invalid shortcut destinations")
        if set(query("SELECT `Property` FROM `CheckBox`")) != {("MENULINK",), ("DESKLINK",)}:
            raise ValueError("Missing shortcut choice")
        names = query("SELECT `File`, `FileName` FROM `File`")
        if {key: name.split("|")[-1] for key, name in names} != {
                path.name: Path(rel).name for rel, path in files.items()}:
            raise ValueError("Invalid MSI file table")
        if (CAB,) not in query("SELECT `Name` FROM `_Streams`"):
            raise ValueError("Missing embedded cabinet")
    finally:
        db.Close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("--test", action="store_true", help="Write only to build/installer-test")
    args = parser.parse_args()
    version = args.version
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or any(
            int(v) > limit for v, limit in zip(version.split("."), (255, 255, 65535))):
        parser.error("Expected an MSI version major.minor.patch")
    release = ROOT / "dist" / version
    base = ROOT / "build" / ("installer-test" if args.test else "installer")
    base.mkdir(parents=True, exist_ok=True)
    target = (base if args.test else release) / f"PoE2Track-Setup-{version}-x64.msi"
    with tempfile.TemporaryDirectory(dir=base) as temp:
        work = Path(temp)
        files = unpack(release / "PoE2Track-Windows-x64.zip", work)
        package = work / target.name
        db = initialize(package, version)
        try:
            wizard(db)
            actions(db)
            payload(db, files, work)
            db.Commit()
        finally:
            db.Close()
        verify(package, files)
        package.replace(target)
    with target.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    target.with_suffix(".msi.sha256").write_text(f"{digest}  {target.name}\n", encoding="ascii")
    print(f"{target} ({len(files)} files)\nSHA256 {digest}")


if __name__ == "__main__":
    main()
