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
        ("SecureCustomProperties", "OLDVERSIONS;NEWVERSIONS"), ("DefaultUIFont", "Normal"),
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


def payload(db, files, work):
    directories = {"": "INSTALLDIR"}
    rows = [
        ("TARGETDIR", None, "SourceDir"),
        ("LocalAppDataFolder", "TARGETDIR", "."),
        ("ProgramsDir", "LocalAppDataFolder", "Programs"),
        ("INSTALLDIR", "ProgramsDir", "POE2TR~1|PoE2Track"),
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
    add_data(db, "Binary", [("Crest", msi.Binary(icon))])
    add_data(db, "Shortcut", [
        ("StartMenu", "ProgramMenuFolder", "POE2TR~1|PoE2Track", "CINSTALLDIR",
         "[#AppExe]", None, "PoE2Track", None, "PoE2Track.ico", 0, 1, "INSTALLDIR")
    ])
    cabinet = str(work / CAB)
    msi.FCICreate(cabinet, [(str(path), path.name) for path in files.values()])
    msi.add_stream(db, CAB, cabinet)
    add_data(db, "Media", [(1, len(files), None, "#" + CAB, None, None)])


def wizard(db):
    add_data(db, "TextStyle", [
        ("Normal", "Segoe UI", 9, 0x332D28, 0),
        ("Heading", "Segoe UI", 14, 0x2F204B, 1),
    ])

    def dialog(key, heading, body, buttons=()):
        primary = buttons[0][0] if buttons else None
        add_data(db, "Dialog", [(key, 50, 50, 360, 178, 7 if buttons else 1,
                                 "PoE2Track  [ProductVersion]", primary or "Title",
                                 primary, buttons[-1][0] if buttons else None)])
        controls = [
            (key, "Logo", "Icon", 14, 13, 34, 34, 3, None, "Crest", None, None),
            (key, "Title", "Text", 56, 20, 294, 25, 3, None, r"{\Heading}" + heading, None, None),
            (key, "Body", "Text", 20, 58, 323, 73, 3, None, body, None, None),
            (key, "Line", "Line", 0, 137, 360, 0, 3, None, None, None, None),
        ]
        for n, (button, label, events) in enumerate(buttons):
            controls.append((key, button, "PushButton", 348 - (len(buttons)-n)*98, 147, 92, 21, 3,
                             None, label, buttons[(n+1) % len(buttons)][0], None))
            add_data(db, "ControlEvent", [(key, button, action, arg, "1", j)
                                          for j, (action, arg) in enumerate(events, 1)])
        if not buttons:
            controls.append((key, "Bar", "ProgressBar", 20, 102, 320, 12, 3, None, None, None, None))
            add_data(db, "EventMapping", [(key, "Bar", "SetProgress", "Progress")])
        add_data(db, "Control", controls)

    done = ("EndDialog", "Return")
    cancel = ("Cancel", "Отмена", [("EndDialog", "Exit")])
    finish = ("Finish", "Готово", [done])
    dialog("Welcome", "Установка PoE2Track", "Закройте запущенную программу перед установкой.\r\n"
           "Ярлык появится в меню «Пуск» текущего пользователя.\r\n\r\nПапка установки\r\n[INSTALLDIR]",
           [("Install", "Установить", [done]), cancel])
    dialog("Maintenance", "PoE2Track уже установлен", "Закройте программу перед продолжением.\r\n"
           "При удалении личные настройки и сохранённые вещи останутся на компьютере.",
           [("Repair", "Восстановить", [("ReinstallMode", "amus"), ("Reinstall", "ALL"), done]),
            ("Uninstall", "Удалить", [("Remove", "ALL"), done]), cancel])
    dialog("ProgressDlg", "PoE2Track", "Подождите, пока Windows завершит операцию.")
    dialog("ExitDialog", "Готово", "PoE2Track установлен. Для запуска откройте меню «Пуск».", [finish])
    add_data(db, "Control", [
        ("ExitDialog", "Removed", "Text", 20, 58, 323, 73, 2, None,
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
