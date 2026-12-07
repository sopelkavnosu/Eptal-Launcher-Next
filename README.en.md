# Eptal-Launcher-Next

<p><a href="README.en.md"><img src="https://img.shields.io/badge/lang-English-blue" alt="English"></a> <a href="README.md"><img src="https://img.shields.io/badge/lang-Русский-lightgrey" alt="Русский"></a></p>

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

## Download and run (GitHub Release)
1. Download `Eptal-Launcher-Next-v0.68.zip` from Releases.
2. Unpack it to a normal folder.
3. Run `EptalLauncher-Next.exe`.

The package already includes `node/` (portable Node.js), so separate Node.js installation is usually not required.

To run a Next.js site you also need the site project folder and its dependencies (`node_modules`):
- click **Install dependencies** in the launcher (internet required);
- or download `node_modules.zip` from the release and unpack `node_modules` into the site folder.

## Run from source
Python 3.9+ with Tkinter is required:

```bat
python local_server.pyw
```

## How to use
1. Select a site folder.
2. For a Next.js project without `node_modules`, click **Install dependencies** or **Copy node_modules**.
3. Click **Start server**.
4. Open the site in browser.

## Dependencies (important)
> These dependencies are needed to run and view the site in a browser (locally via launcher/Next.js).

- A Next.js project needs a `node_modules` folder in the project folder.
- **Install dependencies** runs `npm install` / `npm ci` / `pnpm install` in the selected project folder (internet and Node.js/npm required).
- **Copy node_modules** is an offline option: select a source that already contains a ready `node_modules` folder (or the `node_modules` folder itself), and the launcher copies it into the project.
- Do not select a random folder without `node_modules` as source, and do not copy dependencies into `node_modules` itself — source must be a folder containing `node_modules`, or the `node_modules` folder.
- If installation fails:
  1. Install Node.js LTS: https://nodejs.org/ (Windows Installer `.msi` or ZIP).
  2. Check in terminal: `node -v` and `npm -v`.
  3. Open the project folder in launcher and click **Install dependencies**.
  4. If there is no internet — copy ready `node_modules` from another working copy of the same project (same OS/Node version) using **Copy node_modules**.
  5. For portable setup, put Node.js into `node\` next to the launcher (see section below).

## Common issues
- **No `node_modules` / Next.js does not start** — click **Install dependencies** or **Copy node_modules**.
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
