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

## Problems and quick fixes

### Launcher startup
- **Windows SmartScreen / antivirus blocks exe** — click "More info" → "Run anyway" (if you trust the file), or run from source: `python local_server.pyw`.
- **Launcher does not open after double click** — do not run it from inside the ZIP; unpack the archive to a normal folder first (e.g. `C:\Eptal-Launcher-Next` or `D:\Eptal-Launcher-Next`).
- **Second instance does not open** — this is expected: launcher allows only one running instance. Close the already running launcher or end `EptalLauncher-Next.exe` in Task Manager.
- **Required files are missing after unpacking** — download `Eptal-Launcher-Next-v0.68.zip` from Releases (not only `node_modules.zip`).

### Site folder / project
- **Wrong folder selected** — for Next.js select the project root containing `package.json` (usually with `src/`, `app/`, `public/`). For a plain site select folder with `index.html`.
- **Launcher says not Next.js / site not found** — make sure you selected project root, not `src`, not `node_modules`, and not an archive.
- **Copied/release site does not run** — make sure the site folder is fully unpacked and path is normal (avoid very long paths).

### Dependencies (node_modules)
- **No `node_modules` / Next.js does not start** — click **Install dependencies** or **Copy node_modules** / use `node_modules.zip` from release.
- **`npm install` fails (no internet)** — download `node_modules.zip` from release and unpack `node_modules` into the site project root.
- **`npm install` gives an error** — check console: common reasons are no internet, proxy/network block, permissions, locked files. Try running launcher from a normal writable folder (not `Program Files`) and retry.
- **npm shows `fund`/`vulnerabilities`** — not an install error. Success means finished with exit code `0`.
- **`pnpm-lock.yaml` exists but pnpm is not installed** — launcher warns and may fallback to npm. If project strictly requires pnpm, install pnpm or use ready `node_modules`.
- **Copy node_modules cannot find source** — select either the `node_modules` folder itself, or a folder that contains it.
- **Copied dependencies do not work** — `node_modules` must match this project and your OS/Node version. The safest option is **Install dependencies**.

### Server / browser / port
- **Port is busy** — use **Check port/Node** or **Next free port**, or set port manually.
- **Site does not open in browser** — make sure server is running (green status), then click **Open in browser** or **Copy URL**.
- **Page opens but site is blank/errors** — check launcher console and browser console (F12). For Next.js make sure dependencies are installed.
- **Need LAN access from another device** — set host to `0.0.0.0`, restart server, use **Copy LAN URL**. Windows Firewall may ask for permission.
- **LAN URL does not open from phone/another PC** — devices must be in the same network; check firewall and correct IP.

### Build / Node.js
- **Next.js does not start, Node.js not found** — full launcher package includes `node/`; if using separate exe/source, install Node.js LTS or put portable Node.js into `node\` next to launcher.
- **Build fails** — check dependencies, console errors and Node.js version. For cache issues try **Clear .next**.
- **Antivirus interferes with npm/node** — add project/launcher folder to exclusions or use a trusted folder.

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

## Support / Contact
- If something does not start or you get an error, open an [Issue](https://github.com/sopelkavnosu/Eptal-Launcher-Next/issues).
- I can help quickly and suggest a fix.

## Author
- GitHub: [sopelkavnosu](https://github.com/sopelkavnosu)

## License
MIT (`LICENSE`).
