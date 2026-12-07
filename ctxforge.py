#!/usr/bin/env python3
from __future__ import annotations

import datetime
import io
import os
import re
import select
import shutil
import struct
import subprocess
import sys
import tarfile
import termios
import threading
import time
import tty
import zipfile
from pathlib import Path

HARD_IGNORE_DIRS = {
    ".git",
    "node_modules",
    "target",
    ".svelte-kit",
    ".next",
    ".nuxt",
    "dist",
    "build",
    ".idea",
    ".vscode",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    ".cache",
    ".cargo",
    ".rustup",
    ".npm",
    ".pnpm-store",
    ".yarn",
    ".mozilla",
    ".local",
    ".pki",
    ".nv",
    ".java",
    ".minecraftx",
    ".gemini",
    ".gnupg",
    ".hermes",
    ".kimi-code",
    ".kimi-webbridge",
    ".agents",
    ".config",
    ".continue",
    ".devframe",
    ".fonts",
    ".sentry-native",
    ".steam",
    ".unsloth",
    ".votify",
    ".vscode-oss",
    ".vscode-oss-shared",
    "proc",
    "sys",
    "dev",
    "run",
    "tmp",
    "var",
}

DEFAULT_SKIP_FILES = {
    "package-lock.json",
    "Cargo.lock",
    "pnpm-lock.yaml",
    "yarn.lock",
    "bun.lockb",
    "project_dump.txt",
    ".DS_Store",
}

SECRET_NAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    ".env.test",
    "id_rsa",
    "id_ed25519",
    "secrets.json",
}

GIF_EXTS = {".gif"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico"}
ARCHIVE_EXTS = {".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz"}
MEDIA_EXTS = {".mp3", ".wav", ".ogg", ".flac", ".aac", ".m4a", ".mp4", ".webm", ".mkv", ".mov"}

BINARY_EXTS = IMAGE_EXTS | ARCHIVE_EXTS | MEDIA_EXTS | {
    ".svg", ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".exe", ".dll", ".so", ".dylib", ".bin", ".o", ".obj", ".a", ".lib",
    ".pdf", ".db", ".sqlite", ".docx", ".xlsx", ".pptx", ".iso", ".apk",
}

CODE_EXTS = {
    ".svelte", ".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx",
    ".rs", ".toml", ".json", ".html", ".htm", ".css", ".scss", ".sass",
    ".py", ".fish", ".sh", ".bash", ".zsh", ".md", ".txt", ".yml", ".yaml",
    ".c", ".h", ".cpp", ".hpp", ".go", ".lua", ".sql", ".xml", ".ini", ".conf",
}

SPINNER_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
CSI = "\x1b["


def fg(r: int, g: int, b: int) -> str:
    return f"{CSI}38;2;{r};{g};{b}m"


def bg(r: int, g: int, b: int) -> str:
    return f"{CSI}48;2;{r};{g};{b}m"


RESET = f"{CSI}0m"
BOLD = f"{CSI}1m"
ITALIC = f"{CSI}3m"


def format_path_smart(p: Path, max_w: int) -> str:
    if max_w <= 4:
        return "…" * max(0, max_w)
    home = str(Path.home())
    s = str(p)
    if s == home:
        s = "~"
    elif s.startswith(home + "/"):
        s = "~/" + s[len(home) + 1 :]
    if len(s) <= max_w:
        return s
    parts = s.split("/")
    if len(parts) >= 2:
        tail = "…/" + "/".join(parts[-2:])
        if len(tail) <= max_w:
            return tail
    return "…" + s[-(max_w - 1) :]


def format_bytes(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.2f} MB"


def fit_or_pad(text: str, width: int, align: str = "left") -> str:
    if width <= 0:
        return ""
    out: list[str] = []
    cur_w = 0
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\x1b" and i + 1 < n and text[i + 1] == "[":
            end = text.find("m", i + 2)
            if end != -1:
                out.append(text[i : end + 1])
                i = end + 1
                continue
        ch = text[i]
        code = ord(ch)
        is_pua = (0xF0000 <= code <= 0x10FFFF) or (0xE000 <= code <= 0xF8FF)
        cw = 2 if (code >= 0x2E80 and not is_pua) else 1
        if cur_w + cw > width:
            if width >= 1 and cur_w < width:
                out.append("…")
                cur_w += 1
            break
        out.append(ch)
        cur_w += cw
        i += 1

    rendered = "".join(out) + RESET
    if cur_w < width:
        pad = " " * (width - cur_w)
        return (pad + rendered) if align == "right" else (rendered + pad)
    return rendered


def get_file_icon_and_color(
    name: str, is_dir: bool, is_parent: bool, is_secret: bool, is_image: bool, is_archive: bool = False
) -> tuple[str, tuple[int, int, int]]:
    if is_parent:
        return "󰁝", (125, 211, 252)
    if is_secret:
        return "󰌾", (248, 113, 113)
    if is_dir:
        special = {
            "src": "󰴉",
            "src-tauri": "󱘗",
            "components": "󰆧",
            "pages": "󰈙",
            "routes": "󰑪",
            "public": "󰉍",
            "assets": "󰉏",
            "styles": "󰌁",
            "lib": "󰅩",
            "app": "󰀻",
            "downloads": "󰉍",
            "documents": "󰈙",
            "документы": "󰈙",
            "загрузки": "󰉍",
            "telegram desktop": "󰈙",
        }
        return special.get(name.lower(), "󰉋"), (96, 165, 250)

    ext = Path(name).suffix.lower()
    if is_image:
        return "󰈟", (192, 132, 252)
    if is_archive or ext in ARCHIVE_EXTS:
        return "󰗄", (251, 191, 36)
    if ext in MEDIA_EXTS:
        return "󰝚", (244, 114, 182)
    if ext == ".py":
        return "󰌠", (74, 222, 128)
    if ext in {".js", ".mjs", ".cjs", ".jsx"}:
        return "󰌞", (250, 204, 21)
    if ext in {".ts", ".tsx"}:
        return "󰛦", (56, 189, 248)
    if ext == ".svelte":
        return "󰉯", (251, 146, 60)
    if ext == ".rs":
        return "󱘗", (249, 115, 22)
    if ext in {".html", ".htm"}:
        return "󰌝", (251, 113, 133)
    if ext in {".css", ".scss", ".sass"}:
        return "󰌜", (129, 140, 248)
    if ext in {".json", ".toml", ".yaml", ".yml", ".ini", ".conf"}:
        return "󰘦", (163, 230, 53)
    if ext in {".md", ".txt"}:
        return "󰈙", (203, 213, 225)
    if ext in {".fish", ".sh", ".bash", ".zsh"}:
        return "󰆍", (52, 211, 153)
    return "󰈔", (148, 163, 184)


def get_docs_dump_dir() -> Path:
    xdg = shutil.which("xdg-user-dir")
    docs_path = None
    if xdg:
        try:
            res = subprocess.run([xdg, "DOCUMENTS"], capture_output=True, text=True, check=True, timeout=1.5)
            val = res.stdout.strip()
            if val:
                docs_path = Path(val)
        except Exception:
            pass
    if not docs_path or not docs_path.exists():
        candidate = Path.home() / "Документы"
        docs_path = candidate if candidate.exists() else (Path.home() / "Documents")
    dump_dir = docs_path / "дамп"
    dump_dir.mkdir(parents=True, exist_ok=True)
    return dump_dir


def get_image_info(path: Path) -> tuple[str, int]:
    frames = 1
    try:
        from PIL import Image, ImageOps

        with Image.open(path) as im:
            frames = getattr(im, "n_frames", 1) if getattr(im, "is_animated", False) else 1
            im = ImageOps.exif_transpose(im)
            w, h = im.size
            return f"{w}x{h} px", frames
    except Exception:
        pass

    try:
        with open(path, "rb") as f:
            data = f.read(65536)
        if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
            w, h = struct.unpack(">II", data[16:24])
            return f"{w}x{h} px", 1
        if data.startswith(b"\xff\xd8"):
            idx = 2
            while idx + 4 < len(data):
                if data[idx] != 0xFF:
                    idx += 1
                    continue
                marker = data[idx + 1]
                if marker in (0xD8, 0xD9):
                    idx += 2
                    continue
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    if idx + 9 <= len(data):
                        h, w = struct.unpack(">HH", data[idx + 5 : idx + 9])
                        return f"{w}x{h} px", 1
                    break
                if idx + 4 <= len(data):
                    seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
                    idx += 2 + max(2, seg_len)
                else:
                    break
        if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
            w, h = struct.unpack("<HH", data[6:10])
            return f"{w}x{h} px", 1
    except Exception:
        pass
    return "размер не определён", frames


def render_image_logo_preview(path: Path, max_w: int, max_h: int, anim_tick: int) -> list[str]:
    dims, frames = get_image_info(path)
    ext = path.suffix.lower().lstrip(".").upper() or "IMG"
    is_gif = path.suffix.lower() in GIF_EXTS
    pulse = ["●", "◐", "○", "◑"][anim_tick % 4]

    if is_gif:
        logo = [
            f"{fg(192, 132, 252)}{BOLD}  ╭─────────────────────────╮{RESET}",
            f"{fg(192, 132, 252)}{BOLD}  │  {fg(250, 204, 21)}▶ {pulse}  GIF АНИМАЦИЯ     │{RESET}",
            f"{fg(192, 132, 252)}{BOLD}  │  {fg(148, 163, 184)}кадров: {fg(226, 232, 240)}{frames:<14}│{RESET}",
            f"{fg(192, 132, 252)}{BOLD}  ╰─────────────────────────╯{RESET}",
        ]
    else:
        logo = [
            f"{fg(167, 139, 250)}{BOLD}  ╭─────────────────────────╮{RESET}",
            f"{fg(167, 139, 250)}{BOLD}  │  {fg(192, 132, 252)}󰈟  {ext:<5} ИЗОБРАЖЕНИЕ   │{RESET}",
            f"{fg(167, 139, 250)}{BOLD}  │  {fg(148, 163, 184)}формат: {fg(226, 232, 240)}{ext:<14}│{RESET}",
            f"{fg(167, 139, 250)}{BOLD}  ╰─────────────────────────╯{RESET}",
        ]

    sz = path.stat().st_size if path.exists() else 0
    info = [
        "",
        f"{fg(148, 163, 184)}  Разрешение : {fg(226, 232, 240)}{dims}{RESET}",
        f"{fg(148, 163, 184)}  Размер     : {fg(250, 204, 21)}{format_bytes(sz)}{RESET}",
        f"{fg(148, 163, 184)}  В дамп     : {fg(100, 116, 139)}не копируется (только карточка){RESET}",
    ]
    return (logo + info)[:max_h]


def render_archive_preview_lines(path: Path, max_w: int, max_h: int, scroll: int) -> list[str]:
    entries: list[str] = []
    try:
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path, "r") as zf:
                for info in zf.infolist()[:200]:
                    marker = "󰉋 " if info.is_dir() else "󰈔 "
                    sz = "" if info.is_dir() else f" ({format_bytes(info.file_size)})"
                    entries.append(f"{fg(251, 191, 36)}{marker}{fg(226, 232, 240)}{info.filename}{fg(100, 116, 139)}{sz}{RESET}")
        elif tarfile.is_tarfile(path):
            with tarfile.open(path, "r:*") as tf:
                for member in tf.getmembers()[:200]:
                    marker = "󰉋 " if member.isdir() else "󰈔 "
                    sz = "" if member.isdir() else f" ({format_bytes(member.size)})"
                    entries.append(f"{fg(251, 191, 36)}{marker}{fg(226, 232, 240)}{member.name}{fg(100, 116, 139)}{sz}{RESET}")
    except Exception as exc:
        return [f"{fg(248, 113, 113)}Ошибка чтения архива: {exc}{RESET}"]

    if not entries:
        return [f"{fg(148, 163, 184)}Архив пуст или формат не поддерживается{RESET}"]

    start = min(scroll, max(0, len(entries) - 1))
    header = f"{fg(251, 191, 36)}{BOLD}󰗄 Содержимое архива ({len(entries)} эл.):{RESET}"
    return ([header] + entries[start : start + max(1, max_h - 1)])[:max_h]


def highlight_code_line(line: str, ext: str, hscroll: int = 0) -> str:
    clean = line.replace("\t", "    ")
    if hscroll > 0:
        clean = clean[hscroll:] if hscroll < len(clean) else ""
    stripped = clean.lstrip()
    if stripped.startswith("#") or stripped.startswith("//") or stripped.startswith("--"):
        return f"{fg(100, 116, 139)}{ITALIC}{clean}{RESET}"
    if ext in {".md", ".markdown"}:
        if stripped.startswith("#"):
            return f"{fg(56, 189, 248)}{BOLD}{clean}{RESET}"
        if stripped.startswith(("- ", "* ", "+ ")):
            return f"{fg(74, 222, 128)}{clean}{RESET}"
    if ext == ".json":
        colored = re.sub(r'("[^"]*")\s*:', rf'{fg(125, 211, 252)}\1{RESET}{fg(148, 163, 184)}:', clean)
        return f"{fg(226, 232, 240)}{colored}{RESET}"
    return f"{fg(226, 232, 240)}{clean}{RESET}"


def detect_preset(root: Path) -> str:
    has_package = (root / "package.json").exists()
    has_tauri = (root / "src-tauri" / "Cargo.toml").exists() or (root / "src-tauri").is_dir()
    has_cargo = (root / "Cargo.toml").exists()
    has_py = any((root / name).exists() for name in ("pyproject.toml", "requirements.txt", "setup.py"))

    if has_tauri and has_package:
        return "tauri"
    if has_package:
        return "web"
    if has_cargo:
        return "rust"
    if has_py:
        return "python"
    return "smart"


def is_recommended_item(name: str, is_dir: bool) -> bool:
    if is_dir:
        return name in {"src", "src-tauri", "pages", "styles", "components", "lib", "app", "routes", "public", "projects"}
    if name in {"package.json", "Cargo.toml", "tauri.conf.json", "vite.config.js", "vite.config.ts", "index.html", "README.md"}:
        return True
    return Path(name).suffix.lower() in CODE_EXTS


def matches_filter_query(name: str, is_dir: bool, raw_query: str) -> bool:
    q = raw_query.strip()
    if not q:
        return True
    low = q.lower()

    if low.startswith("dir:"):
        sub = low[4:].strip()
        return is_dir and (not sub or sub in name.lower())

    if low.startswith("ext:"):
        if is_dir:
            return False
        exts = [e.strip().lstrip(".").lower() for e in low[4:].split(",") if e.strip()]
        cur_ext = Path(name).suffix.lower().lstrip(".")
        return cur_ext in exts

    if "*" in low or "?" in low:
        pattern = "^" + re.escape(low).replace(r"\*", ".*").replace(r"\?", ".") + "$"
        return re.match(pattern, name.lower()) is not None

    return low in name.lower()


class RawTerminal:
    def __init__(self):
        self.fd = sys.stdin.fileno()
        self.old_attr = None

    def __enter__(self):
        self.old_attr = termios.tcgetattr(self.fd)
        tty.setraw(self.fd)
        sys.stdout.write(f"{CSI}?1000h{CSI}?1002h{CSI}?1006h{CSI}?25l")
        sys.stdout.flush()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        sys.stdout.write(f"{CSI}?1000l{CSI}?1002l{CSI}?1006l{CSI}?25h{RESET}")
        sys.stdout.flush()
        if self.old_attr is not None:
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old_attr)


