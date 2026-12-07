# Сборка / переработка

## Что можно редактировать
- `local_server.pyw` — основной код лаунчера.
- `icon.ico` — иконка.
- `kit\` — шаблоны сайтов.

## Что нужно для пересборки exe
В папке `EptalLauncher-Next\` должна лежать папка `python\` с portable Python и PyInstaller:

- `python\python.exe`
- установленный пакет `PyInstaller`

Если `python\` есть, сборка:

```bat
build.bat
```

Или вручную:

```bat
python\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed --icon "icon.ico" --name "EptalLauncher-Next" "local_server.pyw"
copy /y dist\EptalLauncher-Next.exe EptalLauncher-Next.exe
```

## Если `python\` нет
Собрать exe на этом ПК нельзя. Можно:
- вернуть/положить сюда готовую portable-папку `python\` с PyInstaller;
- либо запускать исходник через Python (если Python установлен в системе).

Запуск исходника (когда есть Python):

```bat
python local_server.pyw
```
