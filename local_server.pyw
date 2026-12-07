"""Локальный сервер сайтов.

Небольшая программа для Windows: выбираете папку с сайтом, нажимаете
«Запустить сервер» — поднимается локальный сервер, сайт открывается
в браузере. Поддерживаются два режима:

- проект Next.js — запускается настоящий `next dev` (нужен Node.js);
- обычная папка — статические файлы отдаются встроенным HTTP-сервером.

Сервер работает, пока открыто окно.
"""

from __future__ import annotations

import json
import mimetypes
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

# Папка программы: настройки лежат рядом, в другие места ничего не пишется
# При запуске из exe (PyInstaller) берём папку exe, а не временную папку распаковки
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent
SETTINGS_FILE = BASE_DIR / "settings.json"
# Portable-сборка Node.js лежит рядом с программой
NODE_DIR = BASE_DIR / "node"

DEFAULT_PORT = 8000
NEXT_PORT = 3000
DEFAULT_HOST = "127.0.0.1"
PORT_TRIES = 30
LOG_LIMIT = 2000

# Браузер должен получать правильные типы файлов, которых нет в старых справочниках
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/avif", ".avif")
mimetypes.add_type("font/woff2", ".woff2")


def find_start_page(folder):
    """Ищет стартовую страницу: index.html или единственный HTML-файл в корне."""
    if (folder / "index.html").is_file():
        return "index.html"
    pages = sorted(p.name for p in folder.glob("*.html") if p.is_file())
    if len(pages) == 1:
        return pages[0]
    return None


def find_node_dir():
    """Ищет Node.js: сначала portable-папку рядом с программой, потом PATH."""
    for folder in (NODE_DIR, NODE_DIR / "bin"):
        if (folder / "node.exe").is_file():
            return folder
    exe = shutil.which("node")
    return Path(exe).parent if exe else None


