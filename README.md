# Eptal-Launcher-Next

<p><a href="README.md"><img src="https://img.shields.io/badge/lang-English-blue" alt="English"></a> <a href="README.ru.md"><img src="https://img.shields.io/badge/lang-Русский-lightgrey" alt="Русский"></a></p>

Local launcher for running websites on Windows (Next.js and static folders).

![Eptal-Launcher-Next EN](docs/screenshot-en.png)

## Features
- Run a Next.js project (`next dev`) or a static folder.
- Install dependencies (`npm install` / `pnpm install` / `npm ci`) with auto/selected package manager (`auto` / `npm` / `pnpm`) and cancel support.
- Offline copy of a ready `node_modules` folder from another source into the project.
- Delete `node_modules` in the selected project (with confirmation).
- Build project (`npm/pnpm run build`) from the launcher.
- Environment/port check, next free port selection, copy URL/LAN URL, open LAN URL in browser.
- Left action panel grouped into Project / Server / Service with `?` help buttons.
- Folder history, folder presets, project type detection, templates from `kit/`.
- Settings: IP/host, port, auto-open browser, auto-start project, settings export/import.
- Clear `.next`, open terminal in project folder, save/copy log.
- Dark UI, RU/EN interface, single-instance app.

## Run
- Ready exe: `EptalLauncher-Next.exe`
- From source (Python 3.9+ with Tkinter required):

```bat
python local_server.pyw
```

## How to use
1. Select a site folder.
2. For a Next.js project without `node_modules`, click **Install dependencies** or **Copy node_modules**.
3. Click **Start server**.
4. Open the site in browser.

## Common issues
- **No `node_modules` / Next.js does not start** — click **Install dependencies** and wait for exit code 0.
- **npm shows `fund`/`vulnerabilities`** — this is not an install error; exit code 0 means success.
- **`pnpm-lock.yaml` exists but pnpm is not installed** — launcher warns and can use npm fallback.
- **Port is busy** — change port, click **Stop old servers**, or use **Check port/Node**.
- **Site does not open** — check the folder (`package.json` for Next.js or `index.html` for static) and see console.
- **Install takes long** — internet is required; process can be cancelled.
- **Need LAN access** — set host to `0.0.0.0`; use **Copy LAN URL**.
- **Antivirus blocks exe** — run from source (`python local_server.pyw`).

## Node.js (for Next.js mode)
`node/` folder is not stored in Git (it's large). Next.js projects need Node.js in one of these ways:

### Option A (simpler): system Node.js
1. Download Node.js LTS for Windows: https://nodejs.org/
2. Install it.
3. Check: `node -v` and `npm -v`.

### Option B: portable Node.js next to launcher
1. Open https://nodejs.org/en/download
2. Download **Windows Binary (.zip)** (usually x64).
3. Unpack and rename the folder to `node`.
4. Put `node` next to `EptalLauncher-Next.exe`.

```text
Eptal-Launcher-Next\
  EptalLauncher-Next.exe
  local_server.pyw
  node\
    node.exe
    npm.cmd
    npx.cmd
```

## Build exe
Requires Python + PyInstaller (portable `python\` next to project or system Python).

```bat
build.bat
```

Details: `BUILD.md`.

## Structure
- `local_server.pyw` — launcher source code.
- `build.bat` — exe build script.
- `icon.ico` — icon.
- `kit/` — site templates.
- `node/` — portable Node.js (not included in git).
- `settings.json` — local settings (created automatically, not committed).
- `CHANGELOG.md` — changelog.

## Author
- GitHub: [sopelkavnosu](https://github.com/sopelkavnosu)

## License
MIT (`LICENSE`).
