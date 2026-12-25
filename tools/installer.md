# Сборка установщика PoE2Track

Подойдёт Windows x64 с Python 3.12. Скрипт использует встроенный модуль
`msilib`, который отсутствует в Python 3.13 и новее. Сетевой доступ не нужен.

Сначала соберите портативный архив штатной командой проекта. Из корня
репозитория упакуйте его в MSI для той же версии.

```powershell
.\.venv\Scripts\python.exe -B tools\installer.py 0.19.0
```

Источник — только `dist\0.19.0\PoE2Track-Windows-x64.zip`. Установщик
`PoE2Track-Setup-0.19.0-x64.msi` и контрольная сумма `.msi.sha256`
появятся рядом. Для тестовой сборки добавьте `--test`, тогда все выходные
файлы попадут в `build\installer-test`.

Для распространения достаточно одного MSI. Пакет не подписан. По умолчанию выбран путь
`%LOCALAPPDATA%\Programs\PoE2Track`. Папку можно изменить в мастере.
Ярлыки в меню «Пуск» и на рабочем столе выбираются независимо.
Установка доступна текущему пользователю. Маркер `installed.flag` рядом с
программой переключает её на отдельное хранение личных данных.

Выпускайте каждую следующую сборку с большим номером версии. Для обновлений
сохраняйте константу `UPGRADE` в скрипте. Запуск той же версии открывает
восстановление или удаление. Удаление также доступно в приложениях Windows.

## Проверка без установки

После сборки с `--test` распакуйте административный образ в отдельный каталог.
Укажите уже собранную тестовую версию в переменной `$version`.

```powershell
$version = '0.19.0'
$d = (Resolve-Path .\build\installer-test).Path
$m = Join-Path $d "PoE2Track-Setup-$version-x64.msi"
$out = Join-Path $d ("extract-" + [guid]::NewGuid().ToString("N"))
$arguments = "/a `"$m`" /qn TARGETDIR=`"$out`" LocalAppDataFolder=`"$out`" INSTALLDIR=`"$out\Programs\PoE2Track`" /l*v `"$out.log`""
$proc = Start-Process -FilePath msiexec.exe -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
if ($proc.ExitCode -ne 0) { throw "Windows Installer $($proc.ExitCode) $out.log" }
Get-ChildItem -LiteralPath "$out\Programs\PoE2Track"
```

Этот режим проверяет распаковку. Проверку самого мастера, ярлыка,
обновления и удаления проводите в отдельной тестовой Windows.