def get_lan_ip():
    """Определяет локальный IP для доступа из LAN."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def is_next_project(folder):
    """Определяет проект Next.js по package.json."""
    package = folder / "package.json"
    if not package.is_file():
        return False
    try:
        data = json.loads(package.read_text("utf-8"))
    except (OSError, ValueError):
        return False
    deps = {}
    for key in ("dependencies", "devDependencies"):
        deps.update(data.get(key) or {})
    return "next" in deps


def instruction_text(lang="ru"):
    """Текст инструкции: какую папку выбирать и как запускать сайт."""
    if lang == "en":
        lines = [
            "Which folder to choose",
            "",
            "1. Working site (Next.js) — project folder containing package.json and src.",
            "   Dependencies are required: node_modules folder.",
            "   If node_modules is missing, click “Install dependencies”.",
            "",
            "2. Release/copy of the site — folder with the same structure (package.json, src, public).",
            "",
            "3. Static HTML — folder with index.html (or a single HTML file).",
            "",
            "How to use",
            "  1) Choose a folder (or pick from the list).",
            "  2) For Next.js without node_modules — click “Install dependencies”.",
            "  3) Click “Start server”.",
            "  4) “Open in browser” / “Copy URL”.",
            "",
            "Common issues",
            "  • Missing node_modules / Next.js start error — click “Install dependencies” and wait for exit code 0.",
            "  • npm fund/vulnerabilities messages are not install errors; success means exit code 0.",
            "  • Port is busy — change port or click “Stop old servers”.",
            "  • Site does not open — check the folder (needs package.json or index.html) and see console.",
            "  • npm install needs internet and may take several minutes.",
            "  • Host 0.0.0.0 exposes access to LAN; keep 127.0.0.1 for local use.",
            "  • If antivirus blocks exe, run from source (python local_server.pyw).",
        ]
        return "\n".join(lines)

    lines = [
        "Какую папку выбирать",
        "",
        "1. Рабочий сайт (Next.js) — папка проекта, где лежат package.json и src.",
        "   Для запуска нужны зависимости: папка node_modules.",
        "   Если node_modules нет, нажмите «Установить зависимости».",
        "",
        "2. Готовый релиз/копия сайта — папка с тем же составом (package.json, src, public).",
        "",
        "3. Статический HTML — папка с index.html (или одним HTML-файлом).",
        "",
        "Порядок работы",
        "  1) «Выбрать папку…» (или выбрать из списка).",
        "  2) Если это Next.js и нет node_modules — «Установить зависимости».",
        "  3) «Запустить сервер».",
        "  4) «Открыть в браузере» / «Копировать URL».",
        "",
        "Частые проблемы",
        "  • Нет node_modules / ошибка запуска Next.js — нажмите «Установить зависимости», дождитесь кода 0 в консоли.",
        "  • npm install пишет про fund/vulnerabilities — это не ошибка установки; важно сообщение «завершён (код 0)».",
        "  • Порт занят — смените порт или нажмите «Остановить старые серверы».",
        "  • Не открывается сайт — проверьте папку (должен быть package.json или index.html) и смотрите консоль.",
        "  • Нужен интернет для npm install; установка может занять несколько минут.",
        "  • Хост 0.0.0.0 открывает доступ из LAN; для обычной работы оставляйте 127.0.0.1.",
        "  • Если exe блокирует антивирус, используйте исходник (python local_server.pyw).",
    ]
    return "\n".join(lines)


class Tooltip:
    """Всплывающая подсказка при наведении на кнопку."""

    def __init__(self, widget, text, delay=400):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.tip = None
        self.job = None
        widget.bind("<Enter>", self.schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def schedule(self, _event=None):
        """Запускает таймер показа, чтобы подсказка не мелькала при проходе мышью."""
        self.cancel()
        self.job = self.widget.after(self.delay, self.show)

    def cancel(self):
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None

    def show(self):
        """Показывает окно подсказки под кнопкой."""
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry("+%d+%d" % (x, y))
        tk.Label(
            self.tip,
            text=self.text,
            justify="left",
            background="#2a2f36",
            foreground="#e6edf3",
            relief="solid",
            borderwidth=1,
            font=("Segoe UI", 9),
            padx=8,
            pady=6,
        ).pack()

    def hide(self, _event=None):
        """Скрывает подсказку."""
        self.cancel()
        if self.tip:
            self.tip.destroy()
            self.tip = None


class RoundedButton(tk.Canvas):
    """Скруглённая кнопка на Canvas для современного вида."""

    def __init__(self, parent, text, command, bg="#2f353d", fg="#e6edf3",
                 hover="#3a414a", active="#343b44", disabled_bg="#292d34",
                 disabled_fg="#6b7280", radius=10, height=38, font=("Segoe UI", 10),
                 canvas_bg="#1f2328"):
        super().__init__(parent, height=height, bg=canvas_bg, highlightthickness=0, bd=0)
        self._text = text
        self._command = command
        self._bg = bg
        self._fg = fg
        self._hover = hover
        self._active = active
        self._disabled_bg = disabled_bg
        self._disabled_fg = disabled_fg
        self._radius = radius
        self._font = font
        self._state = "normal"
        self._current = bg
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def configure(self, **kwargs):
        """Поддержка state=normal/disabled для совместимости с ttk-кнопками."""
        if "state" in kwargs:
            self._state = kwargs.pop("state")
            self._current = self._bg if self._state == "normal" else self._disabled_bg
            self._draw()
        if "text" in kwargs:
            self._text = kwargs.pop("text")
            self._draw()
        if kwargs:
            super().configure(**kwargs)

    config = configure

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 10)
        h = max(self.winfo_height(), 10)
        r = min(self._radius, h // 2, w // 2)
        color = self._current if self._state == "normal" else self._disabled_bg
        fg = self._fg if self._state == "normal" else self._disabled_fg
        # Скруглённый прямоугольник
        self._rounded_rect(2, 2, w - 2, h - 2, r, fill=color, outline="#3a4048")
        self.create_text(w // 2, h // 2, text=self._text, fill=fg, font=self._font)

    def _rounded_rect(self, x1, y1, x2, y2, r, **kwargs):
        points = [
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        ]
        return self.create_polygon(points, smooth=True, **kwargs)

    def _on_enter(self, _e):
        if self._state == "normal":
            self._current = self._hover
            self._draw()

    def _on_leave(self, _e):
        self._current = self._bg if self._state == "normal" else self._disabled_bg
        self._draw()

    def _on_press(self, _e):
        if self._state == "normal":
            self._current = self._active
            self._draw()

    def _on_release(self, e):
        if self._state != "normal":
            return
        inside = 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height()
        self._current = self._hover if inside else self._bg
        self._draw()
        if inside and self._command:
            self._command()


class SiteServer:
    """HTTP-сервер для выбранной папки: запуск в отдельном потоке и остановка."""

    def __init__(self, log):
        self.log = log
        self.httpd = None
        self.thread = None
        self.root_dir = None
        self.port = None

    @property
    def running(self):
        return bool(self.thread and self.thread.is_alive())

    @staticmethod
    def port_is_free(port):
        """Проверяет, свободен ли порт для запуска локального сервера."""
        # Если порт уже слушается и принимает подключения — он занят
        for host in ("127.0.0.1", "::1"):
            try:
                with socket.create_connection((host, port), timeout=0.2):
                    return False
            except OSError:
                pass
        # Дополнительная проверка bind (без SO_REUSEADDR), чтобы не выбрать порт, занятый слушателем
        for family, addr in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
            try:
                with socket.socket(family, socket.SOCK_STREAM) as sock:
                    sock.bind((addr, port))
            except OSError:
                if family == socket.AF_INET:
                    return False
                # IPv6 может быть недоступен в системе — игнорируем
        return True

    def pick_port(self, preferred):
        """Ищет свободный порт, начиная с указанного."""
        for port in range(preferred, min(preferred + PORT_TRIES, 65536)):
            if self.port_is_free(port):
                return port
        return 0  # 0 — система выберет свободный порт сама

    def _make_handler(self, root_dir):
        log = self.log

        class Handler(SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=str(root_dir), **kwargs)

            def log_message(self, fmt, *args):
                log(fmt % args)

            def log_error(self, fmt, *args):
                log("Ошибка запроса: " + (fmt % args))

        return Handler

    def start(self, root_dir, port, host=DEFAULT_HOST):
        """Поднимает сервер; возвращает фактический порт."""
        if self.running:
            raise RuntimeError("Сервер уже запущен")
        handler = self._make_handler(root_dir)
        try:
            self.httpd = ThreadingHTTPServer((host, port), handler)
        except OSError as exc:
            raise RuntimeError("Не удалось занять %s:%s: %s" % (host, port, exc)) from exc
        self.httpd.daemon_threads = True
        self.root_dir = str(root_dir)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(
            target=self.httpd.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="site-server",
            daemon=True,
        )
        self.thread.start()
        return self.port

    def stop(self):
        """Останавливает сервер и освобождает порт."""
        if not self.httpd:
            return
        httpd, thread = self.httpd, self.thread
        self.httpd = None
        self.thread = None
        httpd.shutdown()
        httpd.server_close()
        if thread:
            thread.join(timeout=3)


class NextServer:
    """Dev-сервер Next.js: запускает next dev и читает его вывод."""

    def __init__(self, log, on_ready, on_exit):
        self.log = log
        self.on_ready = on_ready
        self.on_exit = on_exit
        self.process = None
        self.thread = None
        self.url = ""
        self.port = None

    @property
    def running(self):
        return bool(self.process and self.process.poll() is None)

    def start(self, project_dir, port, host=DEFAULT_HOST):
        """Запускает dev-сервер; адрес придёт в on_ready из потока чтения вывода."""
        if self.running:
            raise RuntimeError("Сервер уже запущен")
        node_dir = find_node_dir()
        if node_dir is None:
            raise RuntimeError(
                "Node.js не найден.\n\n"
                "Положите portable-сборку Node.js в папку node рядом с программой "
                "или установите Node.js в систему."
            )

        node_exe = node_dir / "node.exe"
        next_bin = project_dir / "node_modules" / "next" / "dist" / "bin" / "next"
        if next_bin.is_file():
            # Прямой запуск next dev: один процесс, его проще остановить
            cmd = [str(node_exe), str(next_bin), "dev", "-H", str(host), "-p", str(port)]
        else:
            npm = node_dir / "npm.cmd"
            if not npm.is_file():
                raise RuntimeError("В папке node нет npm.cmd — сборка Node.js неполная.")
            cmd = [str(npm), "run", "dev", "--", "-H", str(host), "-p", str(port)]

        env = os.environ.copy()
        env["PATH"] = str(node_dir) + os.pathsep + env.get("PATH", "")
        process = subprocess.Popen(
            cmd,
            cwd=str(project_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.process = process
        self.port = port
        self.url = ""
        self.thread = threading.Thread(target=self._pump, args=(process,), name="next-dev", daemon=True)
        self.thread.start()

    def _pump(self, process):
        """Читает вывод Next.js, ловит адрес сайта и сообщает о завершении."""
        url_found = False
        try:
            for line in process.stdout:
                text = line.rstrip()
                if not text:
                    continue
                self.log("Next.js: " + text)
                if url_found:
                    continue
                match = re.search(r"http://(?:localhost|127\.0\.0\.1):(\d+)", text)
                if match:
                    url_found = True
                    self.port = int(match.group(1))
                    self.url = "http://localhost:%d/" % self.port
                    self.on_ready(self.url)
        finally:
            code = process.wait()
            # Не затираем состояние, если уже запущен новый процесс (перезапуск)
            if self.process is process:
                self.process = None
            self.on_exit(code)

    def stop(self):
        """Останавливает dev-сервер вместе с дочерними процессами."""
        process = self.process
        if not process or process.poll() is not None:
            return
        # taskkill /T гасит всё дерево процессов, которое породил next dev
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.log("Не удалось дождаться остановки Next.js.")


TEXTS = {
    "ru": {
        "app_title": "Локальный сервер сайтов",
        "actions": "Действия",
        "version": "Версия 0.68",
        "choose_folder": "Выбрать папку:",
        "open_folder": "Открыть папку",
        "install_deps": "Установить зависимости",
        "copy_node_modules": "Скопировать node_modules",
        "delete_node_modules": "Удалить node_modules",
        "instruction": "Инструкция",
        "start_server": "Запустить сервер",
        "open_browser": "Открыть в браузере",
        "copy_url": "Копировать URL",
        "restart_server": "Обновить сервер",
        "stop_old": "Остановить старые серверы",
        "stop_server": "Остановить сервер",
        "copy_log": "Копировать консоль",
        "clear_log": "Очистить консоль",
        "reset_settings": "Сбросить настройки",
        "launcher_folder": "Папка лаунчера",
        "open_settings": "Открыть settings.json",
        "copy_template": "Копировать шаблон в сайт",
        "copy_lan_url": "Копировать LAN URL",
        "open_lan_browser": "Открыть LAN в браузере",
        "check_env": "Проверить порт/Node",
        "diagnostics": "Диагностика",
        "next_port": "Следующий порт",
        "save_log": "Сохранить лог",
        "open_terminal": "Открыть терминал",
        "clear_next": "Очистить .next",
        "build_project": "Собрать проект",
        "open_build": "Открыть папку сборки",
        "export_settings": "Экспорт настроек",
        "import_settings": "Импорт настроек",
        "save_preset": "Сохранить пресет",
        "delete_preset": "Удалить пресет",
        "pm_label": "Менеджер пакетов:",
        "install_mode_label": "Команда npm:",
        "site": "Сайт",
        "folder_label": "Папка сайта:",
        "server": "Сервер",
        "host": "IP/Хост:",
        "port": "Порт:",
        "auto_open": "Открывать браузер после запуска",
        "auto_start": "Автозапуск проекта при старте",
        "console": "Консоль",
        "status_stopped": "Сервер остановлен",
        "status_running": "Сервер работает",
        "status_starting": "Запускаю Next.js…",
        "status_restarting": "Перезапуск сервера…",
        "env_checking": "Окружение: проверка…",
        "project_none": "Тип проекта: не выбран",
        "project_missing": "Тип проекта: папка не найдена",
        "project_next": "Тип проекта: Next.js (next dev)",
        "project_html": "Тип проекта: статический сайт (HTML)",
        "project_static": "Тип проекта: статическая папка (список файлов)",
        "ready_log": "Готов к работе. Выберите папку с сайтом и нажмите «Запустить сервер».",
        "lang_button": "EN",
        "lang_help": "Переключает язык интерфейса (русский/английский).",
        "help_choose_folder": "Открывает выбор папки проекта/сайта. Выбранная папка используется для запуска, установки зависимостей и копирования шаблонов.",
        "help_open_folder": "Открывает выбранную папку сайта в проводнике Windows.",
        "help_install_deps": "Запускает установку зависимостей в выбранной папке проекта. Нужно, когда у проекта нет node_modules.",
        "help_copy_node_modules": "Копирует готовую папку node_modules из выбранного источника в папку проекта (офлайн-способ).",
        "help_delete_node_modules": "Удаляет папку node_modules в выбранном проекте (с подтверждением).",
        "help_instruction": "Показывает краткую инструкцию по выбору папки и запуску сайта.",
        "help_start_server": "Запускает сервер для выбранной папки. Для Next.js — next dev, для обычной папки — статический сервер.",
        "help_open_browser": "Открывает текущий адрес запущенного сайта в браузере.",
        "help_copy_url": "Копирует URL запущенного сайта в буфер обмена.",
        "help_restart_server": "Перезапускает сервер для текущей выбранной папки.",
        "help_stop_old": "Останавливает другие процессы, занявшие порты разработки (3000/8000 диапазоны).",
        "help_stop_server": "Останавливает текущий запущенный сервер и освобождает порт.",
        "help_copy_log": "Копирует весь текст из консоли лаунчера в буфер обмена.",
        "help_clear_log": "Очищает окно консоли в лаунчере.",
        "help_reset_settings": "Сбрасывает сохранённые настройки лаунчера (папка, порт, хост, список, автозапуск).",
        "help_launcher_folder": "Открывает папку, где находится лаунчер.",
        "help_open_settings": "Открывает файл настроек settings.json.",
        "help_copy_template": "Копирует готовый шаблон из папки kit в выбранную папку сайта. Существующие файлы не перезаписываются.",
        "help_copy_lan_url": "Показывает и копирует LAN URL для доступа из локальной сети.",
        "help_open_lan_browser": "Открывает сайт по LAN-адресу в браузере (полезно при 0.0.0.0).",
        "help_check_env": "Проверяет Node.js и свободен ли выбранный порт.",
        "help_diagnostics": "Показывает диагностику: Node/npm/pnpm, проект, зависимости, порт и менеджер пакетов.",
        "help_next_port": "Подбирает и подставляет следующий свободный порт.",
        "help_save_log": "Сохраняет лог консоли в .txt файл.",
        "help_open_terminal": "Открывает cmd в папке выбранного проекта.",
        "help_clear_next": "Удаляет папку .next в выбранном проекте (с подтверждением).",
        "help_build_project": "Запускает в выбранном проекте команду next build / npm run build. После успешной сборки открывает папку сборки.",
        "help_open_build": "Открывает папку сборки проекта (.next/out/dist/build).",
        "help_export_settings": "Сохраняет текущие настройки лаунчера в отдельный файл JSON.",
        "help_import_settings": "Загружает настройки лаунчера из файла JSON.",
        "help_save_preset": "Сохраняет текущую папку сайта в быстрые пресеты.",
    },
    "en": {
        "app_title": "Local Site Server",
        "actions": "Actions",
        "version": "Version 0.68",
        "choose_folder": "Choose folder:",
        "open_folder": "Open folder",
        "install_deps": "Install dependencies",
        "copy_node_modules": "Copy node_modules",
        "delete_node_modules": "Delete node_modules",
        "instruction": "Instructions",
        "start_server": "Start server",
        "open_browser": "Open in browser",
        "copy_url": "Copy URL",
        "restart_server": "Restart server",
        "stop_old": "Stop old servers",
        "stop_server": "Stop server",
        "copy_log": "Copy console",
        "clear_log": "Clear console",
        "reset_settings": "Reset settings",
        "launcher_folder": "Launcher folder",
        "open_settings": "Open settings.json",
        "copy_template": "Copy template to site",
        "copy_lan_url": "Copy LAN URL",
        "open_lan_browser": "Open LAN in browser",
        "check_env": "Check port/Node",
        "diagnostics": "Diagnostics",
        "next_port": "Next free port",
        "save_log": "Save log",
        "open_terminal": "Open terminal",
        "clear_next": "Clear .next",
        "build_project": "Build project",
        "open_build": "Open build folder",
        "export_settings": "Export settings",
        "import_settings": "Import settings",
        "save_preset": "Save preset",
        "delete_preset": "Delete preset",
        "pm_label": "Package manager:",
        "install_mode_label": "npm command:",
        "site": "Site",
        "folder_label": "Site folder:",
        "server": "Server",
        "host": "IP/Host:",
        "port": "Port:",
        "auto_open": "Open browser after start",
        "auto_start": "Auto-start project on launch",
        "console": "Console",
        "status_stopped": "Server stopped",
        "status_running": "Server is running",
        "status_starting": "Starting Next.js…",
        "status_restarting": "Restarting server…",
        "env_checking": "Environment: checking…",
        "project_none": "Project type: not selected",
        "project_missing": "Project type: folder not found",
        "project_next": "Project type: Next.js (next dev)",
        "project_html": "Project type: static site (HTML)",
        "project_static": "Project type: static folder (file list)",
        "ready_log": "Ready. Choose a site folder and click Start server.",
        "lang_button": "RU",
        "lang_help": "Switches interface language (Russian/English).",
        "help_choose_folder": "Opens folder picker for project/site. Selected folder is used for start, dependencies install and template copying.",
        "help_open_folder": "Opens the selected site folder in Windows Explorer.",
        "help_install_deps": "Runs dependency installation in the selected project folder. Needed when node_modules is missing.",
        "help_copy_node_modules": "Copies a ready node_modules folder from selected source into project folder (offline).",
        "help_delete_node_modules": "Deletes node_modules folder in selected project (with confirmation).",
        "help_instruction": "Shows short instructions for choosing a folder and starting the site.",
        "help_start_server": "Starts a server for the selected folder. Next.js uses next dev; plain folders use a static server.",
        "help_open_browser": "Opens the current site URL in the browser.",
        "help_copy_url": "Copies the current site URL to clipboard.",
        "help_restart_server": "Restarts the server for the selected folder.",
        "help_stop_old": "Stops other processes using development ports (3000/8000 ranges).",
        "help_stop_server": "Stops the current server and frees the port.",
        "help_copy_log": "Copies all launcher console text to clipboard.",
        "help_clear_log": "Clears the launcher console.",
        "help_reset_settings": "Resets saved launcher settings (folder, port, host, history, autostart).",
        "help_launcher_folder": "Opens the folder where the launcher is located.",
        "help_open_settings": "Opens the settings.json file.",
        "help_copy_template": "Copies a ready template from kit to the selected site folder. Existing files are not overwritten.",
        "help_copy_lan_url": "Shows and copies LAN URL for local network access.",
        "help_open_lan_browser": "Opens the site by LAN address in browser (useful with 0.0.0.0).",
        "help_check_env": "Checks Node.js and whether the selected port is free.",
        "help_diagnostics": "Shows diagnostics: Node/npm/pnpm, project, dependencies, port and package manager.",
        "help_next_port": "Finds and sets the next free port.",
        "help_save_log": "Saves console log to a .txt file.",
        "help_open_terminal": "Opens cmd in the selected project folder.",
        "help_clear_next": "Deletes .next folder in selected project (with confirmation).",
        "help_build_project": "Runs next build / npm run build in the selected project. Opens build folder on success.",
        "help_open_build": "Opens project build folder (.next/out/dist/build).",
        "help_export_settings": "Saves current launcher settings to a JSON file.",
        "help_import_settings": "Loads launcher settings from a JSON file.",
        "help_save_preset": "Saves current site folder to quick presets.",
    },
}


class App:
    """Окно программы: выбор папки, запуск сервера, консоль и статус."""

    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.server = SiteServer(self.push_log)
        self.next_gen = 0
        self.next_server = NextServer(
            self.push_log,
            lambda url, gen=0: self.events.put(("ready", url, gen)),
            lambda code, gen=0: self.events.put(("exit", code, gen)),
        )
        self.settings = self.load_settings()
        self.start_url = ""
        self.mode = ""  # "" — остановлено, "static" — папка, "next" — Next.js
        self.next_open_browser = False
        self._next_probe_at = 0.0
        self.recent_folders = [p for p in self.settings.get("recent_folders", []) if isinstance(p, str)]
        self.install_running = False
        self.install_process = None
        self.build_running = False
        self.build_process = None
        self.copying_node_modules = False
        self.lang = str(self.settings.get("lang", "ru"))
        if self.lang not in ("ru", "en"):
            self.lang = "ru"

        root.title(self.t("app_title"))
        geometry = str(self.settings.get("geometry", "980x860"))
        root.geometry(geometry)
        root.minsize(860, 760)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        icon_path = BASE_DIR / "icon.ico"
        if icon_path.is_file():
            try:
                root.iconbitmap(default=str(icon_path))
            except Exception:
                pass
        self.folder_var = tk.StringVar(value=self.settings.get("folder", ""))
        self.port_var = tk.StringVar(value=str(self.settings.get("port", DEFAULT_PORT)))
        self.host_var = tk.StringVar(value=str(self.settings.get("host", DEFAULT_HOST)))
        self.auto_open_var = tk.BooleanVar(value=bool(self.settings.get("auto_open", False)))
        self.auto_start_var = tk.BooleanVar(value=bool(self.settings.get("auto_start", False)))
        self.pm_var = tk.StringVar(value=str(self.settings.get("package_manager", "auto")))
        self.install_mode_var = tk.StringVar(value=str(self.settings.get("install_mode", "install")))
        self.presets = [p for p in self.settings.get("presets", []) if isinstance(p, str)]
        self.status_var = tk.StringVar(value="")
        self.url_var = tk.StringVar(value="")
        self.env_var = tk.StringVar(value="")

        self.build_ui()
        self.status_var.set(self.t("status_stopped"))
        self.env_var.set(self.t("env_checking"))
        self.set_running(False)
        self.update_project_info()
        self.check_environment()
        self.push_log(self.t("ready_log"))
        self.root.after(150, self.drain_events)
        if "--selftest" not in sys.argv and self.auto_start_var.get():
            folder = self.folder_var.get().strip()
            if folder and Path(folder).is_dir():
                self.root.after(400, lambda: self.start_server(open_browser=self.auto_open_var.get()))

    # ---------- Интерфейс ----------

    def build_ui(self):
        """Собирает панели, кнопки и консоль."""
        # Тёмная тема оформления (тёмно-серый современный стиль)
        bg = "#1f2328"
        panel = "#2a2f36"
        panel_alt = "#252a31"
        fg = "#e6edf3"
        muted = "#9aa4b2"
        accent = "#3b82f6"
        border = "#3a4048"
        self._bg = bg
        self._fg = fg
        self._muted = muted
        self._panel = panel

        self.root.configure(bg=bg)
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=bg, foreground=fg, fieldbackground=panel_alt, bordercolor=border)
        style.configure("TFrame", background=bg)
        style.configure("TLabel", background=bg, foreground=fg)
        style.configure("TLabelframe", background=bg, foreground=fg, bordercolor=border, borderwidth=1, relief="solid")
        style.configure("TLabelframe.Label", background=bg, foreground=muted)
        style.configure("TButton", background=panel, foreground=fg, padding=(10, 6), bordercolor=border)
        style.map(
            "TButton",
            background=[("active", "#343a42"), ("pressed", "#2f353d"), ("disabled", "#2a2f36")],
            foreground=[("disabled", "#6b7280")],
        )
        style.configure("TEntry", fieldbackground=panel_alt, foreground=fg, insertcolor=fg)
        style.configure("TSpinbox", fieldbackground=panel_alt, foreground=fg, arrowsize=12)
        style.configure("TCombobox", fieldbackground=panel_alt, background=panel, foreground=fg, arrowcolor=fg)
        style.map("TCombobox", fieldbackground=[("readonly", panel_alt)], foreground=[("readonly", fg)])
        style.configure("TCheckbutton", background=bg, foreground=fg)
        style.map("TCheckbutton", background=[("active", bg)], foreground=[("active", fg)])

        outer = ttk.Frame(self.root, padding=12)
        outer.pack(fill="both", expand=True)

        # Верхняя строка: заголовок слева, переключатель языка справа
        top = tk.Frame(outer, bg=bg)
        top.pack(fill="x", pady=(0, 8))
        title_wrap = tk.Frame(top, bg=bg)
        title_wrap.pack(side="left")
        tk.Label(title_wrap, text="Eptal-Launcher-Next", bg=bg, fg=fg,
                 font=("Segoe UI Semibold", 13)).pack(anchor="w")
        self.version_label = tk.Label(title_wrap, text=self.t("version"), bg=bg, fg=muted,
                 font=("Segoe UI", 9))
        self.version_label.pack(anchor="w", pady=(2, 0))
        lang_row = tk.Frame(top, bg=bg)
        lang_row.pack(side="right", anchor="n")
        self.lang_btn = RoundedButton(lang_row, text=self.t("lang_button"), command=self.toggle_lang,
                                      bg="#3a4048", fg=fg, hover="#4a525c", active="#343b44",
                                      disabled_bg="#292d33", disabled_fg="#6b7280",
                                      radius=10, height=32, canvas_bg=bg)
        self.lang_btn.configure(width=70)
        self.lang_btn.pack(side="right")

        content = ttk.Frame(outer)
        content.pack(fill="both", expand=True)

        # Левая панель: кнопки управления
        left = tk.Frame(content, bg=bg)
        left.pack(side="left", fill="y", padx=(0, 10))

        self.actions_frame = ttk.LabelFrame(left, text=self.t("actions"), padding=10)
        self.actions_frame.pack(side="left", fill="y")

        # Прокручиваемая область кнопок (чтобы панель не переполнялась)
        actions_canvas = tk.Canvas(self.actions_frame, bg=bg, highlightthickness=0, bd=0, width=260)
        actions_scroll = ttk.Scrollbar(self.actions_frame, orient="vertical", command=actions_canvas.yview)
        actions_canvas.configure(yscrollcommand=actions_scroll.set)
        actions_scroll.pack(side="right", fill="y")
        actions_canvas.pack(side="left", fill="both", expand=True)
        btn_wrap = tk.Frame(actions_canvas, bg=bg)
        _actions_window = actions_canvas.create_window((0, 0), window=btn_wrap, anchor="nw")
        def _on_actions_conf(_e=None):
            actions_canvas.configure(scrollregion=actions_canvas.bbox("all"))
            actions_canvas.itemconfigure(_actions_window, width=actions_canvas.winfo_width())
        btn_wrap.bind("<Configure>", _on_actions_conf)
        actions_canvas.bind("<Configure>", _on_actions_conf)
        def _on_actions_wheel(event):
            actions_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        actions_canvas.bind_all("<MouseWheel>", _on_actions_wheel)

        self._action_buttons = []

        def make_btn(key, command, pady=(0, 6), help_key=None, accent=False):
            # Создание скруглённой кнопки действия и кнопки-подсказки
            row = tk.Frame(btn_wrap, bg=bg)
            row.pack(fill="x", pady=pady)
            if accent:
                btn = RoundedButton(row, text=self.t(key), command=command,
                                       bg="#2f7d4f", fg=fg, hover="#38915c", active="#2a6f46",
                                       disabled_bg="#2a3a31", disabled_fg="#6b7280",
                                       radius=12, height=38, canvas_bg=bg)
            else:
                btn = RoundedButton(row, text=self.t(key), command=command, bg="#323840", fg=fg,
                                    hover="#3c444f", active="#2d333b", disabled_bg="#292d33",
                                    disabled_fg="#6b7280", radius=12, height=38, canvas_bg=bg)
            btn.configure(width=210)
            btn.pack(side="left")
            help_btn = None
            if help_key:
                # Кнопка с вопросом: показывает описание назначения кнопки
                help_btn = RoundedButton(row, text="?", command=lambda k=key, hk=help_key: self.show_message(self.t(k), self.t(hk)),
                                         bg="#3a4048", fg=fg, hover="#4a525c", active="#343b44",
                                         disabled_bg="#292d33", disabled_fg="#6b7280",
                                         radius=10, height=38, canvas_bg=bg)
                help_btn.configure(width=34)
                help_btn.pack(side="left", padx=(6, 0))
            self._action_buttons.append((btn, key, help_btn, help_key))
            return btn

        # Выбор папки выполняется через поле/список справа

        # Кнопка открытия папки перенесена в блок "Сайт"
        self._section_labels = []
        def section(title_ru, title_en):
            # Заголовок группы кнопок
            lbl = tk.Label(btn_wrap, text=(title_ru if self.lang == "ru" else title_en), bg=bg, fg=muted,
                     font=("Segoe UI", 8, "bold"))
            lbl.pack(anchor="w", pady=(2, 4))
            self._section_labels.append((lbl, title_ru, title_en))

        section("ПРОЕКТ", "PROJECT")
        # Кнопка установки зависимостей в выбранной папке проекта
        self.install_deps_btn = make_btn("install_deps", self.install_dependencies, help_key="help_install_deps")

        # Кнопка копирования готовых node_modules в проект
        self.copy_node_modules_btn = make_btn("copy_node_modules", self.copy_node_modules, help_key="help_copy_node_modules")

        # Кнопка удаления node_modules из проекта
        self.delete_node_modules_btn = make_btn("delete_node_modules", self.delete_node_modules, help_key="help_delete_node_modules")

        # Кнопка сборки проекта
        self.build_btn = make_btn("build_project", self.build_project, help_key="help_build_project")

        # Кнопка открытия папки сборки
        self.open_build_btn = make_btn("open_build", self.open_build_folder_manual, help_key="help_open_build")

        # Кнопка открытия терминала в папке проекта
        self.open_terminal_btn = make_btn("open_terminal", self.open_terminal, help_key="help_open_terminal")

        # Кнопка очистки .next
        self.clear_next_btn = make_btn("clear_next", self.clear_next_cache, help_key="help_clear_next")

        # Кнопка-подсказка: какую папку выбирать для запуска
        self.help_btn = make_btn("instruction", self.show_help, pady=(0, 8), help_key="help_instruction")

        section("СЕРВЕР", "SERVER")
        # Кнопка запуска локального сервера (основное действие, акцентная)
        self.start_btn = make_btn("start_server", self.start_server, help_key="help_start_server", accent=True)

        # Кнопка открытия сайта в браузере
        self.open_btn = make_btn("open_browser", self.open_browser, help_key="help_open_browser")

        # Кнопка копирования адреса сайта
        self.copy_url_btn = make_btn("copy_url", self.copy_url, help_key="help_copy_url")

        # Кнопка копирования LAN URL
        self.copy_lan_url_btn = make_btn("copy_lan_url", self.copy_lan_url, help_key="help_copy_lan_url")

        # Кнопка открытия LAN URL в браузере
        self.open_lan_btn = make_btn("open_lan_browser", self.open_lan_url, help_key="help_open_lan_browser")

        # Кнопка проверки окружения и порта
        self.check_env_btn = make_btn("check_env", self.check_port_and_env, help_key="help_check_env")

        # Кнопка диагностики
        self.diagnostics_btn = make_btn("diagnostics", self.diagnostics, help_key="help_diagnostics")

        # Кнопка подбора следующего свободного порта
        self.next_port_btn = make_btn("next_port", self.use_next_free_port, help_key="help_next_port")

        # Кнопка перезапуска сервера (обновить сервер)
        self.restart_btn = make_btn("restart_server", self.restart_server, help_key="help_restart_server")

        # Кнопка остановки других/старых серверов на портах разработки
        self.stop_old_btn = make_btn("stop_old", self.stop_old_servers, help_key="help_stop_old")

        # Кнопка остановки сервера и освобождения порта
        self.stop_btn = make_btn("stop_server", self.stop_server, pady=(0, 8), help_key="help_stop_server")

        section("СЕРВИС", "SERVICE")
        # Кнопка копирования содержимого консоли в буфер обмена
        self.copy_log_btn = make_btn("copy_log", self.copy_log, help_key="help_copy_log")

        # Кнопка сохранения лога в файл
        self.save_log_btn = make_btn("save_log", self.save_log, help_key="help_save_log")

        # Кнопка очистки окна консоли
        self.clear_log_btn = make_btn("clear_log", self.clear_log, help_key="help_clear_log")

        # Кнопка сброса сохранённых настроек лаунчера
        self.reset_settings_btn = make_btn("reset_settings", self.reset_settings, help_key="help_reset_settings")

        # Кнопка экспорта настроек
        self.export_settings_btn = make_btn("export_settings", self.export_settings_file, help_key="help_export_settings")

        # Кнопка импорта настроек
        self.import_settings_btn = make_btn("import_settings", self.import_settings_file, help_key="help_import_settings")

        # Кнопка открытия папки лаунчера
        self.open_launcher_folder_btn = make_btn("launcher_folder", self.open_launcher_folder, help_key="help_launcher_folder")

        # Кнопка открытия файла настроек
        self.open_settings_btn = make_btn("open_settings", self.open_settings_file, help_key="help_open_settings")

        # Кнопка копирования шаблона из kit в папку сайта
        self.copy_template_btn = make_btn("copy_template", self.copy_template_to_site, pady=(0, 0), help_key="help_copy_template")

        # Правая панель: настройки, статус и консоль
        main = ttk.Frame(content)
        main.pack(side="left", fill="both", expand=True)

        # Панель выбора папки сайта
        self.site_frame = ttk.LabelFrame(main, text=self.t("site"), padding=10)
        self.site_frame.pack(fill="x")
        self.folder_label = ttk.Label(self.site_frame, text=self.t("folder_label"))
        self.folder_label.grid(row=0, column=0, sticky="w")
        self.folder_combo = ttk.Combobox(self.site_frame, textvariable=self.folder_var, values=self.recent_folders, font=("Segoe UI", 10))
        self.folder_combo.grid(row=0, column=1, sticky="ew", padx=(8, 8), ipady=4)
        self.folder_combo.bind("<<ComboboxSelected>>", lambda _e: self.update_project_info())
        self.folder_combo.bind("<FocusOut>", lambda _e: self.update_project_info())
        self.folder_entry = self.folder_combo
        # Кнопки выбора/открытия папки сайта
        btns = tk.Frame(self.site_frame, bg=bg)
        btns.grid(row=0, column=2, rowspan=2, sticky="ne")
        row1 = tk.Frame(btns, bg=bg)
        row1.pack(anchor="e")
        self.choose_btn = RoundedButton(row1, text=self.t("choose_folder"), command=self.choose_folder,
                                        bg="#323840", fg=fg, hover="#3c444f", active="#2d333b",
                                        disabled_bg="#292d33", disabled_fg="#6b7280", radius=10, height=36, canvas_bg=bg)
        self.choose_btn.configure(width=170)
        self.choose_btn.pack(side="left")
        choose_help = RoundedButton(row1, text="?", command=lambda: self.show_message(self.t("choose_folder"), self.t("help_choose_folder")),
                                    bg="#3a4048", fg=fg, hover="#4a525c", active="#343b44",
                                    disabled_bg="#292d33", disabled_fg="#6b7280", radius=10, height=36, canvas_bg=bg)
        choose_help.configure(width=34)
        choose_help.pack(side="left", padx=(6, 0))
        row2 = tk.Frame(btns, bg=bg)
        row2.pack(anchor="e", pady=(8, 0))
        self.open_folder_btn = RoundedButton(row2, text=self.t("open_folder"), command=self.open_folder,
                                             bg="#323840", fg=fg, hover="#3c444f", active="#2d333b",
                                             disabled_bg="#292d33", disabled_fg="#6b7280", radius=10, height=36, canvas_bg=bg)
        self.open_folder_btn.configure(width=170)
        self.open_folder_btn.pack(side="left")
        open_help = RoundedButton(row2, text="?", command=lambda: self.show_message(self.t("open_folder"), self.t("help_open_folder")),
                                  bg="#3a4048", fg=fg, hover="#4a525c", active="#343b44",
                                  disabled_bg="#292d33", disabled_fg="#6b7280", radius=10, height=36, canvas_bg=bg)
        open_help.configure(width=34)
        open_help.pack(side="left", padx=(6, 0))
        self.site_frame.columnconfigure(1, weight=1)

        self.project_type_var = tk.StringVar(value=self.t("project_none"))
        self.project_type_label = ttk.Label(self.site_frame, textvariable=self.project_type_var)
        self.project_type_label.grid(row=1, column=1, sticky="w", padx=(8, 0), pady=(8, 0))

        # Пресеты папок (быстрый выбор)
        preset_row = tk.Frame(self.site_frame, bg=bg)
        preset_row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.preset_var = tk.StringVar(value="")
        self.preset_combo = ttk.Combobox(preset_row, textvariable=self.preset_var, values=self.presets, width=40)
        self.preset_combo.pack(side="left", fill="x", expand=True)
        self.preset_combo.bind("<<ComboboxSelected>>", lambda _e: self.apply_preset())
        self.save_preset_btn = RoundedButton(preset_row, text=self.t("save_preset"), command=self.save_preset,
                                             bg="#323840", fg=fg, hover="#3c444f", active="#2d333b",
                                             disabled_bg="#292d33", disabled_fg="#6b7280", radius=10, height=32, canvas_bg=bg)
        self.save_preset_btn.configure(width=150)
        self.save_preset_btn.pack(side="left", padx=(8, 0))
        preset_help = RoundedButton(preset_row, text="?", command=lambda: self.show_message(self.t("save_preset"), self.t("help_save_preset")),
                                    bg="#3a4048", fg=fg, hover="#4a525c", active="#343b44",
                                    disabled_bg="#292d33", disabled_fg="#6b7280", radius=10, height=32, canvas_bg=bg)
        preset_help.configure(width=34)
        preset_help.pack(side="left", padx=(6, 0))
        self.delete_preset_btn = RoundedButton(preset_row, text=self.t("delete_preset"), command=self.delete_preset,
                                             bg="#323840", fg=fg, hover="#3c444f", active="#2d333b",
                                             disabled_bg="#292d33", disabled_fg="#6b7280", radius=10, height=32, canvas_bg=bg)
        self.delete_preset_btn.configure(width=110)
        self.delete_preset_btn.pack(side="left", padx=(8, 0))
        preset_del_help = RoundedButton(preset_row, text="?", command=lambda: self.show_message(self.t("delete_preset"), self.m("Удаляет выбранный пресет из списка.", "Deletes selected preset from the list.")),
                                    bg="#3a4048", fg=fg, hover="#4a525c", active="#343b44",
                                    disabled_bg="#292d33", disabled_fg="#6b7280", radius=10, height=32, canvas_bg=bg)
        preset_del_help.configure(width=34)
        preset_del_help.pack(side="left", padx=(6, 0))

        # Панель параметров запуска сервера
        self.run_frame = ttk.LabelFrame(main, text=self.t("server"), padding=10)
        self.run_frame.pack(fill="x", pady=(10, 0))
        self.host_label = ttk.Label(self.run_frame, text=self.t("host"))
        self.host_label.grid(row=0, column=0, sticky="w")
        self.host_entry = ttk.Entry(self.run_frame, textvariable=self.host_var, width=18)
        self.host_entry.grid(row=0, column=1, sticky="w", padx=(8, 16))
        self.port_label = ttk.Label(self.run_frame, text=self.t("port"))
        self.port_label.grid(row=0, column=2, sticky="w")
        self.port_spin = ttk.Spinbox(
            self.run_frame, from_=1024, to=65535, width=8, textvariable=self.port_var
        )
        self.port_spin.grid(row=0, column=3, sticky="w", padx=(8, 16))
        # Переключатель автооткрытия браузера после запуска
        self.auto_open_check = ttk.Checkbutton(self.run_frame, text=self.t("auto_open"), variable=self.auto_open_var)
        self.auto_open_check.grid(row=0, column=4, sticky="w")
        # Переключатель автозапуска последнего проекта при старте
        self.auto_start_check = ttk.Checkbutton(self.run_frame, text=self.t("auto_start"), variable=self.auto_start_var)
        self.auto_start_check.grid(row=1, column=1, columnspan=4, sticky="w", pady=(8, 0))

        # Выбор менеджера пакетов (auto/npm/pnpm)
        self.pm_label = ttk.Label(self.run_frame, text=self.t("pm_label"))
        self.pm_label.grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.pm_combo = ttk.Combobox(self.run_frame, textvariable=self.pm_var, values=["auto", "npm", "pnpm"], width=10, state="readonly")
        self.pm_combo.grid(row=2, column=1, sticky="w", padx=(8, 16), pady=(8, 0))
        self.install_mode_label = ttk.Label(self.run_frame, text=self.t("install_mode_label"))
        self.install_mode_label.grid(row=2, column=2, sticky="w", pady=(8, 0))
        self.install_mode_combo = ttk.Combobox(self.run_frame, textvariable=self.install_mode_var, values=["install", "ci"], width=10, state="readonly")
        self.install_mode_combo.grid(row=2, column=3, sticky="w", padx=(8, 16), pady=(8, 0))

        # Строка состояния: индикатор работы и адрес сайта
        status = ttk.Frame(main)
        status.pack(fill="x", pady=(10, 0))
        self.indicator = tk.Label(status, text="●", fg="#6b7280", bg=bg, font=("Segoe UI", 12))
        self.indicator.pack(side="left")
        self.status_label = tk.Label(status, textvariable=self.status_var, bg=bg, fg=muted, font=("Segoe UI", 10, "bold"))
        self.status_label.pack(side="left", padx=(6, 12))
        ttk.Label(status, textvariable=self.url_var, foreground=accent).pack(side="left")

        self.env_label = ttk.Label(main, textvariable=self.env_var, foreground=muted)
        self.env_label.pack(anchor="w", pady=(4, 0))

        # Консоль: ход запуска и запросы браузера
        self.log_frame = ttk.LabelFrame(main, text=self.t("console"), padding=8)
        self.log_frame.pack(fill="both", expand=True, pady=(10, 0))
        self.log_view = ScrolledText(
            self.log_frame,
            height=12,
            wrap="word",
            font=("Consolas", 9),
            state="disabled",
            bg="#161a1f",
            fg="#d7dde5",
            insertbackground=fg,
            selectbackground="#3b4250",
            relief="flat",
            borderwidth=1,
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=border,
        )
        self.log_view.pack(fill="both", expand=True)



    # ---------- Настройки ----------

    def load_settings(self):
        """Читает последнюю папку и порт из settings.json."""
        try:
            data = json.loads(SETTINGS_FILE.read_text("utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def t(self, key):
        """Возвращает текст интерфейса для текущего языка."""
        return TEXTS.get(self.lang, TEXTS["ru"]).get(key, key)

    def m(self, ru, en):
        """Возвращает строку по текущему языку."""
        return en if self.lang == "en" else ru

    def toggle_lang(self):
        """Переключает язык интерфейса."""
        self.lang = "en" if self.lang == "ru" else "ru"
        self.apply_language()
        self.save_settings()

    def apply_language(self):
        """Применяет выбранный язык к интерфейсу."""
        self.root.title(self.t("app_title"))
        self.actions_frame.configure(text=self.t("actions"))
        self.version_label.configure(text=self.t("version"))
        self.site_frame.configure(text=self.t("site"))
        self.run_frame.configure(text=self.t("server"))
        self.log_frame.configure(text=self.t("console"))
        self.folder_label.configure(text=self.t("folder_label"))
        self.host_label.configure(text=self.t("host"))
        self.port_label.configure(text=self.t("port"))
        self.auto_open_check.configure(text=self.t("auto_open"))
        self.auto_start_check.configure(text=self.t("auto_start"))
        self.lang_btn.configure(text=self.t("lang_button"))
        if hasattr(self, "pm_label"):
            self.pm_label.configure(text=self.t("pm_label"))
        if hasattr(self, "install_mode_label"):
            self.install_mode_label.configure(text=self.t("install_mode_label"))
        if hasattr(self, "save_preset_btn"):
            self.save_preset_btn.configure(text=self.t("save_preset"))
        if hasattr(self, "delete_preset_btn"):
            self.delete_preset_btn.configure(text=self.t("delete_preset"))
        if hasattr(self, "choose_btn"):
            self.choose_btn.configure(text=self.t("choose_folder"))
        if hasattr(self, "open_folder_btn"):
            self.open_folder_btn.configure(text=self.t("open_folder"))
        for btn, key, _help_btn, _help_key in self._action_buttons:
            btn.configure(text=self.t(key))
        if self.install_running and hasattr(self, "install_deps_btn"):
            self.install_deps_btn.configure(text="Отменить установку" if self.lang == "ru" else "Cancel install")
        if self.build_running and hasattr(self, "build_btn"):
            self.build_btn.configure(text="Отменить сборку" if self.lang == "ru" else "Cancel build")
        for lbl, ru, en in getattr(self, "_section_labels", []):
            lbl.configure(text=ru if self.lang == "ru" else en)
        # Обновляем статус/тип проекта
        if self.mode or self.next_server.running or self.server.running:
            self.status_var.set(self.t("status_running"))
        else:
            if not self.status_var.get() or self.status_var.get() in (TEXTS["ru"]["status_stopped"], TEXTS["en"]["status_stopped"], TEXTS["ru"]["status_starting"], TEXTS["en"]["status_starting"]):
                self.status_var.set(self.t("status_stopped"))
        self.update_project_info()
        if not self.env_var.get() or "проверка" in self.env_var.get().lower() or "checking" in self.env_var.get().lower():
            self.env_var.set(self.t("env_checking"))

    def save_settings(self):
        """Сохраняет последнюю папку и порт рядом с программой."""
        data = {
            "folder": self.folder_var.get().strip(),
            "port": self.port_value(DEFAULT_PORT),
            "host": self.host_value(),
            "auto_open": bool(self.auto_open_var.get()),
            "auto_start": bool(self.auto_start_var.get()),
            "package_manager": self.pm_var.get().strip() or "auto",
            "install_mode": self.install_mode_var.get().strip() or "install",
            "presets": self.presets[:10],
            "recent_folders": self.recent_folders[:10],
            "geometry": self.root.geometry(),
            "lang": self.lang,
        }
        try:
            SETTINGS_FILE.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), "utf-8"
            )
        except OSError as exc:
            self.push_log("Не удалось сохранить настройки: %s" % exc)

    def remember_folder(self, folder):
        """Сохраняет папку в списке последних папок."""
        folder = str(folder).strip()
        if not folder:
            return
        self.recent_folders = [folder] + [p for p in self.recent_folders if p != folder]
        self.recent_folders = self.recent_folders[:10]
        if hasattr(self, "folder_combo"):
            self.folder_combo["values"] = self.recent_folders
        self.save_settings()

    def port_value(self, default=DEFAULT_PORT):
        """Возвращает корректный номер порта из поля ввода."""
        try:
            port = int(self.port_var.get())
        except ValueError:
            return default
        return port if 1 <= port <= 65535 else default

    def host_value(self):
        """Возвращает хост для запуска сервера."""
        host = self.host_var.get().strip()
        return host or DEFAULT_HOST

    # ---------- Действия ----------

    def show_message(self, title, text):
        """Показывает сообщение в тёмном окне под стиль лаунчера."""
        bg = "#1f2328"
        fg = "#e6edf3"
        win = tk.Toplevel(self.root)
        win.title(title)
        win.configure(bg=bg)
        win.transient(self.root)
        win.grab_set()
        win.resizable(False, False)

        body = tk.Frame(win, bg=bg, padx=16, pady=16)
        body.pack(fill="both", expand=True)
        msg = tk.Label(
            body, text=text, justify="left", anchor="w",
            bg=bg, fg=fg, font=("Segoe UI", 10), wraplength=620
        )
        msg.pack(fill="both", expand=True)

        # Кнопка закрытия окна сообщения
        btn = RoundedButton(body, text="ОК", command=win.destroy, bg="#323840", fg=fg,
                            hover="#3c444f", active="#2d333b", disabled_bg="#292d33",
                            disabled_fg="#6b7280", radius=10, height=36, canvas_bg=bg)
        btn.configure(width=120)
        btn.pack(pady=(14, 0))

        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_height()) // 2
        win.geometry("+%d+%d" % (max(x, 0), max(y, 0)))
        win.bind("<Escape>", lambda _e: win.destroy())
        win.bind("<Return>", lambda _e: win.destroy())
        win.focus_set()

    def show_confirm(self, title, text, ok_text="Продолжить"):
        """Показывает диалог подтверждения в стиле лаунчера."""
        bg = "#1f2328"
        fg = "#e6edf3"
        result = {"ok": False}
        win = tk.Toplevel(self.root)
        win.title(title)
        win.configure(bg=bg)
        win.transient(self.root)
        win.grab_set()
        win.resizable(False, False)

        body = tk.Frame(win, bg=bg, padx=16, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(body, text=text, justify="left", anchor="w",
                 bg=bg, fg=fg, font=("Segoe UI", 10), wraplength=700).pack(fill="both", expand=True)

        actions = tk.Frame(body, bg=bg)
        actions.pack(pady=(14, 0))
        def ok():
            result["ok"] = True
            win.destroy()
        btn_ok = RoundedButton(actions, text=ok_text, command=ok, bg="#2f7d4f", fg=fg,
                               hover="#38915c", active="#2a6f46", disabled_bg="#2a3a31",
                               disabled_fg="#6b7280", radius=10, height=36, canvas_bg=bg)
        btn_ok.configure(width=140)
        btn_ok.pack(side="left", padx=(0, 8))
        cancel_text = "Cancel" if self.lang == "en" else "Отмена"
        btn_cancel = RoundedButton(actions, text=cancel_text, command=win.destroy, bg="#323840", fg=fg,
                                   hover="#3c444f", active="#2d333b", disabled_bg="#292d33",
                                   disabled_fg="#6b7280", radius=10, height=36, canvas_bg=bg)
        btn_cancel.configure(width=120)
        btn_cancel.pack(side="left")

        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_height()) // 2
        win.geometry("+%d+%d" % (max(x, 0), max(y, 0)))
        win.bind("<Escape>", lambda _e: win.destroy())
        win.wait_window()
        return result["ok"]

    def show_help(self):
        """Показывает инструкцию: какую папку выбирать и как запускать сайт."""
        title = "Какую папку выбирать" if self.lang == "ru" else "Which folder to choose"
        self.show_message(title, instruction_text(self.lang))

    def choose_folder(self):
        """Открывает диалог выбора папки и подставляет путь."""
        current = self.folder_var.get().strip()
        initial = current if current and Path(current).is_dir() else str(Path.home())
        chosen = filedialog.askdirectory(
            title="Выберите папку с сайтом", initialdir=initial
        )
        if chosen:
            self.folder_var.set(chosen)
            self.push_log("Выбрана папка: %s" % chosen)
            self.remember_folder(chosen)
            self.update_project_info()
            if is_next_project(Path(chosen)):
                self.push_log("Это проект Next.js — запущу настоящий dev-сервер.")
                if self.port_value(DEFAULT_PORT) == DEFAULT_PORT:
                    self.port_var.set(str(NEXT_PORT))
            else:
                self.push_log("Проект Next.js не найден — отдам файлы как статический сайт.")

    def open_folder(self):
        """Открывает выбранную папку в проводнике Windows."""
        raw = self.folder_var.get().strip()
        if not raw or not Path(raw).is_dir():
            self.show_message(self.m("Папка не найдена", "Folder not found"), self.m("Сначала выберите существующую папку.", "Choose an existing folder first."))
            return
        os.startfile(raw)

    def open_terminal(self):
        """Открывает терминал в папке проекта."""
        raw = self.folder_var.get().strip()
        if not raw or not Path(raw).is_dir():
            self.show_message(self.m("Папка не найдена", "Folder not found"), self.m("Сначала выберите существующую папку.", "Choose an existing folder first."))
            return
        try:
            subprocess.Popen(["cmd.exe"], cwd=raw, creationflags=subprocess.CREATE_NEW_CONSOLE)
        except Exception as exc:
            self.show_message(self.m("Ошибка", "Error"), self.m("Не удалось открыть терминал: %s" % exc, "Could not open terminal: %s" % exc))

    def clear_next_cache(self):
        """Удаляет папку .next в выбранном проекте."""
        raw = self.folder_var.get().strip()
        if not raw or not Path(raw).is_dir():
            self.show_message(self.m("Папка не найдена", "Folder not found"), self.m("Сначала выберите папку проекта.", "Choose a project folder first."))
            return
        next_dir = Path(raw) / ".next"
        if not next_dir.exists():
            self.show_message(self.m(".next не найден", ".next not found"), self.m("Папка .next в выбранном проекте не найдена.", ".next folder was not found in the selected project."))
            return
        if not self.show_confirm(self.m("Очистить .next", "Clear .next"), self.m("Удалить папку .next?\n\n%s" % next_dir, "Delete .next folder?\n\n%s" % next_dir), ok_text=self.m("Удалить", "Delete")):
            return
        try:
            shutil.rmtree(next_dir)
            self.push_log(self.m("Папка .next удалена: %s" % next_dir, ".next folder deleted: %s" % next_dir))
        except Exception as exc:
            self.show_message(self.m("Ошибка", "Error"), self.m("Не удалось удалить .next: %s" % exc, "Could not delete .next: %s" % exc))

    def reset_settings(self):
        """Сбрасывает сохранённые настройки лаунчера."""
        self.folder_var.set("")
        self.port_var.set(str(DEFAULT_PORT))
        self.host_var.set(DEFAULT_HOST)
        self.auto_open_var.set(False)
        self.auto_start_var.set(False)
        self.pm_var.set("auto")
        self.recent_folders = []
        self.presets = []
        if hasattr(self, "folder_combo"):
            self.folder_combo["values"] = []
        if hasattr(self, "preset_combo"):
            self.preset_combo["values"] = []
            self.preset_var.set("")
        self.settings = {}
        self.update_project_info()
        try:
            if SETTINGS_FILE.exists():
                SETTINGS_FILE.unlink()
        except OSError as exc:
            self.show_message(self.m("Ошибка", "Error"), self.m("Не удалось удалить settings.json: %s" % exc, "Could not delete settings.json: %s" % exc))
            return
        self.push_log(self.m("Настройки сброшены.", "Settings reset."))

    def open_launcher_folder(self):
        """Открывает папку лаунчера в проводнике."""
        os.startfile(str(BASE_DIR))

    def open_settings_file(self):
        """Открывает файл настроек лаунчера."""
        if not SETTINGS_FILE.exists():
            self.save_settings()
        os.startfile(str(SETTINGS_FILE))

    def set_install_ui(self, running):
        """Обновляет UI во время установки зависимостей."""
        if hasattr(self, "install_deps_btn"):
            if running and getattr(self, 'copying_node_modules', False):
                self.install_deps_btn.configure(text=self.t("install_deps"))
            else:
                self.install_deps_btn.configure(text="Отменить установку" if running else self.t("install_deps"))
        if hasattr(self, "start_btn"):
            self.start_btn.configure(state="disabled" if running else "normal")
        if running:
            self.status_var.set("Установка зависимостей…" if self.lang == "ru" else "Installing dependencies…")
            if hasattr(self, "status_label"):
                self.status_label.configure(fg="#f59e0b")
            self.indicator.configure(fg="#f59e0b")
        elif not self.mode and not self.next_server.running:
            self.status_var.set(self.t("status_stopped"))
            if hasattr(self, "status_label"):
                self.status_label.configure(fg="#9aa4b2")
            self.indicator.configure(fg="#6b7280")

    def install_dependencies(self):
        """Устанавливает зависимости в выбранной папке проекта."""
        if self.install_running:
            self.cancel_install()
            return
        raw = self.folder_var.get().strip()
        if not raw or not Path(raw).is_dir():
            self.show_message(self.m("Папка не найдена", "Folder not found"), self.m("Сначала выберите папку проекта.", "Choose a project folder first."))
            return
        folder = Path(raw)
        if not (folder / "package.json").is_file():
            self.show_message(self.m("Нет package.json", "package.json not found"), self.m("В выбранной папке нет package.json.", "The selected folder does not contain package.json."))
            return

        node_dir = find_node_dir()
        if node_dir is None:
            self.show_message(self.m("Node.js не найден", "Node.js not found"), self.m("Не найден Node.js/npm для установки зависимостей.", "Node.js/npm was not found for dependency installation."))
            return

        # Выбор менеджера пакетов
        npm_cmd = node_dir / "npm.cmd"
        if not npm_cmd.is_file():
            npm_cmd = shutil.which("npm")
        pnpm_cmd = node_dir / "pnpm.cmd"
        if not pnpm_cmd.is_file():
            pnpm_cmd = shutil.which("pnpm")
        has_pnpm_lock = (folder / "pnpm-lock.yaml").is_file()
        pref = (self.pm_var.get() or "auto").lower()
        install_mode = (self.install_mode_var.get() or "install").lower()
        if install_mode not in ("install", "ci"):
            install_mode = "install"
        cmd_name = "npm"
        cmd = None
        def npm_args():
            return [str(npm_cmd), install_mode]
        def pnpm_args():
            # pnpm использует install; для ci-подобного режима оставляем install
            return [str(pnpm_cmd), "install"]
        if pref == "pnpm":
            if pnpm_cmd:
                cmd_name, cmd = "pnpm", pnpm_args()
            else:
                self.show_message(self.m("pnpm не найден", "pnpm not found"), self.m("Выбран pnpm, но pnpm не найден.", "pnpm selected but not found."))
                return
        elif pref == "npm":
            if npm_cmd:
                cmd_name, cmd = "npm", npm_args()
            else:
                self.show_message(self.m("npm не найден", "npm not found"), self.m("Выбран npm, но npm не найден.", "npm selected but not found."))
                return
        else:
            if has_pnpm_lock and pnpm_cmd:
                cmd_name, cmd = "pnpm", pnpm_args()
            elif npm_cmd:
                cmd_name, cmd = "npm", npm_args()
                if has_pnpm_lock and not pnpm_cmd:
                    warn = self.m("Найден pnpm-lock.yaml, но pnpm не найден. Будет использован npm.", "pnpm-lock.yaml found but pnpm is not installed. npm will be used.")
                    self.push_log(self.m("Внимание: " + warn, "Warning: " + warn))
            elif pnpm_cmd:
                cmd_name, cmd = "pnpm", pnpm_args()
            else:
                self.show_message(self.m("npm/pnpm не найден", "npm/pnpm not found"), self.m("Не найден npm.cmd/pnpm.cmd для установки зависимостей.", "npm.cmd/pnpm.cmd was not found for dependency installation."))
                return
        self.push_log(self.m("Менеджер пакетов: %s (режим: %s)" % (cmd_name, install_mode), "Package manager: %s (mode: %s)" % (cmd_name, install_mode)))

        cmd_text = " ".join(cmd[1:]) if isinstance(cmd, list) else "install"
        text = (
            self.m("В папке:\n%s\n\nБудет выполнена команда:\n%s %s\n\nЭто может занять время и требует интернет. Процесс можно отменить кнопкой.",
                  "Folder:\n%s\n\nCommand to run:\n%s %s\n\nThis may take time and requires internet. You can cancel the process.") 
        ) % (folder, cmd_name, cmd_text)
        if has_pnpm_lock and not pnpm_cmd:
            text += self.m("\n\nВнимание: найден pnpm-lock.yaml, но pnpm не найден; будет использован npm.",
                           "\n\nWarning: pnpm-lock.yaml was found but pnpm is not installed; npm will be used.")
        if not self.show_confirm(self.m("Установка зависимостей", "Install dependencies"), text):
            return

        self.install_running = True
        self.set_install_ui(True)
        self.push_log(self.m("Запуск установки зависимостей: %s %s" % (cmd_name, cmd_text), "Starting dependency installation: %s %s" % (cmd_name, cmd_text)))
        self.push_log(self.m("Папка: %s" % folder, "Folder: %s" % folder))

        def worker():
            code = None
            try:
                env = os.environ.copy()
                env["PATH"] = str(node_dir) + os.pathsep + env.get("PATH", "")
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(folder),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=env,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                self.install_process = proc
                for line in proc.stdout:
                    text_line = line.rstrip()
                    if text_line:
                        self.push_log("%s: %s" % (cmd_name, text_line))
                code = proc.wait()
                if self.install_running:
                    self.push_log(self.m("%s install завершён (код %s)." % (cmd_name, code), "%s install finished (code %s)." % (cmd_name, code)))
            except Exception as exc:
                self.push_log(self.m("Ошибка %s install: %s" % (cmd_name, exc), "%s install error: %s" % (cmd_name, exc)))
            finally:
                def done():
                    was_running = self.install_running
                    self.install_running = False
                    self.install_process = None
                    self.set_install_ui(False)
                    if was_running and code == 0:
                        self.push_log(self.m("Зависимости установлены. Можно запускать сервер.", "Dependencies installed. You can start the server."))
                self.root.after(0, done)

        threading.Thread(target=worker, name="deps-install", daemon=True).start()

    def delete_node_modules(self):
        """Удаляет папку node_modules в выбранном проекте."""
        raw = self.folder_var.get().strip()
        if not raw or not Path(raw).is_dir():
            self.show_message(self.m("Папка не найдена", "Folder not found"), self.m("Сначала выберите папку проекта.", "Choose a project folder first."))
            return
        target = Path(raw) / "node_modules"
        if not target.exists():
            self.show_message(self.m("Не найдено", "Not found"), self.m("Папка node_modules не найдена в проекте.", "node_modules folder was not found in the project."))
            return
        if not self.show_confirm(self.m("Удалить node_modules?", "Delete node_modules?"), self.m("Удалить папку:\n%s\n\nЭто действие необратимо.", "Delete folder:\n%s\n\nThis cannot be undone.") % target, ok_text=self.m("Удалить", "Delete")):
            return
        self.push_log(self.m("Удаление node_modules: %s" % target, "Deleting node_modules: %s" % target))
        try:
            shutil.rmtree(target)
            self.push_log(self.m("node_modules удалены.", "node_modules deleted."))
        except Exception as exc:
            self.show_message(self.m("Ошибка", "Error"), self.m("Не удалось удалить node_modules: %s" % exc, "Could not delete node_modules: %s" % exc))

    def copy_node_modules(self):
        """Копирует готовую папку node_modules в выбранный проект."""
        if self.install_running or self.build_running:
            self.show_message(self.m("Занято", "Busy"), self.m("Дождитесь завершения текущей операции.", "Wait for the current operation to finish."))
            return
        raw = self.folder_var.get().strip()
        if not raw or not Path(raw).is_dir():
            self.show_message(self.m("Папка не найдена", "Folder not found"), self.m("Сначала выберите папку проекта.", "Choose a project folder first."))
            return
        target_project = Path(raw)
        source = filedialog.askdirectory(title=self.m("Выберите источник node_modules (или папку, где есть node_modules)", "Select node_modules source (or folder containing node_modules)"))
        if not source:
            return
        src = Path(source)
        if src.name.lower() == "node_modules" and src.is_dir():
            src_nm = src
        elif (src / "node_modules").is_dir():
            src_nm = src / "node_modules"
        else:
            self.show_message(self.m("node_modules не найдены", "node_modules not found"), self.m("В выбранной папке нет node_modules.", "No node_modules folder found in selected source."))
            return
        dst_nm = target_project / "node_modules"
        if dst_nm.exists():
            if not self.show_confirm(self.m("Заменить node_modules?", "Replace node_modules?"), self.m("В проекте уже есть node_modules:\n%s\n\nЗаменить их копией из:\n%s" % (dst_nm, src_nm), "Project already has node_modules:\n%s\n\nReplace with copy from:\n%s" % (dst_nm, src_nm)), ok_text=self.m("Заменить", "Replace")):
                return
        else:
            if not self.show_confirm(self.m("Копировать node_modules?", "Copy node_modules?"), self.m("Скопировать:\n%s\n\nВ:\n%s" % (src_nm, dst_nm), "Copy:\n%s\n\nTo:\n%s" % (src_nm, dst_nm))):
                return

        self.install_running = True
        self.copying_node_modules = True
        self.set_install_ui(True)
        self.status_var.set(self.m("Копирование node_modules…", "Copying node_modules…"))
        self.push_log(self.m("Копирование node_modules: %s -> %s" % (src_nm, dst_nm), "Copying node_modules: %s -> %s" % (src_nm, dst_nm)))

        def worker():
            err = None
            try:
                if dst_nm.exists():
                    shutil.rmtree(dst_nm)
                shutil.copytree(src_nm, dst_nm)
            except Exception as exc:
                err = exc
            def done():
                self.install_running = False
                self.copying_node_modules = False
                self.set_install_ui(False)
                if err:
                    self.push_log(self.m("Ошибка копирования node_modules: %s" % err, "node_modules copy error: %s" % err))
                    self.show_message(self.m("Ошибка", "Error"), str(err))
                else:
                    self.push_log(self.m("node_modules скопированы.", "node_modules copied."))
            self.root.after(0, done)

        threading.Thread(target=worker, name="copy-node-modules", daemon=True).start()

    def cancel_install(self):
        """Отменяет установку зависимостей."""
        if getattr(self, 'copying_node_modules', False):
            self.show_message(self.m("Копирование", "Copying"), self.m("Идёт копирование node_modules. Дождитесь завершения.", "node_modules copy is in progress. Please wait."))
            return
        proc = self.install_process
        if not proc or proc.poll() is not None:
            self.install_running = False
            self.set_install_ui(False)
            return
        self.push_log(self.m("Отмена установки зависимостей…", "Cancelling dependency installation…"))
        self.install_running = False
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as exc:
            self.push_log(self.m("Не удалось отменить установку: %s" % exc, "Could not cancel installation: %s" % exc))
        self.set_install_ui(False)

    def set_build_ui(self, running):
        """Обновляет UI во время сборки проекта."""
        if hasattr(self, "build_btn"):
            self.build_btn.configure(text=(self.m("Отменить сборку", "Cancel build") if running else self.t("build_project")))
        if running:
            self.status_var.set(self.m("Сборка проекта…", "Building project…"))
            if hasattr(self, "status_label"):
                self.status_label.configure(fg="#f59e0b")
            self.indicator.configure(fg="#f59e0b")
        elif not self.install_running and not self.mode and not self.next_server.running:
            self.status_var.set(self.t("status_stopped"))
            if hasattr(self, "status_label"):
                self.status_label.configure(fg="#9aa4b2")
            self.indicator.configure(fg="#6b7280")

    def cancel_build(self):
        """Отменяет сборку проекта."""
        proc = self.build_process
        if not proc or proc.poll() is not None:
            self.build_running = False
            self.set_build_ui(False)
            return
        self.push_log(self.m("Отмена сборки…", "Cancelling build…"))
        self.build_running = False
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as exc:
            self.push_log(self.m("Не удалось отменить сборку: %s" % exc, "Could not cancel build: %s" % exc))
        self.set_build_ui(False)

    def build_project(self):
        """Собирает Next.js проект (npm/pnpm run build)."""
        if self.build_running:
            self.cancel_build()
            return
        if self.install_running:
            self.show_message(self.m("Занято", "Busy"), self.m("Сейчас выполняется установка зависимостей.", "Dependency installation is in progress."))
            return
        raw = self.folder_var.get().strip()
        if not raw or not Path(raw).is_dir():
            self.show_message(self.m("Папка не найдена", "Folder not found"), self.m("Сначала выберите папку проекта.", "Choose a project folder first."))
            return
        folder = Path(raw)
        pkg = folder / "package.json"
        if not pkg.is_file():
            self.show_message(self.m("Нет package.json", "package.json not found"), self.m("В выбранной папке нет package.json.", "The selected folder does not contain package.json."))
            return
        node_dir = find_node_dir()
        if node_dir is None:
            self.show_message(self.m("Node.js не найден", "Node.js not found"), self.m("Не найден Node.js/npm.", "Node.js/npm was not found."))
            return
        npm_cmd = node_dir / "npm.cmd"
        if not npm_cmd.is_file():
            npm_cmd = shutil.which("npm")
        pnpm_cmd = node_dir / "pnpm.cmd"
        if not pnpm_cmd.is_file():
            pnpm_cmd = shutil.which("pnpm")
        pref = (self.pm_var.get() or "auto").lower()
        has_pnpm_lock = (folder / "pnpm-lock.yaml").is_file()
        if pref == "pnpm" and pnpm_cmd:
            cmd_name, cmd = "pnpm", [str(pnpm_cmd), "run", "build"]
        elif pref == "npm" and npm_cmd:
            cmd_name, cmd = "npm", [str(npm_cmd), "run", "build"]
        elif has_pnpm_lock and pnpm_cmd:
            cmd_name, cmd = "pnpm", [str(pnpm_cmd), "run", "build"]
        elif npm_cmd:
            cmd_name, cmd = "npm", [str(npm_cmd), "run", "build"]
        elif pnpm_cmd:
            cmd_name, cmd = "pnpm", [str(pnpm_cmd), "run", "build"]
        else:
            self.show_message(self.m("npm/pnpm не найден", "npm/pnpm not found"), self.m("Не найден npm/pnpm.", "npm/pnpm not found."))
            return
        if not self.show_confirm(self.m("Сборка проекта", "Build project"), self.m("Выполнить команду:\n%s run build\n\nПапка:\n%s" % (cmd_name, folder), "Run command:\n%s run build\n\nFolder:\n%s" % (cmd_name, folder))):
            return
        self.build_running = True
        self.set_build_ui(True)
        self.push_log(self.m("Запуск сборки: %s run build" % cmd_name, "Build started: %s run build" % cmd_name))

        def worker():
            code = None
            try:
                env = os.environ.copy()
                env["PATH"] = str(node_dir) + os.pathsep + env.get("PATH", "")
                proc = subprocess.Popen(cmd, cwd=str(folder), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, encoding="utf-8", errors="replace", env=env,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self.build_process = proc
                for line in proc.stdout:
                    t = line.rstrip()
                    if t:
                        self.push_log("build: " + t)
                code = proc.wait()
                if self.build_running:
                    self.push_log(self.m("Сборка завершена (код %s)." % code, "Build finished (code %s)." % code))
            except Exception as exc:
                self.push_log(self.m("Ошибка сборки: %s" % exc, "Build error: %s" % exc))
            finally:
                def done():
                    was_running = self.build_running
                    self.build_running = False
                    self.build_process = None
                    self.set_build_ui(False)
                    if was_running and code == 0:
                        self.open_build_folder(folder)
                self.root.after(0, done)
        threading.Thread(target=worker, name="project-build", daemon=True).start()

    def open_build_folder(self, folder):
        """Открывает папку сборки после успешной сборки."""
        for name in (".next", "out", "dist", "build"):
            p = folder / name
            if p.is_dir():
                self.push_log(self.m("Папка сборки: %s" % p, "Build folder: %s" % p))
                try:
                    os.startfile(str(p))
                except Exception:
                    pass
                return
        self.push_log(self.m("Папка сборки не найдена (проверялись .next/out/dist/build).", "Build folder not found (checked .next/out/dist/build)."))

    def open_build_folder_manual(self):
        """Открывает папку сборки выбранного проекта."""
        raw = self.folder_var.get().strip()
        if not raw or not Path(raw).is_dir():
            self.show_message(self.m("Папка не найдена", "Folder not found"), self.m("Сначала выберите папку проекта.", "Choose a project folder first."))
            return
        for name in (".next", "out", "dist", "build"):
            p = Path(raw) / name
            if p.is_dir():
                os.startfile(str(p))
                return
        self.show_message(self.m("Не найдено", "Not found"), self.m("Папка сборки не найдена (.next/out/dist/build).", "Build folder not found (.next/out/dist/build)."))

    def copy_template_to_site(self):        threading.Thread(target=worker, name="project-build", daemon=True).start()

    def copy_template_to_site(self):
        """Копирует шаблон из kit в выбранную папку сайта."""
        kit_dir = BASE_DIR / "kit"
        templates = {
            "Next.js (как этот проект)": kit_dir / "nextjs-template",
            "Статический HTML": kit_dir / "static-template",
        }

        # Выбор шаблона
        bg = "#1f2328"
        fg = "#e6edf3"
        choice = {"value": None}
        win = tk.Toplevel(self.root)
        win.title(self.m("Выбор шаблона", "Choose template"))
        win.configure(bg=bg)
        win.transient(self.root)
        win.grab_set()
        win.resizable(False, False)
        body = tk.Frame(win, bg=bg, padx=16, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(body, text=self.m("Какой шаблон скопировать в папку сайта?", "Which template to copy to the site folder?"), justify="left",
                 bg=bg, fg=fg, font=("Segoe UI", 10)).pack(anchor="w")
        def pick(name):
            choice["value"] = name
            win.destroy()
        for name in templates:
            btn = RoundedButton(body, text=name, command=lambda n=name: pick(n), bg="#323840", fg=fg,
                                hover="#3c444f", active="#2d333b", disabled_bg="#292d33",
                                disabled_fg="#6b7280", radius=10, height=36, canvas_bg=bg)
            btn.configure(width=280)
            btn.pack(pady=(10, 0))
        cancel = RoundedButton(body, text="Отмена", command=win.destroy, bg="#323840", fg=fg,
                               hover="#3c444f", active="#2d333b", disabled_bg="#292d33",
                               disabled_fg="#6b7280", radius=10, height=36, canvas_bg=bg)
        cancel.configure(width=120)
        cancel.pack(pady=(10, 0))
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_height()) // 2
        win.geometry("+%d+%d" % (max(x, 0), max(y, 0)))
        win.wait_window()
        if not choice["value"]:
            return

        template_name = choice["value"]
        template_dir = templates[template_name]
        if not template_dir.is_dir():
            self.show_message("Шаблон не найден", "Нет папки шаблона:\n%s" % template_dir)
            return

        # Куда копировать
        initial = self.folder_var.get().strip() or str(BASE_DIR)
        target = filedialog.askdirectory(title="Выберите папку сайта (куда копировать шаблон)", initialdir=initial)
        if not target:
            return
        target_dir = Path(target)

        # Список файлов для показа
        rels = []
        for p in sorted(template_dir.rglob("*")):
            if p.is_file():
                rels.append(p.relative_to(template_dir))
        preview = "\n".join(" - %s" % r for r in rels[:40])
        if len(rels) > 40:
            preview += "\n - ..."

        text = (
            "Шаблон: %s\nИсточник: %s\nКуда: %s\n\n"
            "Будут скопированы файлы:\n%s\n\n"
            "Существующие файлы с теми же именами НЕ перезаписываются."
        ) % (template_name, template_dir, target_dir, preview)

        if not self.show_confirm("Копирование шаблона", text, ok_text="Копировать"):
            return

        copied = 0
        skipped = 0
        for rel in rels:
            src = template_dir / rel
            dst = target_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists():
                skipped += 1
                continue
            shutil.copy2(src, dst)
            copied += 1

        self.push_log("Шаблон скопирован: %s -> %s (скопировано: %d, пропущено: %d)" % (template_name, target_dir, copied, skipped))
        self.show_message("Готово", "Скопировано файлов: %d\nПропущено (уже есть): %d\n\nПапка: %s" % (copied, skipped, target_dir))

    def check_environment(self):
        """Проверяет наличие Node.js и показывает версию."""
        node_dir = find_node_dir()
        if node_dir is None:
            self.env_var.set("Окружение: Node.js не найден" if self.lang == "ru" else "Environment: Node.js not found")
            self.push_log("Node.js не найден (ни portable node\\, ни PATH).")
            return
        node_exe = node_dir / "node.exe"
        version = ""
        try:
            result = subprocess.run(
                [str(node_exe), "-v"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            version = (result.stdout or result.stderr or "").strip()
        except Exception:
            version = ""
        text = "Node.js: %s" % (version or "найден")
        self.env_var.set(("Окружение: %s" % text) if self.lang == "ru" else ("Environment: %s" % text))
        self.push_log("Окружение: %s (%s)" % (text, node_dir))

    def check_port_and_env(self):
        """Проверяет окружение и выбранный порт."""
        self.check_environment()
        port = self.port_value()
        free = self.server.port_is_free(port)
        if free:
            msg = ("Порт %d свободен." % port) if self.lang == "ru" else ("Port %d is free." % port)
        else:
            next_port = self.server.pick_port(port + 1)
            suggestion = (" Следующий свободный: %d." % next_port) if next_port else ""
            msg = (("Порт %d занят.%s" % (port, suggestion)) if self.lang == "ru" else ("Port %d is busy.%s" % (port, suggestion)))
        self.push_log(msg)
        self.show_message("Проверка" if self.lang == "ru" else "Check", "%s\n%s" % (self.env_var.get(), msg))

    def use_next_free_port(self):
        """Подставляет следующий свободный порт."""
        port = self.port_value()
        next_port = self.server.pick_port(port)
        if next_port == 0:
            next_port = self.server.pick_port(port + 1)
        if next_port:
            self.port_var.set(str(next_port))
            self.push_log(self.m("Выбран свободный порт: %d" % next_port, "Selected free port: %d" % next_port))
        else:
            self.show_message(self.m("Порт не найден", "Port not found"), self.m("Не удалось подобрать свободный порт.", "Could not find a free port."))

    def diagnostics(self):
        """Показывает диагностику окружения и проекта."""
        lines = []
        node_dir = find_node_dir()
        lines.append(("Node dir: %s" % node_dir) if node_dir else "Node dir: not found")
        def ver(cmd):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                return (r.stdout or r.stderr or "").strip().splitlines()[0][:120]
            except Exception:
                return "n/a"
        if node_dir:
            lines.append("node: %s" % ver([str(node_dir / "node.exe"), "-v"]))
            npm = node_dir / "npm.cmd"
            pnpm = node_dir / "pnpm.cmd"
            lines.append("npm: %s" % (ver([str(npm), "-v"]) if npm.exists() or shutil.which("npm") else "not found"))
            lines.append("pnpm: %s" % (ver([str(pnpm), "-v"]) if pnpm.exists() or shutil.which("pnpm") else "not found"))
        else:
            lines.append("node/npm/pnpm: not found")
        raw = self.folder_var.get().strip()
        folder = Path(raw) if raw else None
        lines.append("folder: %s" % (folder if folder else "-"))
        if folder and folder.is_dir():
            pkg = folder / "package.json"
            lines.append("package.json: %s" % pkg.exists())
            lines.append("node_modules: %s" % (folder / "node_modules").exists())
            lines.append("next bin: %s" % (folder / "node_modules" / "next" / "dist" / "bin" / "next").exists())
            lines.append("pnpm-lock.yaml: %s" % (folder / "pnpm-lock.yaml").exists())
            lines.append("package-lock.json: %s" % (folder / "package-lock.json").exists())
        port = self.port_value()
        lines.append("port %d free: %s" % (port, self.server.port_is_free(port)))
        lines.append("package manager setting: %s" % (self.pm_var.get() or "auto"))
        text = "\n".join(lines)
        self.push_log("[diagnostics]\n" + text)
        self.show_message(self.t("diagnostics"), text)

    def update_project_info(self):
        """Показывает тип выбранного проекта."""
        raw = self.folder_var.get().strip()
        if not raw:
            self.project_type_var.set(self.t("project_none"))
            return
        folder = Path(raw)
        if not folder.is_dir():
            self.project_type_var.set(self.t("project_missing"))
            return
        if is_next_project(folder):
            next_bin = folder / "node_modules" / "next" / "dist" / "bin" / "next"
            if next_bin.is_file():
                self.project_type_var.set(self.t("project_next"))
            else:
                extra = " (нет node_modules — нажмите «Установить зависимости»)" if self.lang == "ru" else " (node_modules missing — click Install dependencies)"
                self.project_type_var.set(self.t("project_next") + extra)
        elif find_start_page(folder):
            self.project_type_var.set(self.t("project_html"))
        else:
            self.project_type_var.set(self.t("project_static"))

    def start_server(self, open_browser=None):
        """Проверяет папку и запускает нужный режим: Next.js или статические файлы."""
        if self.install_running:
            self.show_message(self.m("Идёт установка", "Installation in progress"), self.m("Дождитесь завершения установки зависимостей перед запуском сервера.", "Wait for dependency installation to finish before starting the server."))
            return
        if self.build_running:
            self.show_message(self.m("Идёт сборка", "Build in progress"), self.m("Дождитесь завершения сборки перед запуском сервера.", "Wait for build to finish before starting the server."))
            return
        if self.mode:
            self.push_log(self.m("Сервер уже запущен.", "Server is already running."))
            return

        raw = self.folder_var.get().strip()
        if not raw:
            self.show_message(self.m("Папка не выбрана", "Folder not selected"), self.m("Сначала выберите папку с сайтом.", "Choose a site folder first."))
            return

        folder = Path(raw)
        if not folder.is_dir():
            self.show_message(self.m("Папка не найдена", "Folder not found"), self.m("Такой папки нет:\n%s" % folder, "Folder does not exist:\n%s" % folder))
            self.push_log(self.m("Ошибка: папка не найдена — %s" % folder, "Error: folder not found — %s" % folder))
            return

        self.remember_folder(str(folder))
        self.update_project_info()
        should_open = self.auto_open_var.get() if open_browser is None else open_browser
        if is_next_project(folder):
            self.start_next(folder, should_open)
        else:
            self.start_static(folder, should_open)

    def start_next(self, folder, open_browser):
        """Запускает настоящий dev-сервер Next.js и ждёт появления адреса."""
        next_bin = folder / "node_modules" / "next" / "dist" / "bin" / "next"
        if not next_bin.is_file():
            self.show_message(
                self.m("Нет зависимостей", "Dependencies missing"),
                self.m("В папке проекта не найден Next.js (node_modules).\n\nСначала нажмите «Установить зависимости», затем запускайте сервер.",
                      "Next.js (node_modules) was not found in the project folder.\n\nClick “Install dependencies” first, then start the server.")
            )
            self.push_log(self.m("Запуск отменён: не найден node_modules/next. Нужна установка зависимостей.",
                                 "Start cancelled: node_modules/next not found. Install dependencies first."))
            return

        # Проверка скрипта dev (подсказка в лог)
        try:
            pkg = json.loads((folder / "package.json").read_text("utf-8"))
            scripts = (pkg.get("scripts") or {}) if isinstance(pkg, dict) else {}
            if isinstance(scripts, dict) and "dev" not in scripts:
                self.push_log(self.m("Предупреждение: в package.json нет scripts.dev (запуск всё равно попробую через next dev).", "Warning: package.json has no scripts.dev (will still try next dev)."))
        except Exception:
            pass

        preferred = self.port_value(NEXT_PORT)
        host = self.host_value()
        port = self.server.pick_port(preferred)
        if port == 0:
            self.push_log("Свободных портов рядом не нашлось — попробую порт автоматически.")
            port = preferred
        elif port != preferred:
            self.push_log("Порт %d занят, использую %d." % (preferred, port))
        self.port_var.set(str(port))
        self.mode = "next"
        self.next_open_browser = open_browser
        self.status_var.set(self.t("status_starting"))
        self.indicator.configure(fg="#f59e0b")
        self.set_starting()
        self.push_log("Найден проект Next.js — запускаю next dev на %s:%d." % (host, port))
        self.push_log("Первая компиляция может занять 10–30 секунд, ждите адрес в консоли.")
        try:
            self.next_gen += 1
            gen = self.next_gen
            self.next_server.on_ready = lambda url, g=gen: self.events.put(("ready", url, g))
            self.next_server.on_exit = lambda code, g=gen: self.events.put(("exit", code, g))
            self.next_server.start(folder, port, host)
        except Exception as exc:
            self.mode = ""
            self.set_running(False)
            self.show_message("Не удалось запустить", str(exc))
            self.push_log("Ошибка запуска: %s" % exc)

    def start_static(self, folder, open_browser):
        """Поднимает встроенный HTTP-сервер для папки со статическими файлами."""
        url = ""
        try:
            start_page = find_start_page(folder)
            if start_page is None:
                self.push_log("В папке нет index.html — браузер покажет список файлов.")
            elif start_page != "index.html":
                self.push_log("index.html нет, открываю %s." % start_page)

            preferred = self.port_value()
            host = self.host_value()
            port = self.server.pick_port(preferred)
            if port == 0:
                self.push_log("Свободных портов рядом не нашлось — выберу порт автоматически.")
            elif port != preferred:
                self.push_log("Порт %d занят, использую %d." % (preferred, port))

            actual = self.server.start(folder, port, host)
            self.mode = "static"
            self.port_var.set(str(actual))
            browser_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
            base = "http://%s:%d/" % (browser_host, actual)
            url = base + quote(start_page) if start_page else base
            self.start_url = url
            self.url_var.set(url)
            self.set_running(True)
            self.push_log(self.m("Сервер запущен: %s" % url, "Server started: %s" % url))
            self.push_log(self.m("Папка: %s" % folder, "Folder: %s" % folder))
            if host == "0.0.0.0":
                lan_ip = get_lan_ip()
                lan_url = "http://%s:%d/" % (lan_ip, actual)
                self.push_log("Доступ по сети включён (0.0.0.0). LAN URL: %s" % lan_url)
            self.save_settings()
        except Exception as exc:
            self.mode = ""
            self.set_running(False)
            self.show_message("Не удалось запустить", str(exc))
            self.push_log("Ошибка запуска: %s" % exc)
            return
        if open_browser and url:
            webbrowser.open(url)

    def stop_server(self):
        """Останавливает сервер любого режима и освобождает порт."""
        if self.mode == "next":
            self.push_log("Останавливаю Next.js…")
            self.mode = ""
            self.next_server.stop()
            self.start_url = ""
            self.url_var.set("")
            self.set_running(False)
            self.push_log("Сервер остановлен, порт освобождён.")
            return
        if not self.server.running:
            self.push_log("Сервер уже остановлен.")
            return
        self.push_log("Останавливаю сервер…")
        self.server.stop()
        self.mode = ""
        self.start_url = ""
        self.url_var.set("")
        self.set_running(False)
        self.push_log("Сервер остановлен, порт освобождён.")

    def restart_server(self):
        """Перезапускает сервер (обновляет сервер) без автоматического открытия браузера."""
        if self.mode or self.server.running or self.next_server.running:
            self.push_log("Обновляю сервер: перезапуск…")
            self.stop_server()
            self.status_var.set(self.t("status_restarting"))
            self.indicator.configure(fg="#f59e0b")
        else:
            self.push_log("Сервер не запущен — запускаю…")
        self.start_server(open_browser=False)

    def stop_old_servers(self):
        """Останавливает другие процессы, слушающие порты разработки (старые/лишние серверы)."""
        # Диапазоны портов, которые использует эта программа (Next.js и статический режим)
        ports = set(range(NEXT_PORT, NEXT_PORT + PORT_TRIES)) | set(range(DEFAULT_PORT, DEFAULT_PORT + PORT_TRIES))
        try:
            preferred = self.port_value(DEFAULT_PORT)
            ports.add(preferred)
        except Exception:
            pass
        try:
            preferred_next = self.port_value(NEXT_PORT)
            ports.add(preferred_next)
        except Exception:
            pass

        current_pid = None
        try:
            if self.next_server and self.next_server.process and self.next_server.process.poll() is None:
                current_pid = self.next_server.process.pid
        except Exception:
            current_pid = None

        pids = set()
        try:
            out = subprocess.check_output(
                ["netstat", "-ano", "-p", "TCP"],
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            for line in out.splitlines():
                if "LISTENING" not in line:
                    continue
                parts = line.split()
                if len(parts) < 5:
                    continue
                local = parts[1]
                pid_str = parts[-1]
                # local вида 0.0.0.0:3000, [::]:3000, 127.0.0.1:3000
                try:
                    port = int(local.rsplit(":", 1)[-1])
                    pid = int(pid_str)
                except ValueError:
                    continue
                if port in ports and pid > 0 and pid != os.getpid() and pid != current_pid:
                    pids.add(pid)
        except Exception as exc:
            self.push_log("Не удалось получить список портов: %s" % exc)
            return

        if not pids:
            self.push_log("Старых серверов на портах разработки не найдено.")
            return

        stopped = 0
        for pid in sorted(pids):
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    capture_output=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                stopped += 1
                self.push_log("Остановлен процесс PID %d (старый сервер)." % pid)
            except Exception as exc:
                self.push_log("Не удалось остановить PID %d: %s" % (pid, exc))
        self.push_log("Готово: остановлено процессов — %d." % stopped)

    def on_next_ready(self, url, gen=None):
        """Next.js собрался: показываем адрес и открываем браузер."""
        if gen is not None and gen != self.next_gen:
            return
        if self.mode != "next":
            return
        self.start_url = url
        self.url_var.set(url)
        self.set_running(True)
        self.push_log("Сайт готов: %s" % url)
        if self.host_value() == "0.0.0.0":
            port = self.next_server.port or self.port_value(NEXT_PORT)
            self.push_log("LAN URL: http://%s:%d/" % (get_lan_ip(), port))
        if self.next_open_browser:
            self.next_open_browser = False
            webbrowser.open(url)

    def on_next_exit(self, code, gen=None):
        """Процесс Next.js завершился сам — возвращаем интерфейс в исходное состояние."""
        if gen is not None and gen != self.next_gen:
            return
        if self.mode != "next":
            return
        self.mode = ""
        self.start_url = ""
        self.url_var.set("")
        self.set_running(False)
        self.push_log("Dev-сервер Next.js остановился (код %s)." % code)

    def open_browser(self):
        """Открывает адрес работающего сервера в браузере."""
        if not self.mode:
            self.show_message("Сервер не запущен", "Сначала нажмите «Запустить сервер».")
            return
        if not self.start_url:
            self.show_message(
                "Сайт ещё запускается",
                "Next.js компилируется. Адрес появится в консоли через несколько секунд.",
            )
            return
        self.push_log("Открываю в браузере: %s" % self.start_url)
        webbrowser.open(self.start_url)

    def set_starting(self):
        """Блокирует настройки, пока Next.js запускается, но оставляет «Остановить» и «Обновить сервер»."""
        for widget in (self.start_btn, self.choose_btn, self.folder_entry, self.port_spin, self.host_entry):
            widget.configure(state="disabled")
        self.open_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.restart_btn.configure(state="normal")
        self.status_var.set(self.t("status_starting"))
        if hasattr(self, "status_label"):
            self.status_label.configure(fg="#f59e0b")

    def set_running(self, running):
        """Переключает доступность кнопок и цвет индикатора."""
        state = "disabled" if running else "normal"
        self.start_btn.configure(state=state)
        self.choose_btn.configure(state=state)
        self.folder_entry.configure(state=state)
        self.port_spin.configure(state=state)
        self.host_entry.configure(state=state)
        self.open_btn.configure(state="normal" if running else "disabled")
        self.stop_btn.configure(state="normal" if running else "disabled")
        self.restart_btn.configure(state="normal")
        if running:
            self.indicator.configure(fg="#22c55e")
            self.status_var.set(self.t("status_running"))
            if hasattr(self, "status_label"):
                self.status_label.configure(fg="#22c55e")
        else:
            self.indicator.configure(fg="#6b7280")
            self.status_var.set(self.t("status_stopped"))
            if hasattr(self, "status_label"):
                self.status_label.configure(fg="#9aa4b2")

    # ---------- Консоль ----------

    def push_log(self, message):
        """Кладёт сообщение в очередь: Tkinter можно менять только из главного потока."""
        self.events.put(message)

    def drain_events(self):
        """Переносит сообщения из очереди в консоль и обрабатывает события сервера."""
        try:
            while True:
                message = self.events.get_nowait()
                if isinstance(message, tuple):
                    kind = message[0]
                    if kind == "ready":
                        value = message[1]
                        gen = message[2] if len(message) > 2 else None
                        self.on_next_ready(value, gen)
                    elif kind == "exit":
                        value = message[1]
                        gen = message[2] if len(message) > 2 else None
                        self.on_next_exit(value, gen)
                    continue
                stamp = time.strftime("%H:%M:%S")
                line = "[%s] %s\n" % (stamp, message)
                self.log_view.configure(state="normal")
                self.log_view.insert("end", line)
                self.log_view.see("end")
                self.log_view.configure(state="disabled")
                try:
                    with LOG_FILE.open("a", encoding="utf-8") as f:
                        f.write(line)
                except Exception:
                    pass
        except queue.Empty:
            pass
        except Exception:
            pass
        # Резерв: если next dev уже отвечает, но строка готовности не распознана в выводе
        try:
            if self.mode == "next" and self.next_server.running and not self.start_url:
                now = time.time()
                if now - self._next_probe_at >= 2.0:
                    self._next_probe_at = now
                    port = self.next_server.port or self.port_value(NEXT_PORT)
                    if self._port_ready(port):
                        self.events.put(("ready", "http://localhost:%d/" % port, self.next_gen))
        except Exception:
            pass
        try:
            self.trim_log()
        except Exception:
            pass
        self.root.after(150, self.drain_events)

    def _port_ready(self, port):
        """Проверяет, принимает ли локальный порт соединения."""
        try:
            with socket.create_connection(("127.0.0.1", int(port)), timeout=0.5):
                return True
        except OSError:
            return False

    def trim_log(self):
        """Ограничивает консоль, чтобы долгая работа не съедала память."""
        lines = int(self.log_view.index("end-1c").split(".")[0])
        if lines > LOG_LIMIT:
            self.log_view.configure(state="normal")
            self.log_view.delete("1.0", "%d.0" % (lines - LOG_LIMIT + 1))
            self.log_view.configure(state="disabled")

    def clear_log(self):
        """Очищает консоль."""
        self.log_view.configure(state="normal")
        self.log_view.delete("1.0", "end")
        self.log_view.configure(state="disabled")

    def copy_url(self):
        """Копирует адрес запущенного сайта в буфер обмена."""
        if not self.start_url:
            self.show_message(self.m("URL недоступен", "URL unavailable"), self.m("Сервер не запущен или адрес ещё не получен.", "Server is not running or URL is not ready yet."))
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self.start_url)
        self.root.update()
        self.push_log(self.m("URL скопирован: %s" % self.start_url, "URL copied: %s" % self.start_url))

    def copy_lan_url(self):
        """Копирует LAN URL (полезно при хосте 0.0.0.0)."""
        port = self.next_server.port or self.port_value()
        lan_url = "http://%s:%d/" % (get_lan_ip(), port)
        self.root.clipboard_clear()
        self.root.clipboard_append(lan_url)
        self.root.update()
        self.push_log(self.m("LAN URL скопирован: %s" % lan_url, "LAN URL copied: %s" % lan_url))
        self.show_message("LAN URL", lan_url)

    def open_lan_url(self):
        """Открывает LAN URL в браузере."""
        port = self.next_server.port or self.port_value()
        lan_url = "http://%s:%d/" % (get_lan_ip(), port)
        self.push_log(self.m("Открываю LAN URL: %s" % lan_url, "Opening LAN URL: %s" % lan_url))
        webbrowser.open(lan_url)

    def copy_log(self):
        """Копирует содержимое консоли в буфер обмена."""
        text = self.log_view.get("1.0", "end-1c")
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()

    def save_log(self):
        """Сохраняет лог консоли в файл."""
        text = self.log_view.get("1.0", "end-1c")
        path = filedialog.asksaveasfilename(
            title=self.m("Сохранить лог", "Save log"),
            defaultextension=".txt",
            filetypes=[("Text", "*.txt"), ("All files", "*.*")],
            initialfile="launcher-log.txt",
        )
        if not path:
            return
        try:
            Path(path).write_text(text, encoding="utf-8")
            self.push_log(self.m("Лог сохранён: %s" % path, "Log saved: %s" % path))
        except OSError as exc:
            self.show_message(self.m("Ошибка", "Error"), self.m("Не удалось сохранить лог: %s" % exc, "Could not save log: %s" % exc))

    def save_preset(self):
        """Сохраняет текущую папку в пресеты."""
        raw = self.folder_var.get().strip()
        if not raw or not Path(raw).is_dir():
            self.show_message(self.m("Папка не найдена", "Folder not found"), self.m("Сначала выберите существующую папку.", "Choose an existing folder first."))
            return
        if raw not in self.presets:
            self.presets.insert(0, raw)
            self.presets = self.presets[:10]
        self.preset_var.set(raw)
        if hasattr(self, "preset_combo"):
            self.preset_combo["values"] = self.presets
        self.save_settings()
        self.push_log(self.m("Пресет сохранён: %s" % raw, "Preset saved: %s" % raw))

    def apply_preset(self):
        """Применяет выбранный пресет папки."""
        raw = self.preset_var.get().strip()
        if raw:
            self.folder_var.set(raw)
            self.update_project_info()

    def delete_preset(self):
        """Удаляет выбранный пресет."""
        raw = self.preset_var.get().strip()
        if not raw:
            return
        self.presets = [p for p in self.presets if p != raw]
        self.preset_var.set("")
        if hasattr(self, "preset_combo"):
            self.preset_combo["values"] = self.presets
        self.save_settings()
        self.push_log(self.m("Пресет удалён: %s" % raw, "Preset deleted: %s" % raw))

    def export_settings_file(self):
        """Экспортирует настройки в JSON."""
        path = filedialog.asksaveasfilename(
            title=self.m("Экспорт настроек", "Export settings"),
            defaultextension=".json",
            filetypes=[("JSON", "*.json"), ("All files", "*.*")],
            initialfile="eptal-launcher-settings.json",
        )
        if not path:
            return
        try:
            Path(path).write_text(json.dumps(self.snapshot_settings(), ensure_ascii=False, indent=2), encoding="utf-8")
            self.push_log(self.m("Настройки экспортированы: %s" % path, "Settings exported: %s" % path))
        except OSError as exc:
            self.show_message(self.m("Ошибка", "Error"), str(exc))

    def import_settings_file(self):
        """Импортирует настройки из JSON."""
        path = filedialog.askopenfilename(
            title=self.m("Импорт настроек", "Import settings"),
            filetypes=[("JSON", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Invalid settings format")
            allowed = {"folder","port","host","auto_open","auto_start","package_manager","install_mode","presets","recent_folders","geometry","lang"}
            clean = {}
            for key in allowed:
                if key not in data:
                    continue
                val = data[key]
                if key == "port":
                    try:
                        val = int(val)
                    except Exception:
                        continue
                    if not (1024 <= val <= 65535):
                        continue
                elif key in ("auto_open", "auto_start"):
                    val = bool(val)
                elif key in ("presets", "recent_folders"):
                    if not isinstance(val, list):
                        continue
                    val = [str(x) for x in val if isinstance(x, str) and str(x).strip()][:10]
                elif key == "lang":
                    if val not in ("ru", "en"):
                        continue
                elif key == "package_manager":
                    if val not in ("auto", "npm", "pnpm"):
                        continue
                elif key == "install_mode":
                    if val not in ("install", "ci"):
                        continue
                else:
                    val = str(val)
                clean[key] = val
            self.settings.update(clean)
            save_settings(self.settings)
            self.apply_loaded_settings()
            # применяем геометрию сразу
            geom = clean.get("geometry")
            if geom:
                try:
                    self.root.geometry(geom)
                except Exception:
                    pass
            self.push_log(self.m("Настройки импортированы: %s" % path, "Settings imported: %s" % path))
            self.show_message(self.m("Импорт", "Import"), self.m("Настройки импортированы и применены.", "Settings imported and applied."))
        except Exception as exc:
            self.show_message(self.m("Ошибка", "Error"), self.m("Не удалось импортировать настройки: %s" % exc, "Could not import settings: %s" % exc))

    def apply_loaded_settings(self):
        """Применяет загруженные настройки к UI."""
        self.folder_var.set(str(self.settings.get("folder", str(BASE_DIR))))
        self.port_var.set(str(self.settings.get("port", NEXT_PORT)))
        self.host_var.set(str(self.settings.get("host", DEFAULT_HOST)))
        self.auto_open_var.set(bool(self.settings.get("auto_open", False)))
        self.auto_start_var.set(bool(self.settings.get("auto_start", False)))
        self.pm_var.set(str(self.settings.get("package_manager", "auto")))
        self.install_mode_var.set(str(self.settings.get("install_mode", "install")))
        self.presets = [p for p in self.settings.get("presets", []) if isinstance(p, str)]
        self.recent_folders = [p for p in self.settings.get("recent_folders", []) if isinstance(p, str)]
        if hasattr(self, "folder_combo"):
            self.folder_combo["values"] = self.recent_folders
        if hasattr(self, "preset_combo"):
            self.preset_combo["values"] = self.presets
        lang = str(self.settings.get("lang", self.lang))
        if lang in ("ru", "en"):
            self.lang = lang
        self.apply_language()
        self.update_project_info()

    # ---------- Закрытие ----------

    def on_close(self):
        """Останавливает сервер при закрытии окна и сохраняет настройки."""
        if self.mode == "next":
            self.push_log("Закрываю программу — останавливаю Next.js.")
            self.mode = ""
            self.next_server.stop()
        elif self.server.running:
            self.push_log("Закрываю программу — останавливаю сервер.")
            self.server.stop()
        self.save_settings()
        self.root.destroy()


def selftest():
    """Проверка без показа окна: интерфейс собирается, сервер отвечает."""
    import tempfile
    import urllib.request

    root = tk.Tk()
    root.withdraw()
    app = App(root)
    app.save_settings = lambda: None  # не трогаем пользовательские настройки
    root.update()

    checks = []
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "index.html").write_text(
            "<!doctype html><title>test</title><h1>ok</h1>", "utf-8"
        )
        app.folder_var.set(tmp)
        app.port_var.set("8765")
        app.start_server(open_browser=False)
        root.update()
        url = "http://127.0.0.1:%d/index.html" % app.server.port
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                body = resp.read().decode("utf-8")
                checks.append(("HTTP 200", resp.status == 200))
                checks.append(("Содержимое", "ok" in body))
        except Exception as exc:  # noqa: BLE001 — тест должен показать любую ошибку
            checks.append(("HTTP 200", False))
            checks.append(("Содержимое", False))
            print("request error:", exc)
        app.stop_server()
        checks.append(("Сервер остановлен", not app.server.running))

    checks.append(
        (
            "Кнопки созданы",
            all(
                hasattr(app, name)
                for name in (
                    "start_btn",
                    "stop_btn",
                    "open_btn",
                    "choose_btn",
                    "help_btn",
                    "log_view",
                )
            ),
        )
    )
    checks.append(("Инструкция", "Next.js" in instruction_text()))
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "package.json").write_text(
            '{"dependencies": {"next": "15.5.29"}}', "utf-8"
        )
        checks.append(("Определение Next.js", is_next_project(Path(tmp))))
    checks.append(("Обычная папка", not is_next_project(BASE_DIR)))
    checks.append(("Поиск Node.js", find_node_dir() is not None))

    root.destroy()
    ok = all(value for _, value in checks)
    for name, value in checks:
        print("%-20s %s" % (name, "OK" if value else "FAIL"))
    print("SELFTEST", "OK" if ok else "FAILED")
    return 0 if ok else 1


def _acquire_single_instance():
    """Не даёт открыть второй экземпляр лаунчера."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 47631))
        sock.listen(1)
        return sock
    except OSError:
        sock.close()
        return None


def main():
    if "--selftest" in sys.argv:
        return selftest()
    instance_lock = _acquire_single_instance()
    if instance_lock is None:
        return 0
    root = tk.Tk()
    App(root)
    root.mainloop()
    try:
        instance_lock.close()
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())