def get_term_size() -> tuple[int, int]:
    sz = shutil.get_terminal_size((120, 36))
    return sz.lines, sz.columns


class DumpYaziStudio:
    def __init__(self, start_dir: Path):
        self.root = start_dir.resolve()
        self.cwd = self.root
        self.preset = detect_preset(self.root)
        self.include_secrets = False
        self.show_all_files = False
        self.show_help = False
        self.help_scroll = 0
        self.filter_query = ""
        self.input_mode: str | None = None
        self.input_buffer = ""

        self.cursor = 0
        self.scroll = 0
        self.preview_scroll = 0
        self.preview_hscroll = 0
        self.anim_tick = 0
        self.toast_until = 0.0
        self.status_msg = ""

        self.selected_files: set[Path] = set()
        self.file_sizes: dict[Path, int] = {}
        self.entries: list[dict] = []
        self.dir_list_cache: dict[tuple[Path, bool], list[dict]] = {}
        self.binary_cache: dict[Path, bool] = {}
        self.dir_state_cache: dict[tuple[Path, bool, bool, int], str] = {}
        self.bg_lock = threading.Lock()
        self.bg_busy = False

        self.refresh_dir_entries()

    def is_binary_cached(self, full_path: Path) -> bool:
        ext = full_path.suffix.lower()
        if ext in BINARY_EXTS:
            return True
        if ext in CODE_EXTS:
            return False
        if full_path in self.binary_cache:
            return self.binary_cache[full_path]
        is_bin = True
        try:
            with open(full_path, "rb") as f:
                chunk = f.read(256)
            is_bin = b"\x00" in chunk
        except Exception:
            is_bin = True
        self.binary_cache[full_path] = is_bin
        return is_bin

    def set_toast(self, msg: str, duration: float = 3.5):
        self.status_msg = msg
        self.toast_until = time.monotonic() + duration

    def set_root_folder(self, new_root: Path):
        resolved = new_root.resolve()
        if not resolved.exists() or not resolved.is_dir():
            self.set_toast(f"Папка недоступна: {resolved}")
            return
        self.root = resolved
        self.cwd = resolved
        self.preset = detect_preset(self.root)
        self.cursor = 0
        self.scroll = 0
        self.preview_scroll = 0
        self.preview_hscroll = 0
        self.invalidate_cache()
        self.refresh_dir_entries()
        self.set_toast(f"Корень дампа: {format_path_smart(self.root, 36)} [{self.preset.upper()}]")

    def invalidate_cache(self):
        self.dir_state_cache.clear()
        self.dir_list_cache.clear()

    def _collect_dir_list(self, folder: Path, apply_filter: bool = False) -> list[dict]:
        cache_key = (folder, self.show_all_files)
        if cache_key in self.dir_list_cache:
            base_items = self.dir_list_cache[cache_key]
        else:
            items: list[dict] = []
            if folder != Path("/"):
                items.append({
                    "name": "..",
                    "path": folder.parent,
                    "rel": None,
                    "is_dir": True,
                    "is_parent": True,
                    "size": 0,
                    "is_secret": False,
                    "is_image": False,
                    "is_archive": False,
                })

            try:
                raw = list(os.scandir(folder))
            except Exception:
                raw = []

            dirs_raw = []
            files_raw = []
            for de in raw:
                try:
                    if de.is_symlink():
                        continue
                    if de.is_dir(follow_symlinks=False):
                        if de.name not in HARD_IGNORE_DIRS and (
                            self.show_all_files or not de.name.startswith(".") or de.name == ".github"
                        ):
                            dirs_raw.append(de)
                    elif de.is_file(follow_symlinks=False):
                        files_raw.append(de)
                except Exception:
                    continue

            dirs_raw.sort(key=lambda x: x.name.lower())
            files_raw.sort(key=lambda x: x.name.lower())

            for de in dirs_raw:
                dp = Path(de.path)
                try:
                    rel = dp.relative_to(self.root)
                except ValueError:
                    rel = dp
                items.append({
                    "name": de.name,
                    "path": dp,
                    "rel": rel,
                    "is_dir": True,
                    "is_parent": False,
                    "size": 0,
                    "is_secret": False,
                    "is_image": False,
                    "is_archive": False,
                })

            for de in files_raw:
                fp = Path(de.path)
                try:
                    rel = fp.relative_to(self.root)
                except ValueError:
                    rel = fp
                ext = fp.suffix.lower()
                secret = de.name in SECRET_NAMES
                is_img = ext in IMAGE_EXTS
                is_arch = ext in ARCHIVE_EXTS
                binary = self.is_binary_cached(fp)
                if binary and not self.show_all_files and not secret and not is_img and not is_arch:
                    continue
                if de.name in DEFAULT_SKIP_FILES and not self.show_all_files:
                    continue
                try:
                    sz = de.stat(follow_symlinks=False).st_size
                except Exception:
                    sz = 0
                self.file_sizes[rel] = sz
                items.append({
                    "name": de.name,
                    "path": fp,
                    "rel": rel,
                    "is_dir": False,
                    "is_parent": False,
                    "size": sz,
                    "is_secret": secret,
                    "is_image": is_img,
                    "is_archive": is_arch,
                })

            self.dir_list_cache[cache_key] = items
            base_items = items

        if not apply_filter or not self.filter_query.strip():
            return base_items

        filtered: list[dict] = []
        for it in base_items:
            if it["is_parent"]:
                filtered.append(it)
                continue
            if matches_filter_query(it["name"], it["is_dir"], self.filter_query):
                filtered.append(it)
        return filtered

    def refresh_dir_entries(self):
        self.entries = self._collect_dir_list(self.cwd, apply_filter=True)
        if self.cursor >= len(self.entries):
            self.cursor = max(0, len(self.entries) - 1)
        self.scroll = 0
        self.preview_scroll = 0
        self.preview_hscroll = 0

    def get_dir_selection_state(self, dir_path: Path) -> str:
        key = (dir_path, self.show_all_files, self.include_secrets, len(self.selected_files))
        if key in self.dir_state_cache:
            return self.dir_state_cache[key]

        total_candidates = 0
        selected_in_dir = 0
        deadline = time.monotonic() + 0.04
        seen = 0

        for dirpath, dirnames, filenames in os.walk(dir_path, followlinks=False):
            if time.monotonic() > deadline:
                break
            dirnames[:] = [
                d for d in dirnames
                if d not in HARD_IGNORE_DIRS and (self.show_all_files or not d.startswith("."))
            ]
            for fn in filenames:
                seen += 1
                if seen > 400:
                    break
                fp = Path(dirpath) / fn
                try:
                    rl = fp.relative_to(self.root)
                except ValueError:
                    rl = fp
                if fn in SECRET_NAMES and not self.include_secrets:
                    continue
                if fn in DEFAULT_SKIP_FILES and not self.show_all_files:
                    continue
                if not self.is_binary_cached(fp) or self.show_all_files:
                    total_candidates += 1
                    if rl in self.selected_files:
                        selected_in_dir += 1
            if seen > 400:
                break

        if total_candidates == 0:
            state = "empty"
        elif selected_in_dir == 0:
            state = "off"
        elif selected_in_dir >= total_candidates:
            state = "on"
        else:
            state = "partial"

        self.dir_state_cache[key] = state
        return state

    def toggle_entry(self, entry: dict):
        if entry["is_parent"]:
            return
        full_p: Path = entry["path"]
        rel: Path = entry["rel"]
        if entry["is_dir"]:
            state = self.get_dir_selection_state(full_p)
            target_on = state != "on"
            changed = 0
            seen = 0
            deadline = time.monotonic() + 0.35
            for dirpath, dirnames, filenames in os.walk(full_p, followlinks=False):
                if time.monotonic() > deadline:
                    break
                dirnames[:] = sorted(
                    [d for d in dirnames if d not in HARD_IGNORE_DIRS and (self.show_all_files or not d.startswith("."))],
                    key=lambda x: x.lower(),
                )
                for fn in filenames:
                    seen += 1
                    if seen > 2500:
                        break
                    fp = Path(dirpath) / fn
                    try:
                        rl = fp.relative_to(self.root)
                        sz = fp.stat().st_size
                    except Exception:
                        continue
                    self.file_sizes[rl] = sz
                    if fn in SECRET_NAMES and not self.include_secrets and target_on:
                        continue
                    if fn in DEFAULT_SKIP_FILES and not self.show_all_files and target_on:
                        continue
                    if self.is_binary_cached(fp) and not self.show_all_files and target_on:
                        continue
                    if target_on:
                        if rl not in self.selected_files:
                            self.selected_files.add(rl)
                            changed += 1
                    else:
                        if rl in self.selected_files:
                            self.selected_files.remove(rl)
                            changed += 1
                if seen > 2500:
                    break
            self.invalidate_cache()
            if target_on:
                self.set_toast(f"Папка {full_p.name}/: +{changed} файлов (всего {len(self.selected_files)})")
            else:
                self.set_toast(f"Папка {full_p.name}/: -{changed} файлов (всего {len(self.selected_files)})")
        else:
            if entry["is_secret"] and not self.include_secrets and rel not in self.selected_files:
                self.set_toast(f"Секрет {rel} закрыт — нажми 's' чтобы разрешить .env")
                return
            if rel in self.selected_files:
                self.selected_files.remove(rel)
                self.set_toast(f"Снято: {rel} (всего {len(self.selected_files)})")
            else:
                self.selected_files.add(rel)
                self.set_toast(f"Выбрано: {rel} (всего {len(self.selected_files)})")
            self.invalidate_cache()

    def _matches_preset_code(self, fpath: Path, rel_parts: tuple[str, ...]) -> bool:
        fname = fpath.name
        ext = fpath.suffix.lower()
        if fname in DEFAULT_SKIP_FILES:
            return False
        if fname in SECRET_NAMES and not self.include_secrets:
            return False
        if self.is_binary_cached(fpath):
            return False
        try:
            if fpath.stat().st_size > 256 * 1024:
                return False
        except Exception:
            return False

        preset = self.preset
        if preset == "rust":
            return ext in {".rs", ".toml", ".md"} or fname in {"Cargo.toml", "README.md"}
        if preset == "python":
            return ext in {".py", ".toml", ".yml", ".yaml", ".ini", ".cfg", ".md"} or fname in {
                "pyproject.toml", "requirements.txt", "setup.py", "README.md"
            }
        if preset == "web":
            if "dist" in rel_parts or ".svelte-kit" in rel_parts or ".next" in rel_parts:
                return False
            return ext in {
                ".svelte", ".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx",
                ".html", ".htm", ".css", ".scss", ".sass", ".json", ".toml", ".md"
            } or fname in {"package.json", "index.html", "README.md"}
        if preset == "tauri":
            if "target" in rel_parts or "dist" in rel_parts or ".svelte-kit" in rel_parts:
                return False
            return ext in {
                ".svelte", ".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx", ".rs",
                ".html", ".htm", ".css", ".scss", ".json", ".toml", ".md"
            } or fname in {"package.json", "Cargo.toml", "tauri.conf.json", "index.html", "README.md"}

        return ext in CODE_EXTS or fname in {
            "package.json", "Cargo.toml", "tauri.conf.json", "index.html", "README.md"
        }

    def select_recommended_code_async(self):
        with self.bg_lock:
            if self.bg_busy:
                return
            self.bg_busy = True
        self.set_toast(f"[{self.preset.upper()}] Автоподбор файлов кода...", duration=6.0)

        def worker():
            added = 0
            skipped_big = 0
            seen = 0
            deadline = time.monotonic() + 1.5
            try:
                for dirpath, dirnames, filenames in os.walk(self.cwd, followlinks=False):
                    if time.monotonic() > deadline:
                        break
                    dirnames[:] = sorted(
                        [d for d in dirnames if d not in HARD_IGNORE_DIRS and not d.startswith(".")],
                        key=lambda x: x.lower(),
                    )
                    cur = Path(dirpath)
                    for fname in sorted(filenames, key=lambda x: x.lower()):
                        seen += 1
                        if seen > 3500:
                            break
                        fpath = cur / fname
                        try:
                            sz = fpath.stat().st_size
                            rel = fpath.relative_to(self.root)
                        except Exception:
                            continue
                        if not self.is_binary_cached(fpath) and sz > 256 * 1024 and (
                            fpath.suffix.lower() in CODE_EXTS or fname in {"package.json", "Cargo.toml"}
                        ):
                            skipped_big += 1
                            continue
                        if self._matches_preset_code(fpath, rel.parts):
                            self.file_sizes[rel] = sz
                            if rel not in self.selected_files:
                                self.selected_files.add(rel)
                                added += 1
                    if seen > 3500:
                        break
                self.invalidate_cache()
                extra = f" (пропущено >256KB: {skipped_big})" if skipped_big else ""
                self.set_toast(f"[{self.preset.upper()}] +{added} файлов • Всего: {len(self.selected_files)}{extra}", duration=4.5)
            finally:
                with self.bg_lock:
                    self.bg_busy = False

        threading.Thread(target=worker, daemon=True).start()

    def select_all_visible(self):
        added = 0
        for e in self.entries:
            if e["is_parent"] or e["is_dir"] or e["is_image"] or e["is_archive"]:
                continue
            if e["is_secret"] and not self.include_secrets:
                continue
            rel = e["rel"]
            if rel not in self.selected_files:
                self.selected_files.add(rel)
                added += 1
        self.invalidate_cache()
        self.set_toast(f"Отмечено в текущей папке: +{added} (всего {len(self.selected_files)})")

    def clear_selection(self):
        prev_count = len(self.selected_files)
        self.selected_files.clear()
        self.invalidate_cache()
        self.set_toast(f"Сброшено выделение ({prev_count} -> 0 файлов)")

    def cycle_preset(self):
        order = ["smart", "tauri", "web", "rust", "python"]
        idx = order.index(self.preset) if self.preset in order else 0
        self.preset = order[(idx + 1) % len(order)]
        self.set_toast(f"Пресет: {self.preset.upper()} — нажми 'm' для автоподбора")

    def toggle_secrets(self):
        self.include_secrets = not self.include_secrets
        if not self.include_secrets:
            for s in list(self.selected_files):
                if s.name in SECRET_NAMES:
                    self.selected_files.discard(s)
        self.invalidate_cache()
        self.set_toast("Секреты (.env): " + ("РАЗРЕШЕНЫ" if self.include_secrets else "ЗАПРЕЩЕНЫ"))

    def toggle_all_hidden_files(self):
        self.show_all_files = not self.show_all_files
        self.invalidate_cache()
        self.refresh_dir_entries()
        if self.show_all_files:
            self.set_toast("a: скрытые [ВКЛ — показаны .точки, .env и лок-файлы]")
        else:
            self.set_toast("a: скрытые [ВЫКЛ — скрыты .точки и лок-файлы]")

    def total_selected_bytes(self) -> int:
        return sum(self.file_sizes.get(rel, 0) for rel in self.selected_files)

    def build_tree_lines(self, base_name: str) -> list[str]:
        chosen = sorted(self.selected_files, key=lambda p: str(p).lower())
        tree_map: dict = {}
        for rel in chosen:
            parts = rel.parts if not rel.is_absolute() else Path(os.path.relpath(rel, self.root)).parts
            cur = tree_map
            for part in parts[:-1]:
                cur = cur.setdefault(part + "/", {})
            cur[parts[-1]] = None

        lines = [f"{base_name}/"]

        def walk_dict(node: dict, prefix: str):
            keys = sorted(node.keys(), key=lambda k: (not k.endswith("/"), k.lower()))
            for i, key in enumerate(keys):
                is_last = i == len(keys) - 1
                conn = "└── " if is_last else "├── "
                lines.append(f"{prefix}{conn}{key}")
                if key.endswith("/"):
                    ext = "    " if is_last else "│   "
                    walk_dict(node[key], prefix + ext)

        walk_dict(tree_map, "")
        return lines

    def _open_created_file(self, out_file: Path):
        sys.stdout.write(f"{CSI}?1000l{CSI}?1002l{CSI}?1006l{CSI}?25h{CSI}2J{CSI}H{RESET}")
        sys.stdout.flush()
        editor = shutil.which("micro") or shutil.which("nano") or shutil.which("vim")
        try:
            if editor:
                subprocess.run([editor, str(out_file)])
            elif shutil.which("xdg-open"):
                subprocess.Popen(["xdg-open", str(out_file)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as exc:
            self.set_toast(f"Не удалось открыть файл: {exc}")
        sys.stdout.write(f"{CSI}?1000h{CSI}?1002h{CSI}?1006h{CSI}?25l{CSI}2J")
        sys.stdout.flush()

    def _render_dump_progress_screen(self, out_file: Path, step_idx: int, total_steps: int, desc: str) -> str:
        rows, cols = get_term_size()
        w = min(max(50, cols - 6), 88)
        pad_x = max(1, (cols - w) // 2 + 1)
        pct = min(100, int((step_idx / max(1, total_steps)) * 100))
        bar_w = max(12, w - 24)
        filled = int((pct / 100) * bar_w)
        bar = f"{fg(74, 222, 128)}{'━' * filled}{fg(51, 65, 85)}{'─' * max(0, bar_w - filled)}{RESET}"
        spin = SPINNER_FRAMES[self.anim_tick % len(SPINNER_FRAMES)]

        card = [
            f"{fg(56, 189, 248)}{BOLD}╭{'─' * (w - 2)}╮{RESET}",
            fit_or_pad(f"{fg(56, 189, 248)}{BOLD}│ {spin} Сборка дампа проекта{RESET}", w - 1) + f"{fg(56, 189, 248)}{BOLD}│{RESET}",
            f"{fg(56, 189, 248)}├{'─' * (w - 2)}┤{RESET}",
            fit_or_pad(f"{fg(56, 189, 248)}│ {fg(148, 163, 184)}Корень : {fg(248, 250, 252)}{format_path_smart(self.root, w - 14)}{RESET}", w - 1) + f"{fg(56, 189, 248)}│{RESET}",
            fit_or_pad(f"{fg(56, 189, 248)}│ {fg(148, 163, 184)}Файл   : {fg(125, 211, 252)}{format_path_smart(out_file, w - 14)}{RESET}", w - 1) + f"{fg(56, 189, 248)}│{RESET}",
            fit_or_pad(f"{fg(56, 189, 248)}│ {fg(226, 232, 240)}{fit_or_pad(desc, w - 6)}{RESET}", w - 1) + f"{fg(56, 189, 248)}│{RESET}",
            fit_or_pad(f"{fg(56, 189, 248)}│ {bar}  {fg(250, 204, 21)}{BOLD}{pct:>3}%{RESET}", w - 1) + f"{fg(56, 189, 248)}│{RESET}",
            f"{fg(56, 189, 248)}{BOLD}╰{'─' * (w - 2)}╯{RESET}",
        ]
        start_y = max(2, (rows - len(card)) // 2)
        out = [f"{CSI}2J{CSI}H"]
        for i, ln in enumerate(card):
            out.append(f"{CSI}{start_y + i};{pad_x}H{ln}")
        return "".join(out)

    def _render_dump_done_screen(self, out_file: Path, file_count: int, total_sz: int, copied: bool) -> str:
        rows, cols = get_term_size()
        w = min(max(52, cols - 6), 92)
        pad_x = max(1, (cols - w) // 2 + 1)
        clip_txt = f"{fg(74, 222, 128)}{BOLD}Скопировано в буфер (wl-copy){RESET}" if copied else f"{fg(148, 163, 184)}Не скопировано{RESET}"

        card = [
            f"{fg(74, 222, 128)}{BOLD}╭{'─' * (w - 2)}╮{RESET}",
            fit_or_pad(f"{fg(74, 222, 128)}{BOLD}│ ✓ Дамп успешно собран{RESET}", w - 1) + f"{fg(74, 222, 128)}{BOLD}│{RESET}",
            f"{fg(74, 222, 128)}├{'─' * (w - 2)}┤{RESET}",
            fit_or_pad(f"{fg(74, 222, 128)}│  {fg(148, 163, 184)}Файл         : {fg(248, 250, 252)}{format_path_smart(out_file, w - 20)}{RESET}", w - 1) + f"{fg(74, 222, 128)}│{RESET}",
            fit_or_pad(f"{fg(74, 222, 128)}│  {fg(148, 163, 184)}Файлов       : {fg(250, 204, 21)}{BOLD}{file_count}{RESET}", w - 1) + f"{fg(74, 222, 128)}│{RESET}",
            fit_or_pad(f"{fg(74, 222, 128)}│  {fg(148, 163, 184)}Размер       : {fg(226, 232, 240)}{format_bytes(total_sz)}{RESET}", w - 1) + f"{fg(74, 222, 128)}│{RESET}",
            fit_or_pad(f"{fg(74, 222, 128)}│  {fg(148, 163, 184)}Буфер обмена : {clip_txt}", w - 1) + f"{fg(74, 222, 128)}│{RESET}",
            f"{fg(74, 222, 128)}├{'─' * (w - 2)}┤{RESET}",
            fit_or_pad(
                f"{fg(74, 222, 128)}│  {fg(74, 222, 128)}{BOLD}Enter{RESET} — вернуться в меню выбора   "
                f"{fg(56, 189, 248)}{BOLD}o{RESET} — открыть файл   "
                f"{fg(248, 113, 113)}{BOLD}q{RESET} — выйти",
                w - 1,
            ) + f"{fg(74, 222, 128)}│{RESET}",
            f"{fg(74, 222, 128)}{BOLD}╰{'─' * (w - 2)}╯{RESET}",
        ]
        start_y = max(2, (rows - len(card)) // 2)
        out = [f"{CSI}2J{CSI}H"]
        for i, ln in enumerate(card):
            out.append(f"{CSI}{start_y + i};{pad_x}H{ln}")
        return "".join(out)

    def run_dump_with_animation(self):
        chosen = sorted(self.selected_files, key=lambda p: str(p).lower())
        if not chosen:
            self.set_toast("Не выбрано ни одного файла! Нажми Space или 'm'.")
            return

        dump_dir = get_docs_dump_dir()
        base_name = self.root.name if self.root.name else "root"
        ts = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        out_file = dump_dir / f"{base_name}_{ts}.txt"

        total_steps = len(chosen) + 2
        step = 0
        sys.stdout.write(self._render_dump_progress_screen(out_file, step, total_steps, "Формируем дерево проекта..."))
        sys.stdout.flush()

        tree_lines = self.build_tree_lines(base_name)
        buf = io.StringIO()
        buf.write("=" * 80 + "\n")
        buf.write(f"ДЕРЕВО ПРОЕКТА: {base_name}\n")
        buf.write("=" * 80 + "\n\n")
        buf.write("\n".join(tree_lines))
        buf.write("\n\n\n")
        buf.write("=" * 80 + "\n")
        buf.write("СОДЕРЖИМОЕ ФАЙЛОВ\n")
        buf.write("=" * 80 + "\n\n")

        step = 1
        self.anim_tick += 1
        sys.stdout.write(self._render_dump_progress_screen(out_file, step, total_steps, "Читаем выбранные файлы..."))
        sys.stdout.flush()

        for rel in chosen:
            fpath = rel if rel.is_absolute() else (self.root / rel)
            display_rel = str(rel) if not rel.is_absolute() else os.path.relpath(rel, self.root)
            buf.write("┌" + "─" * 78 + "\n")
            buf.write(f"│ ПУТЬ К ФАЙЛУ: {display_rel}\n")
            buf.write("└" + "─" * 78 + "\n")

            if fpath.suffix.lower() in IMAGE_EXTS:
                sz = fpath.stat().st_size if fpath.exists() else 0
                buf.write(f"[Изображение ({format_bytes(sz)}) — не копируется в текстовый дамп]\n")
            else:
                try:
                    with open(fpath, "r", encoding="utf-8") as src:
                        content = src.read()
                    buf.write(content)
                    if not content.endswith("\n"):
                        buf.write("\n")
                except Exception as exc:
                    buf.write(f"[Ошибка чтения файла: {exc}]\n")
            buf.write("\n" + "=" * 80 + "\n\n")
            step += 1
            if step % 6 == 0 or step == len(chosen) + 1:
                self.anim_tick += 1
                sys.stdout.write(self._render_dump_progress_screen(out_file, step, total_steps, f"Обработано: {display_rel}"))
                sys.stdout.flush()

        final_text = buf.getvalue()
        out_file.write_text(final_text, encoding="utf-8")
        final_bytes = len(final_text.encode("utf-8"))

        copied = False
        wl_copy = shutil.which("wl-copy")
        if wl_copy:
            try:
                subprocess.run([wl_copy], input=final_text.encode("utf-8"), check=True, timeout=3.0)
                copied = True
            except Exception:
                copied = False

        step = total_steps
        sys.stdout.write(self._render_dump_progress_screen(out_file, step, total_steps, "Готово!"))
        sys.stdout.flush()
        time.sleep(0.12)

        # Wait reliably for Enter / o / q using raw select loop
        while True:
            sys.stdout.write(self._render_dump_done_screen(out_file, len(chosen), final_bytes, copied))
            sys.stdout.flush()
            ev = self.read_input_event(timeout=0.25)
            if ev is None:
                continue
            kind, payload = ev
            if kind == "key" and payload == "ENTER":
                sys.stdout.write(f"{CSI}2J{CSI}H")
                sys.stdout.flush()
                self.set_toast(f"Дамп сохранён: {out_file.name}", duration=4.0)
                return
            if kind == "char" and payload.lower() in ("o", "щ"):
                self._open_created_file(out_file)
                self.set_toast(f"Открыт: {out_file.name}", duration=4.0)
                return
            if kind == "char" and payload.lower() in ("q", "й"):
                sys.stdout.write(f"{CSI}?1000l{CSI}?1002l{CSI}?1006l{CSI}?25h{CSI}2J{CSI}H{RESET}")
                sys.stdout.flush()
                sys.exit(0)

    def _compute_widths(self, cols: int) -> tuple[int, int, int]:
        if cols >= 96:
            parent_w = max(16, min(26, int(cols * 0.20)))
            center_w = max(30, min(46, int(cols * 0.34)))
            preview_w = max(24, cols - parent_w - center_w - 2)
            return parent_w, center_w, preview_w
        parent_w = 0
        center_w = max(32, min(cols - 28, int(cols * 0.42)))
        preview_w = max(24, cols - center_w - 1)
        return parent_w, center_w, preview_w

    def _build_full_manual_lines(self) -> list[str]:
        return [
            f"{fg(56, 189, 248)}{BOLD}1. НАВИГАЦИЯ И ОКНА{RESET}",
            f"  {fg(74, 222, 128)}↑ / ↓ , j / k , колесо{RESET}  — движение по списку в центре; колесо справа крутит предпросмотр.",
            f"  {fg(74, 222, 128)}Enter / l / 2x-клик{RESET}      — войти в выбранную папку или подняться по '../'.",
            f"  {fg(74, 222, 128)}Backspace / h / левый клик{RESET} — шаг назад на родительский каталог.",
            f"  {fg(74, 222, 128)}Home / G / End{RESET}          — в начало списка / в конец списка.",
            f"  {fg(74, 222, 128)}[ / ] , PgUp / PgDn{RESET}     — прокрутка текста или архива в правом окне.",
            "",
            f"{fg(56, 189, 248)}{BOLD}2. ВЫБОР ФАЙЛОВ И ПАПОК{RESET}",
            f"  {fg(74, 222, 128)}Space / клик мыши{RESET}       — отметить/снять файл или все подходящие файлы внутри папки.",
            f"  {fg(74, 222, 128)}m{RESET}                         — умный автоподбор исходников по активному пресету (пропускает >256KB и мусор).",
            f"  {fg(74, 222, 128)}x{RESET}                         — отметить все доступные текстовые файлы в текущей папке.",
            f"  {fg(74, 222, 128)}c{RESET}                         — полный сброс выделения (0 файлов).",
            "",
            f"{fg(56, 189, 248)}{BOLD}3. ФИЛЬТР (/) И СКРЫТЫЕ ФАЙЛЫ (a){RESET}",
            f"  {fg(250, 204, 21)}/{RESET} — фильтр в текущей папке. Поддерживает:",
            f"      • обычный текст: {fg(226, 232, 240)}naga{RESET} или {fg(226, 232, 240)}vite{RESET} (ищет подстроку в имени)",
            f"      • маску: {fg(226, 232, 240)}*.html{RESET} или {fg(226, 232, 240)}*build*{RESET}",
            f"      • расширения: {fg(226, 232, 240)}ext:ts,js,css{RESET}",
            f"      • только папки: {fg(226, 232, 240)}dir:src{RESET}",
            f"      • чтобы очистить фильтр: нажми {fg(226, 232, 240)}/{RESET}, сотри строку и нажми {fg(226, 232, 240)}Enter{RESET}.",
            f"  {fg(251, 191, 36)}a{RESET} — переключает показ скрытых файлов (.точки, .github, лок-файлы вроде package-lock.json).",
            f"  {fg(251, 191, 36)}s{RESET} — разрешает/запрещает включение секретных файлов (.env, ключи) в дамп.",
            "",
            f"{fg(56, 189, 248)}{BOLD}4. ПУТЬ, КОРЕНЬ, ПРЕСЕТ И СБОРКА ДАМПА{RESET}",
            f"  {fg(192, 132, 252)}g{RESET} — перейти по указанному пути (например: {fg(226, 232, 240)}~/Projects/TimeHub-Portal-v2{RESET} или {fg(226, 232, 240)}../{RESET}).",
            f"  {fg(192, 132, 252)}f{RESET} — сделать выбранную или текущую папку корнем дампа.",
            f"  {fg(192, 132, 252)}p{RESET} — переключить пресет автоподбора: SMART → TAURI → WEB → RUST → PYTHON.",
            f"  {fg(74, 222, 128)}{BOLD}d{RESET} — собрать дамп в {fg(226, 232, 240)}~/Документы/дамп/{RESET} и скопировать в буфер обмена.",
            f"      После сборки: {fg(74, 222, 128)}Enter{RESET} — назад в выбор, {fg(56, 189, 248)}o{RESET} — открыть файл, {fg(248, 113, 113)}q{RESET} — выход.",
            "",
            f"{fg(148, 163, 184)}Закрыть гайд: F1, ? или Esc. Прокрутка: ↑/↓ или PgUp/PgDn.{RESET}",
        ]

    def render_frame(self) -> str:
        rows, cols = get_term_size()
        if rows < 12 or cols < 60:
            return f"{CSI}H{CSI}2J{fg(250, 204, 21)}{BOLD}Расширь окно терминала (минимум 60x12){RESET}"

        spinner = SPINNER_FRAMES[self.anim_tick % len(SPINNER_FRAMES)]
        selected_count = len(self.selected_files)
        total_bytes = self.total_selected_bytes()
        est_tokens = int(total_bytes / 3.8)

        parent_w, center_w, preview_w = self._compute_widths(cols)

        cwd_short = format_path_smart(self.cwd, max(12, (parent_w + center_w) - 4))
        root_short = format_path_smart(self.root, 20)
        flt_badge = f"  {fg(250, 204, 21)}/{self.filter_query}/{RESET}" if self.filter_query else ""
        hidden_state = "a:все" if self.show_all_files else "a:обычн"
        top_left = fit_or_pad(f"{fg(56, 189, 248)}{BOLD} {spinner} {cwd_short}{RESET}{flt_badge}", max(10, cols - 40))
        top_right = fit_or_pad(
            f"{fg(148, 163, 184)}{hidden_state}  {fg(167, 139, 250)}{BOLD}[{self.preset.upper()}]{RESET}  {fg(148, 163, 184)}root:{fg(226, 232, 240)}{root_short} ",
            40,
            align="right",
        )
        top_bar = f"{bg(22, 27, 36)}{top_left}{top_right}{RESET}"

        list_visible = max(1, rows - 4)

        if self.cursor < self.scroll:
            self.scroll = self.cursor
        elif self.cursor >= self.scroll + list_visible:
            self.scroll = self.cursor - list_visible + 1

        parent_lines: list[str] = []
        if parent_w > 0:
            if self.cwd != Path("/"):
                p_items = self._collect_dir_list(self.cwd.parent, apply_filter=False)
                p_entries = [x for x in p_items if not x["is_parent"]]
                for r_i in range(list_visible):
                    if r_i < len(p_entries):
                        pe = p_entries[r_i]
                        is_cur_dir = pe["path"].resolve() == self.cwd.resolve()
                        icon, (ir, ig, ib) = get_file_icon_and_color(
                            pe["name"], pe["is_dir"], False, pe["is_secret"], pe["is_image"], pe["is_archive"]
                        )
                        p_bg = bg(35, 44, 58) if is_cur_dir else ""
                        p_col = fg(248, 250, 252) if is_cur_dir else fg(148, 163, 184)
                        lbl = f" {p_bg}{fg(ir, ig, ib)}{icon} {p_col}{BOLD if is_cur_dir else ''}{pe['name']}{RESET}"
                        parent_lines.append(fit_or_pad(lbl, parent_w))
                    else:
                        parent_lines.append(fit_or_pad("", parent_w))
            else:
                for r_i in range(list_visible):
                    parent_lines.append(fit_or_pad(f" {fg(71, 85, 105)}/ (корень ФС){RESET}" if r_i == 0 else "", parent_w))

        center_lines: list[str] = []
        for offset in range(list_visible):
            idx = self.scroll + offset
            if idx >= len(self.entries):
                center_lines.append(fit_or_pad("", center_w))
                continue

            entry = self.entries[idx]
            is_cur = idx == self.cursor
            icon, (ir, ig, ib) = get_file_icon_and_color(
                entry["name"],
                entry["is_dir"],
                entry["is_parent"],
                entry["is_secret"],
                entry["is_image"],
                entry["is_archive"],
            )

            if entry["is_parent"]:
                chk = "  "
                name_str = "../"
                badge = ""
                checked = False
            elif entry["is_dir"]:
                st = self.get_dir_selection_state(entry["path"])
                chk = "󰄲 " if st == "on" else ("󰅱 " if st == "partial" else "󰄱 ")
                star = " ★" if is_recommended_item(entry["name"], True) else ""
                rt = " [ROOT]" if entry["path"].resolve() == self.root else ""
                name_str = entry["name"] + "/"
                badge = f"{star}{rt}"
                checked = st == "on"
            else:
                rel = entry["rel"]
                checked = rel in self.selected_files
                chk = "󰄲 " if checked else "󰄱 "
                star = " ★" if is_recommended_item(entry["name"], False) else ""
                if entry["is_secret"]:
                    tag = " [SECRET]"
                elif entry["name"].lower().endswith(".gif"):
                    tag = " [GIF]"
                elif entry["is_image"]:
                    tag = " [IMG]"
                elif entry["is_archive"]:
                    tag = " [ZIP]"
                else:
                    tag = ""
                name_str = entry["name"]
                badge = f"{star}{tag}"

            row_bg = bg(39, 50, 68) if is_cur else ""
            chk_color = fg(74, 222, 128) if checked else fg(100, 116, 139)
            if entry["is_secret"]:
                name_col = fg(248, 113, 113)
            elif checked:
                name_col = fg(74, 222, 128)
            elif is_cur:
                name_col = fg(248, 250, 252)
            else:
                name_col = fg(203, 213, 225)

            prefix = f"{fg(56, 189, 248)}{BOLD}▌{RESET}{row_bg}" if is_cur else f" {row_bg}"
            content = (
                f"{prefix}{chk_color}{chk}{RESET}{row_bg}"
                f"{fg(ir, ig, ib)}{icon} {RESET}{row_bg}"
                f"{name_col}{BOLD if is_cur or entry['is_dir'] else ''}{name_str}{RESET}{row_bg}"
                f"{fg(250, 204, 21)}{badge}{RESET}"
            )
            center_lines.append(fit_or_pad(content, center_w))

        preview_lines: list[str] = []
        if self.entries:
            cur_entry = self.entries[self.cursor]
            if cur_entry["is_parent"]:
                preview_lines.append(f"{fg(125, 211, 252)}{BOLD}󰁝 Родительский каталог{RESET}")
                preview_lines.append(f"{fg(148, 163, 184)}Enter / l — подняться выше.{RESET}")
                preview_lines.append("")
                preview_lines.append(f"  {fg(74, 222, 128)}m{RESET}  — автоподбор кода ({self.preset.upper()})")
                preview_lines.append(f"  {fg(250, 204, 21)}x{RESET}  — отметить файлы в текущей папке")
                preview_lines.append(f"  {fg(248, 113, 113)}c{RESET}  — сбросить выделение")
                preview_lines.append(f"  {fg(56, 189, 248)}/{RESET}  — фильтр (текст, *.ext, ext:..., dir:...)")
                preview_lines.append(f"  {fg(56, 189, 248)}F1{RESET} — полный мануал по программе")
            elif cur_entry["is_dir"]:
                st = self.get_dir_selection_state(cur_entry["path"])
                rec = is_recommended_item(cur_entry["name"], True)
                preview_lines.append(
                    f"{fg(96, 165, 250)}{BOLD}󰉋 {cur_entry['name']}/{RESET}"
                    + (f"  {fg(250, 204, 21)}★{RESET}" if rec else "")
                )
                preview_lines.append(f"{fg(100, 116, 139)}Выбор: {fg(226, 232, 240)}{st.upper()}{RESET}")
                preview_lines.append("")
                sub_items = self._collect_dir_list(cur_entry["path"], apply_filter=False)
                sub_visible = [x for x in sub_items if not x["is_parent"]][: max(1, list_visible - 4)]
                if sub_visible:
                    for se in sub_visible:
                        s_icon, (sr, sg, sb) = get_file_icon_and_color(
                            se["name"], se["is_dir"], False, se["is_secret"], se["is_image"], se["is_archive"]
                        )
                        s_suffix = "/" if se["is_dir"] else ""
                        preview_lines.append(f" {fg(sr, sg, sb)}{s_icon} {fg(203, 213, 225)}{se['name']}{s_suffix}{RESET}")
                else:
                    preview_lines.append(f"{fg(100, 116, 139)}Папка пуста или элементы скрыты.{RESET}")
            else:
                fpath: Path = cur_entry["path"]
                rel: Path = cur_entry["rel"]
                checked = rel in self.selected_files
                status_badge = f"{fg(74, 222, 128)}{BOLD}[В ДАМПЕ]{RESET}" if checked else f"{fg(148, 163, 184)}[НЕ В ДАМПЕ]{RESET}"
                scroll_info = f"  {fg(56, 189, 248)}y:{self.preview_scroll}{RESET}" if self.preview_scroll else ""
                preview_lines.append(
                    f"{fg(248, 250, 252)}{BOLD}{cur_entry['name']}{RESET}  {status_badge}  "
                    f"{fg(250, 204, 21)}{format_bytes(cur_entry['size'])}{RESET}{scroll_info}"
                )

                if cur_entry["is_secret"]:
                    preview_lines.append(f"{fg(248, 113, 113)}{BOLD}⚠️ Секрет: 's' чтобы разрешить .env{RESET}")
                    avail_h = max(1, list_visible - 2)
                else:
                    avail_h = max(1, list_visible - 1)

                if cur_entry["is_image"]:
                    preview_lines.extend(render_image_logo_preview(fpath, preview_w - 2, avail_h, self.anim_tick))
                elif cur_entry["is_archive"]:
                    preview_lines.extend(render_archive_preview_lines(fpath, preview_w - 2, avail_h, self.preview_scroll))
                else:
                    try:
                        with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                            all_lines = f.read().splitlines()
                        start = min(self.preview_scroll, max(0, len(all_lines) - 1)) if all_lines else 0
                        sliced = all_lines[start : start + avail_h]
                        ext = fpath.suffix.lower()
                        for i, ln in enumerate(sliced):
                            line_no = f"{fg(71, 85, 105)}{start + i + 1:>4} │ {RESET}"
                            preview_lines.append(f"{line_no}{highlight_code_line(ln, ext, self.preview_hscroll)}")
                    except Exception as exc:
                        preview_lines.append(f"{fg(248, 113, 113)}Ошибка чтения: {exc}{RESET}")

        while len(preview_lines) < list_visible:
            preview_lines.append("")
        preview_lines = preview_lines[:list_visible]

        body_out: list[str] = []
        for r_idx in range(list_visible):
            c_cell = center_lines[r_idx] if r_idx < len(center_lines) else fit_or_pad("", center_w)
            r_cell = fit_or_pad(" " + preview_lines[r_idx], preview_w)
            if parent_w > 0:
                p_cell = parent_lines[r_idx] if r_idx < len(parent_lines) else fit_or_pad("", parent_w)
                body_out.append(f"{p_cell}{fg(40, 50, 68)}│{RESET}{c_cell}{fg(51, 65, 85)}│{RESET}{r_cell}")
            else:
                body_out.append(f"{c_cell}{fg(51, 65, 85)}│{RESET}{r_cell}")

        if self.input_mode == "filter":
            notice_text = (
                f"{fg(250, 204, 21)}{BOLD}/ Фильтр: {self.input_buffer}█{RESET}  "
                f"{fg(148, 163, 184)}(текст, *.ext, ext:ts,js, dir:src • Enter — применить, Esc — отмена){RESET}"
            )
        elif self.input_mode == "goto":
            notice_text = (
                f"{fg(56, 189, 248)}{BOLD}g Путь: {self.input_buffer}█{RESET}  "
                f"{fg(148, 163, 184)}(~/..., ../ или полный путь • Enter — открыть, Esc — отмена){RESET}"
            )
        else:
            if time.monotonic() > self.toast_until:
                hid_lbl = "ВКЛ (.точки/локи видны)" if self.show_all_files else "ВЫКЛ (.точки/локи скрыты)"
                flt_lbl = f" /{self.filter_query}/" if self.filter_query else " нет"
                self.status_msg = f"Фильтр:{flt_lbl} • a: скрытые [{hid_lbl}] • F1/?: полный гайд"
            notice_text = f"{fg(125, 211, 252)}● {fg(226, 232, 240)}{self.status_msg}{RESET}"
        notice_bar = f"{bg(18, 22, 30)}{fit_or_pad(' ' + notice_text, cols)}{RESET}"

        legend_items = (
            f"{fg(74, 222, 128)}Space{RESET}:выбор  "
            f"{fg(74, 222, 128)}m{RESET}:код  "
            f"{fg(250, 204, 21)}x{RESET}:папка  "
            f"{fg(248, 113, 113)}c{RESET}:сброс  "
            f"{fg(56, 189, 248)}/{RESET}:фильтр  "
            f"{fg(56, 189, 248)}g{RESET}:путь  "
            f"{fg(192, 132, 252)}f{RESET}:корень  "
            f"{fg(192, 132, 252)}p{RESET}:пресет  "
            f"{fg(251, 191, 36)}s{RESET}:.env  "
            f"{fg(251, 191, 36)}a{RESET}:скрытые  "
            f"{fg(74, 222, 128)}{BOLD}d{RESET}:дамп  "
            f"{fg(56, 189, 248)}F1/?{RESET}:гайд  "
            f"{fg(248, 113, 113)}q{RESET}:выход"
        )
        legend_bar = f"{bg(26, 31, 41)}{fit_or_pad(' ' + legend_items, cols)}{RESET}"

        warn_txt = f"  {fg(251, 191, 36)}{BOLD}⚠️ БОЛЬШОЙ ДАМП{RESET}" if total_bytes > 512 * 1024 else ""
        stats_part = (
            f"{fg(74, 222, 128)}{BOLD}󰄲 Выбрано: {selected_count}{RESET}  "
            f"{fg(148, 163, 184)}({format_bytes(total_bytes)} · ~{est_tokens} токенов){warn_txt}"
        )
        bot_left = fit_or_pad(" " + stats_part, max(10, cols - 16))
        bot_right = fit_or_pad(f"{fg(148, 163, 184)}{self.cursor + 1}/{max(1, len(self.entries))} ", 16, align="right")
        bottom_bar = f"{bg(22, 27, 36)}{bot_left}{bot_right}{RESET}"

        overlay_seq = ""
        if self.show_help and rows >= 14 and cols >= 64:
            box_w = min(cols - 4, 98)
            box_h = min(rows - 4, 26)
            bx = (cols - box_w) // 2 + 1
            by = (rows - box_h) // 2 + 1
            manual_lines = self._build_full_manual_lines()
            inner_h = max(1, box_h - 2)
            max_sc = max(0, len(manual_lines) - inner_h)
            self.help_scroll = max(0, min(self.help_scroll, max_sc))
            visible_manual = manual_lines[self.help_scroll : self.help_scroll + inner_h]

            ov_parts = []
            header_txt = fit_or_pad(
                f" {fg(56, 189, 248)}{BOLD}ПОЛНЫЙ МАНУАЛ — DUMP TUI{RESET}  {fg(148, 163, 184)}(↑/↓ — скролл • F1 / ? / Esc — закрыть){RESET}",
                box_w,
            )
            ov_parts.append(f"{CSI}{by};{bx}H{bg(30, 41, 59)}{header_txt}{RESET}")

            for i in range(inner_h):
                line_raw = visible_manual[i] if i < len(visible_manual) else ""
                row_txt = fit_or_pad(" " + line_raw, box_w)
                ov_parts.append(f"{CSI}{by + 1 + i};{bx}H{bg(15, 23, 42)}{row_txt}{RESET}")

            footer_txt = fit_or_pad(
                f" {fg(148, 163, 184)}Строки {self.help_scroll + 1}..{min(len(manual_lines), self.help_scroll + inner_h)} из {len(manual_lines)}{RESET}",
                box_w,
            )
            ov_parts.append(f"{CSI}{by + box_h - 1};{bx}H{bg(22, 27, 36)}{footer_txt}{RESET}")
            overlay_seq = "".join(ov_parts)

        return (
            f"{CSI}H{top_bar}\r\n"
            + "\r\n".join(body_out)
            + f"\r\n{notice_bar}\r\n{legend_bar}\r\n{bottom_bar}{overlay_seq}"
        )

    def read_input_event(self, timeout: float = 0.08):
        rlist, _, _ = select.select([sys.stdin.fileno()], [], [], timeout)
        if not rlist:
            return None

        data = os.read(sys.stdin.fileno(), 128)
        if not data:
            return None

        text = data.decode("utf-8", errors="ignore")

        if text.startswith("\x1b[<"):
            end_idx = max(text.find("M"), text.find("m"))
            if end_idx != -1:
                seq = text[3:end_idx]
                is_release = text[end_idx] == "m"
                parts = seq.split(";")
                if len(parts) == 3:
                    try:
                        btn = int(parts[0])
                        mx = int(parts[1]) - 1
                        my = int(parts[2]) - 1
                        return ("mouse", (btn, mx, my, is_release))
                    except ValueError:
                        pass
            return None

        if text.startswith("\x1b"):
            if text == "\x1b[A":
                return ("key", "UP")
            if text == "\x1b[B":
                return ("key", "DOWN")
            if text == "\x1b[C":
                return ("key", "RIGHT")
            if text == "\x1b[D":
                return ("key", "LEFT")
            if text == "\x1b[5~":
                return ("key", "PGUP")
            if text == "\x1b[6~":
                return ("key", "PGDN")
            if text == "\x1b[H":
                return ("key", "HOME")
            if text == "\x1b[F":
                return ("key", "END")
            if text in ("\x1bOP", "\x1b[11~"):
                return ("key", "HELP")
            if text == "\x1b":
                return ("key", "ESC")
            return None

        if text in ("\r", "\n"):
            return ("key", "ENTER")
        if text in ("\x7f", "\x08"):
            return ("key", "BACKSPACE")

        ch = text[0]
        if ch.isprintable():
            return ("char", ch)
        return None

    def go_parent_dir(self):
        if self.cwd == Path("/"):
            return
        prev = self.cwd
        self.cwd = self.cwd.parent
        self.refresh_dir_entries()
        for i, e in enumerate(self.entries):
            if e["path"] == prev:
                self.cursor = i
                break

    def handle_mouse(self, btn: int, mx: int, my: int, is_release: bool):
        rows, cols = get_term_size()
        parent_w, center_w, _ = self._compute_widths(cols)
        center_start_x = parent_w + (1 if parent_w > 0 else 0)
        center_end_x = center_start_x + center_w
        body_start_y = 1
        body_end_y = rows - 3

        if self.show_help:
            if not is_release and btn == 64:
                self.help_scroll = max(0, self.help_scroll - 3)
            elif not is_release and btn == 65:
                self.help_scroll += 3
            return

        if btn == 64:
            if mx >= center_end_x:
                self.preview_scroll = max(0, self.preview_scroll - 3)
            elif self.cursor > 0:
                self.cursor -= 1
                self.preview_scroll = 0
                self.preview_hscroll = 0
            return
        if btn == 65:
            if mx >= center_end_x:
                self.preview_scroll += 3
            elif self.cursor < len(self.entries) - 1:
                self.cursor += 1
                self.preview_scroll = 0
                self.preview_hscroll = 0
            return

        if not is_release and btn == 0 and body_start_y <= my < body_end_y:
            if parent_w > 0 and mx < parent_w:
                self.go_parent_dir()
                return
            if center_start_x <= mx < center_end_x:
                clicked_idx = self.scroll + (my - body_start_y)
                if 0 <= clicked_idx < len(self.entries):
                    prev_cursor = self.cursor
                    self.cursor = clicked_idx
                    self.preview_scroll = 0
                    self.preview_hscroll = 0
                    entry = self.entries[self.cursor]
                    if prev_cursor == clicked_idx and (entry["is_parent"] or entry["is_dir"]):
                        self.cwd = entry["path"]
                        self.cursor = 0
                        self.refresh_dir_entries()
                    else:
                        self.toggle_entry(entry)

    def handle_input_mode(self, kind: str, val: str) -> bool:
        if kind == "key" and val == "ESC":
            self.input_mode = None
            self.input_buffer = ""
            return True
        if kind == "key" and val == "ENTER":
            raw_q = self.input_buffer.strip()
            mode = self.input_mode
            self.input_mode = None
            self.input_buffer = ""
            if mode == "filter":
                self.filter_query = raw_q
                self.cursor = 0
                self.refresh_dir_entries()
                if raw_q:
                    found = max(0, len(self.entries) - (1 if self.entries and self.entries[0]["is_parent"] else 0))
                    self.set_toast(f"Фильтр '{raw_q}': найдено {found} эл.")
                else:
                    self.set_toast("Фильтр сброшен — показаны все элементы папки")
            elif mode == "goto" and raw_q:
                target = Path(os.path.expanduser(raw_q))
                if not target.is_absolute():
                    target = self.cwd / target
                if target.exists() and target.is_dir():
                    self.cwd = target.resolve()
                    self.cursor = 0
                    self.refresh_dir_entries()
                    self.set_toast(f"Открыта папка: {format_path_smart(self.cwd, 40)}")
                else:
                    self.set_toast(f"Папка не найдена: {raw_q}")
            return True
        if kind == "key" and val == "BACKSPACE":
            self.input_buffer = self.input_buffer[:-1]
            return True
        if kind == "char" and len(val) == 1 and val.isprintable():
            self.input_buffer += val
            return True
        return True

    def run(self):
        with RawTerminal():
            sys.stdout.write(f"{CSI}2J{CSI}H")
            last_anim = 0.0
            dirty = True

            while True:
                now = time.monotonic()
                if now - last_anim >= 0.25:
                    self.anim_tick += 1
                    last_anim = now
                    dirty = True

                if dirty:
                    sys.stdout.write(self.render_frame())
                    sys.stdout.flush()
                    dirty = False

                ev = self.read_input_event(timeout=0.06)
                if ev is None:
                    continue

                kind, payload = ev
                if kind == "mouse":
                    btn, mx, my, is_rel = payload
                    self.handle_mouse(btn, mx, my, is_rel)
                    dirty = True
                    continue

                if self.input_mode is not None:
                    self.handle_input_mode(kind, payload)
                    dirty = True
                    continue

                if (kind == "key" and payload == "HELP") or (kind == "char" and payload == "?"):
                    self.show_help = not self.show_help
                    self.help_scroll = 0
                    dirty = True
                    continue

                if self.show_help:
                    if (kind == "key" and payload in ("ESC", "HELP")) or (kind == "char" and payload in ("q", "й", "?")):
                        self.show_help = False
                        dirty = True
                    elif (kind == "key" and payload == "DOWN") or (kind == "char" and payload.lower() in ("j", "о")):
                        self.help_scroll += 1
                        dirty = True
                    elif (kind == "key" and payload == "UP") or (kind == "char" and payload.lower() in ("k", "л")):
                        self.help_scroll = max(0, self.help_scroll - 1)
                        dirty = True
                    elif kind == "key" and payload == "PGDN":
                        self.help_scroll += 8
                        dirty = True
                    elif kind == "key" and payload == "PGUP":
                        self.help_scroll = max(0, self.help_scroll - 8)
                        dirty = True
                    continue

                c_low = payload.lower() if kind == "char" else ""

                if kind == "char" and payload == "G":
                    if self.entries:
                        self.cursor = len(self.entries) - 1
                        self.preview_scroll = 0
                        dirty = True
                elif kind == "key" and payload == "HOME":
                    self.cursor = 0
                    self.preview_scroll = 0
                    dirty = True
                elif kind == "key" and payload == "END":
                    if self.entries:
                        self.cursor = len(self.entries) - 1
                        self.preview_scroll = 0
                        dirty = True
                elif kind == "char" and c_low in ("q", "й"):
                    break
                elif (kind == "key" and payload == "UP") or (kind == "char" and c_low in ("k", "л")):
                    if self.cursor > 0:
                        self.cursor -= 1
                        self.preview_scroll = 0
                        self.preview_hscroll = 0
                        dirty = True
                elif (kind == "key" and payload == "DOWN") or (kind == "char" and c_low in ("j", "о")):
                    if self.cursor < len(self.entries) - 1:
                        self.cursor += 1
                        self.preview_scroll = 0
                        self.preview_hscroll = 0
                        dirty = True
                elif (kind == "key" and payload == "PGDN") or (kind == "char" and c_low in ("]", "ъ")):
                    self.preview_scroll += 8
                    dirty = True
                elif (kind == "key" and payload == "PGUP") or (kind == "char" and c_low in ("[", "х")):
                    self.preview_scroll = max(0, self.preview_scroll - 8)
                    dirty = True
                elif (kind == "key" and payload in ("ENTER", "RIGHT")) or (kind == "char" and c_low in ("l", "д")):
                    if self.entries:
                        entry = self.entries[self.cursor]
                        if entry["is_parent"] or entry["is_dir"]:
                            self.cwd = entry["path"]
                            self.cursor = 0
                            self.refresh_dir_entries()
                            dirty = True
                elif (kind == "key" and payload in ("BACKSPACE", "LEFT")) or (kind == "char" and c_low in ("h", "р")):
                    self.go_parent_dir()
                    dirty = True
                elif kind == "char" and c_low in ("/", "а"):
                    self.input_mode = "filter"
                    self.input_buffer = self.filter_query
                    dirty = True
                elif kind == "char" and c_low in ("g", "п"):
                    self.input_mode = "goto"
                    self.input_buffer = str(self.cwd)
                    dirty = True
                elif kind == "char" and c_low in ("f", "ц"):
                    if self.entries:
                        entry = self.entries[self.cursor]
                        if entry["is_dir"] and not entry["is_parent"]:
                            self.set_root_folder(entry["path"])
                        else:
                            self.set_root_folder(self.cwd)
                        dirty = True
                elif kind == "char" and payload == " ":
                    if self.entries:
                        self.toggle_entry(self.entries[self.cursor])
                        dirty = True
                elif kind == "char" and c_low in ("m", "ь"):
                    self.select_recommended_code_async()
                    dirty = True
                elif kind == "char" and c_low in ("x", "ч"):
                    self.select_all_visible()
                    dirty = True
                elif kind == "char" and c_low in ("c", "с"):
                    self.clear_selection()
                    dirty = True
                elif kind == "char" and c_low in ("d", "в"):
                    self.run_dump_with_animation()
                    dirty = True
                elif kind == "char" and c_low in ("p", "з"):
                    self.cycle_preset()
                    dirty = True
                elif kind == "char" and c_low in ("s", "ы"):
                    self.toggle_secrets()
                    dirty = True
                elif kind == "char" and c_low in ("a", "ф"):
                    self.toggle_all_hidden_files()
                    dirty = True


def main():
    arg_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    if not arg_path.exists() or not arg_path.is_dir():
        print(f"Папка не найдена: {arg_path}", file=sys.stderr)
        sys.exit(1)

    app = DumpYaziStudio(arg_path)
    try:
        app.run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
