from external_drives import attach_external_drive_support, resolve_scope_roots
import ctypes
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import winreg
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk
from send2trash import send2trash
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

try:
    from PIL import Image, ExifTags
except ImportError:
    Image = None

try:
    import mutagen
except ImportError:
    mutagen = None

try:
    import pymupdf
except ImportError:
    try:
        import fitz as pymupdf
    except ImportError:
        pymupdf = None

try:
    import docx
except ImportError:
    docx = None

ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")

APP_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "FileAssistant"
APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_FILE = APP_DATA_DIR / "undo_history.json"

TEMP_EXTENSIONS = {".tmp", ".crdownload", ".part", ".opdownload", ".download"}

TOP_CATEGORIES = {
    "Documents": {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".txt", ".md", ".csv", ".rtf", ".odt", ".odp", ".ods"},
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp", ".heic", ".ico", ".tiff"},
    "Videos": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".flv", ".m4v"},
    "Audio": {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".wma", ".opus"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"},
    "Installers": {".exe", ".msi", ".msix"},
    "Code": {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".sql", ".cpp", ".c", ".h", ".java", ".cs", ".ps1"},
}

SUBCATEGORY_PRESETS = {
    "All Files": [
        ("All Files", None),
    ],
    "Videos": [
        ("All Videos", None),
        ("MP4 (.mp4)", {".mp4", ".m4v"}),
        ("MKV (.mkv)", {".mkv"}),
        ("MOV (.mov)", {".mov"}),
        ("AVI / WEBM / WMV", {".avi", ".webm", ".wmv", ".flv"}),
    ],
    "Documents": [
        ("All Documents", None),
        ("PDF (.pdf)", {".pdf"}),
        ("PowerPoint (.ppt, .pptx)", {".ppt", ".pptx", ".odp"}),
        ("Word (.doc, .docx)", {".doc", ".docx", ".rtf", ".odt"}),
        ("Spreadsheets (.xlsx, .xls, .csv)", {".xlsx", ".xls", ".csv", ".ods"}),
        ("Text & Markdown (.txt, .md)", {".txt", ".md"}),
    ],
    "Images": [
        ("All Images", None),
        ("JPG / JPEG", {".jpg", ".jpeg"}),
        ("PNG (.png)", {".png"}),
        ("WEBP / GIF", {".webp", ".gif"}),
        ("SVG / BMP / HEIC", {".svg", ".bmp", ".heic", ".ico", ".tiff"}),
    ],
    "Audio": [
        ("All Audio", None),
        ("MP3 (.mp3)", {".mp3"}),
        ("M4A / AAC", {".m4a", ".aac"}),
        ("WAV / FLAC / OGG", {".wav", ".flac", ".ogg", ".wma", ".opus"}),
    ],
    "Archives": [
        ("All Archives", None),
        ("ZIP (.zip)", {".zip"}),
        ("RAR / 7Z", {".rar", ".7z"}),
        ("TAR / GZ", {".tar", ".gz", ".bz2"}),
    ],
    "Installers": [
        ("All Installers", None),
        ("EXE (.exe)", {".exe"}),
        ("MSI / MSIX", {".msi", ".msix"}),
    ],
    "Code": [
        ("All Code", None),
        ("Python (.py)", {".py"}),
        ("Web (.html, .css, .js, .ts)", {".html", ".css", ".js", ".ts", ".tsx", ".jsx"}),
        ("Data & Config (.json, .sql)", {".json", ".sql"}),
        ("C / C++ / Java / C#", {".c", ".cpp", ".h", ".java", ".cs"}),
    ],
}

SKIP_SCAN_DIRS = {
    "windows", "program files", "program files (x86)", "programdata",
    "$recycle.bin", "system volume information", "recovery", "perflogs",
    "appdata", ".venv", "venv", "node_modules", ".git", "__pycache__",
    ".gradle", ".npm", ".cache", "site-packages",
}

COMMON_SCREEN_SIZES = {
    (1920, 1080), (1080, 1920), (1366, 768), (1536, 864), (1440, 900),
    (1600, 900), (2560, 1440), (2560, 1600), (1600, 2560), (3840, 2160),
    (1080, 2400), (2400, 1080), (1080, 2340), (1280, 720), (1280, 800),
}

DOC_RULES = [
    ("Thesis_&_Capstone", [
        "redstoneer", "fml", "follow-me-light", "pedestrian", "rpi-shield",
        "oral-defense", "chapter-defense", "chapter1-3", "chapter4",
        "conceptpaper", "concept-paper", "proposal compliance", "thesis",
        "parseal", "scriptiy", "scripity", "makagraduate",
    ]),
    ("Taiwan_&_Mandarin", [
        "華語", "新生入台", "正修", "簡答題庫", "英语", "intense",
        "taiwan", "mandarin", "visa_application", "t1503511", "柯亞哲",
    ]),
    ("OJT_&_Internship", [
        "cpeojt", "dtr", "ireply", "training_bond", "on-the-job",
        "pledge of good conduct", "misdemeanor penalty", "parent's consent",
        "parents-consent", "parental-consent", "city engineer",
    ]),
    ("Semiconductor_&_VLSI", [
        "doping", "diffusion", "ionimplantation", "ion implantation", "etching",
        "semicon", "plummergriffin", "vlsi", "nanocomposite", "pvd",
    ]),
    ("CpE_Labs_&_Reviewers", [
        "cpearo", "cpeds1", "cpeems", "cpegis2", "cpemic", "qgis", "endiff",
        "esp32", "micropython", "convolution", "fourier", "laplace",
        "differential equations", "netsapiens", "voip", "yealink",
        "smart home security", "ledarray", "greenhouse", "lab 2", "lab 3", "lab 5",
    ]),
    ("Career_&_Personal_IDs", [
        "resume", "cv", "parents-id", "pcso", "graduation", "waiver",
        "quitclaim", "typing certification", "application letter",
        "reliabilitycalculator", "profile",
    ]),
    ("Client_&_VA_Work", [
        "lead magnet", "star network", "tags management", "deliverables",
        "export_contacts", "done-report", "companyprofile", "responsive---",
        "competitor  research", "doing time", "brochure",
    ]),
]


def format_size(num_bytes: int) -> str:
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{num_bytes} B"


def format_duration(seconds: float) -> str:
    total = int(seconds)
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def get_windows_drives() -> list[Path]:
    drives: list[Path] = []
    try:
        bitmask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if bitmask & (1 << i):
                letter = f"{chr(65 + i)}:\\"
                dtype = ctypes.windll.kernel32.GetDriveTypeW(letter)
                if dtype in (2, 3):  # Removable or Fixed local drive
                    drives.append(Path(letter))
    except Exception:
        drives = [Path("C:\\")]
    return drives or [Path("C:\\")]


def unique_destination(dest_dir: Path, filename: str) -> Path:
    candidate = dest_dir / filename
    if not candidate.exists():
        return candidate
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    counter = 1
    while True:
        candidate = dest_dir / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def load_history() -> list[dict]:
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def save_history(records: list[dict]) -> None:
    HISTORY_FILE.write_text(json.dumps(records[-500:], indent=2), encoding="utf-8")


def extract_doc_preview(file_path: Path, max_chars: int = 700) -> str:
    ext = file_path.suffix.lower()
    try:
        if ext == ".pdf" and pymupdf is not None:
            with pymupdf.open(str(file_path)) as doc:
                if len(doc) > 0:
                    return doc[0].get_text("text")[:max_chars].lower()
        elif ext == ".docx" and docx is not None:
            d = docx.Document(str(file_path))
            text = " ".join(p.text for p in d.paragraphs[:15])
            return text[:max_chars].lower()
        elif ext in {".txt", ".md", ".csv"}:
            return file_path.read_text(encoding="utf-8", errors="ignore")[:max_chars].lower()
    except Exception:
        pass
    return ""


def inspect_file_metadata(file_path: Path) -> str:
    if not file_path.exists():
        return "File no longer exists on disk."
    st = file_path.stat()
    ext = file_path.suffix.lower()
    lines = [
        f"File Name:   {file_path.name}",
        f"Location:    {file_path.parent}",
        f"Full Path:   {file_path}",
        f"Extension:   {ext or '(none)'}",
        f"File Size:   {format_size(st.st_size)} ({st.st_size:,} bytes)",
        f"Created:     {datetime.datetime.fromtimestamp(st.st_ctime):%Y-%m-%d %H:%M:%S}",
        f"Modified:    {datetime.datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M:%S}",
        f"Accessed:    {datetime.datetime.fromtimestamp(st.st_atime):%Y-%m-%d %H:%M:%S}",
    ]

    if ext == ".pdf" and pymupdf is not None:
        try:
            with pymupdf.open(str(file_path)) as doc:
                title = (doc.metadata or {}).get("title") or "(none)"
                author = (doc.metadata or {}).get("author") or "(none)"
                lines.append(f"PDF Pages:   {len(doc)}")
                lines.append(f"PDF Title:   {title}")
                lines.append(f"PDF Author:  {author}")
        except Exception:
            pass
    elif ext == ".docx" and docx is not None:
        try:
            d = docx.Document(str(file_path))
            lines.append(f"Paragraphs:  {len(d.paragraphs)}")
            lines.append(f"Tables:      {len(d.tables)}")
        except Exception:
            pass
    elif ext in TOP_CATEGORIES["Images"] and Image is not None:
        try:
            with Image.open(file_path) as img:
                lines.append(f"Dimensions:  {img.width} x {img.height} px ({img.mode})")
                exif = img.getexif()
                if exif:
                    for tid, val in exif.items():
                        tname = ExifTags.TAGS.get(tid, "")
                        if tname in ("Make", "Model", "DateTimeOriginal") and val:
                            lines.append(f"EXIF {tname}: {val}")
        except Exception:
            pass
    elif ext in (TOP_CATEGORIES["Audio"] | TOP_CATEGORIES["Videos"]) and mutagen is not None:
        try:
            media = mutagen.File(str(file_path))
            if media is not None and getattr(media, "info", None):
                length = getattr(media.info, "length", 0) or 0
                bitrate = getattr(media.info, "bitrate", 0) or 0
                channels = getattr(media.info, "channels", None)
                if length:
                    lines.append(f"Duration:    {format_duration(length)}")
                if bitrate:
                    lines.append(f"Bitrate:     {bitrate // 1000} kbps")
                if channels:
                    lines.append(f"Channels:    {channels}")
        except Exception:
            pass

    return "\n".join(lines)


def classify_document(file_path: Path) -> str:
    name_lower = file_path.name.lower()
    for folder, keywords in DOC_RULES:
        if any(kw in name_lower for kw in keywords):
            return folder
    content = extract_doc_preview(file_path)
    if content:
        for folder, keywords in DOC_RULES:
            if any(kw in content for kw in keywords):
                return folder
    return "General_Documents"


def classify_image(file_path: Path) -> str:
    name = file_path.name
    name_lower = name.lower()

    if name_lower.startswith(("screenshot", "temp_screenshot", "capture", "snip")):
        return "Screenshots"
    if name_lower.startswith("gemini_generated_image"):
        return "AI_Generated"
    if re.match(r"^\d+_\d+_\d+_n(\s*\(\d+\))?\.(jpg|jpeg|png|webp)$", name_lower):
        return "Social_Media_Downloads"
    if any(k in name_lower for k in ("certificate", "toeic", "cert of enrolment", "barong")):
        return "Certificates_&_IDs"
    if any(k in name_lower for k in ("qrcode_", "lead magnet", "banner", "logo", "untitled design", "doneverse")):
        return "Design_&_Web_Assets"

    year_found = None
    has_camera_exif = False
    is_screen_dim = False
    software_tag = ""

    if Image is not None and file_path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
        try:
            with Image.open(file_path) as img:
                w, h = img.size
                if (w, h) in COMMON_SCREEN_SIZES:
                    is_screen_dim = True
                info_str = str(img.info).lower()
                if any(ai in info_str for ai in ("midjourney", "stable diffusion", "dall-e", "comfyui", "gemini")):
                    return "AI_Generated"
                exif = img.getexif()
                if exif:
                    for tag_id, val in exif.items():
                        tag_name = ExifTags.TAGS.get(tag_id, "")
                        if tag_name in ("Make", "Model") and val:
                            has_camera_exif = True
                        if tag_name == "Software" and val:
                            software_tag = str(val).lower()
                        if tag_name in ("DateTimeOriginal", "DateTime") and val:
                            m = re.match(r"^(20\d{2})", str(val))
                            if m:
                                year_found = m.group(1)
        except Exception:
            pass

    if "screenshot" in software_tag or (not has_camera_exif and is_screen_dim and file_path.suffix.lower() == ".png"):
        return "Screenshots"

    if not year_found:
        m = re.search(r"(202\d)", name)
        if m:
            year_found = m.group(1)

    if has_camera_exif or name_lower.startswith(("img_", "pxl_", "dsc", "202")):
        yr = year_found or time.strftime("%Y", time.localtime(file_path.stat().st_mtime))
        return str(Path("Camera_Photos") / yr)

    return "Other_Images"


def classify_audio(file_path: Path) -> str:
    name_lower = file_path.name.lower()
    if any(k in name_lower for k in ("class", "masterclass", "lecture", "mandarin", "lesson")):
        return "Lectures_&_Classes"
    if any(k in name_lower for k in ("recording", "voice", "memo", "ptt", "audio_")):
        return "Voice_Recordings"

    if mutagen is not None:
        try:
            audio = mutagen.File(str(file_path))
            if audio is not None:
                length = getattr(audio.info, "length", 0) or 0
                channels = getattr(audio.info, "channels", 2) or 2
                tags = getattr(audio, "tags", None)
                has_music_tags = False
                if tags:
                    keys = {str(k).lower() for k in tags.keys()}
                    if any(t in keys for t in ("artist", "album", "tpe1", "talb", "\xa9art", "\xa9alb")):
                        has_music_tags = True
                if has_music_tags:
                    return "Music"
                if length > 420:
                    return "Lectures_&_Classes"
                if channels == 1:
                    return "Voice_Recordings"
        except Exception:
            pass

    if " - " in file_path.stem:
        return "Music"
    return "Other_Audio"


def classify_video(file_path: Path) -> str:
    name_lower = file_path.name.lower()
    if any(k in name_lower for k in ("official video", "official music video", "official mv")):
        return "Music_Videos"
    if any(k in name_lower for k in ("vlsi", "ktu", "diffusion", "ion implant", "masterclass", "classroom_survival")):
        return "Courses_&_Lectures"
    if any(k in name_lower for k in ("google meet", "raw video", "presentation", "recording")):
        return "Meetings_&_Recordings"
    return "Other_Videos"


def classify_other(file_path: Path) -> str:
    ext = file_path.suffix.lower()
    if ext == ".torrent":
        return "Torrents"
    if ext in {".skp", ".stl", ".obj", ".blend"}:
        return "3D_Models"
    if ext in {".iso", ".bin", ".uf2", ".img"}:
        return "Firmware_&_Disk_Images"
    if ext in {".htm", ".html", ".mhtml"}:
        return "Saved_Webpages"
    return "Misc_Other"


def get_top_category(extension: str) -> str:
    ext = extension.lower()
    for folder, extensions in TOP_CATEGORIES.items():
        if ext in extensions:
            return folder
    return "Other"


def get_contextual_subfolder(parent_dir: Path, file_path: Path) -> str:
    parent_name = parent_dir.name.lower()
    if parent_name == "documents":
        return classify_document(file_path)
    if parent_name == "images":
        return classify_image(file_path)
    if parent_name == "audio":
        return classify_audio(file_path)
    if parent_name == "videos":
        return classify_video(file_path)
    if parent_name == "other":
        return classify_other(file_path)
    return get_top_category(file_path.suffix)


class FolderWatchHandler(FileSystemEventHandler):
    def __init__(self, app_callback):
        super().__init__()
        self.app_callback = app_callback

    def on_created(self, event):
        if not event.is_directory:
            self.app_callback(Path(event.src_path))

    def on_moved(self, event):
        if not event.is_directory:
            self.app_callback(Path(event.dest_path))


class FileAssistantApp(ctk.CTk):
    def __init__(self, initial_dir: str | None = None):
        super().__init__()
        self.title("File Assistant — Windows 11")
        self.geometry("1120x680")
        self.minsize(940, 560)

        default_path = initial_dir if initial_dir and Path(initial_dir).is_dir() else str(Path.home() / "Downloads")
        self.target_dir = ctk.StringVar(value=default_path)
        self.deep_sort_var = ctk.BooleanVar(value=True)
        self.observer: Observer | None = None
        self.watching = False
        self.duplicate_groups: list[list[Path]] = []

        # Device Puller state
        self.pulled_index: list[dict] = []
        self.filtered_items: list[dict] = []
        self.pull_scope = ctk.StringVar(value="User Folders (Fast)")
        self.pull_category = ctk.StringVar(value="Videos")
        self.pull_subcat = ctk.StringVar(value="All Videos")
        self.pull_search = ctk.StringVar(value="")
        self.pull_sort = ctk.StringVar(value="Newest First")
        self.popout_win: ctk.CTkToplevel | None = None
        self.popout_tree: ttk.Treeview | None = None

        self._configure_treeview_style()
        self._build_ui()
        attach_external_drive_support(self)
        # Run initial fast pull of User Folders in background
        self.after(200, self._scan_device_files_async)

    def _configure_treeview_style(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        is_dark = ctk.get_appearance_mode().lower() == "dark"
        bg = "#1e1e1e" if is_dark else "#ffffff"
        fg = "#f0f0f0" if is_dark else "#1a1a1a"
        head_bg = "#2b2b2b" if is_dark else "#e9ecef"
        sel_bg = "#1f6aa5"

        style.configure(
            "Win11.Treeview",
            background=bg,
            foreground=fg,
            fieldbackground=bg,
            rowheight=28,
            borderwidth=0,
            font=("Segoe UI", 10),
        )
        style.configure(
            "Win11.Treeview.Heading",
            background=head_bg,
            foreground=fg,
            relief="flat",
            font=("Segoe UI", 10, "bold"),
        )
        style.map("Win11.Treeview", background=[("selected", sel_bg)], foreground=[("selected", "#ffffff")])

    def _build_ui(self):
        top_frame = ctk.CTkFrame(self)
        top_frame.pack(fill="x", padx=16, pady=(14, 6))

        ctk.CTkLabel(top_frame, text="Target Folder:", font=ctk.CTkFont(weight="bold")).pack(
            side="left", padx=(12, 8), pady=10
        )
        ctk.CTkEntry(top_frame, textvariable=self.target_dir, width=460).pack(
            side="left", fill="x", expand=True, padx=4, pady=10
        )
        ctk.CTkButton(top_frame, text="Browse", width=85, command=self._choose_folder).pack(
            side="left", padx=4, pady=10
        )
        ctk.CTkButton(
            top_frame,
            text="+ Explorer Menu",
            width=125,
            fg_color="#455a64",
            hover_color="#263238",
            command=self._register_explorer_context_menu,
        ).pack(side="left", padx=(4, 12), pady=10)

        self.tabs = ctk.CTkTabview(self)
        self.tabs.pack(fill="both", expand=True, padx=16, pady=(4, 14))
        self.tab_pull = self.tabs.add("Device File Puller")
        self.tab_org = self.tabs.add("Smart Organizer")
        self.tab_dup = self.tabs.add("Duplicate Cleaner")

        self._build_puller_tab()
        self._build_organizer_tab()
        self._build_duplicate_tab()

    # -------------------- TAB 1: DEVICE FILE PULLER --------------------
    def _build_puller_tab(self):
        container = ctk.CTkFrame(self.tab_pull, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=4, pady=4)

        # LEFT SIDEBAR: Filter & Subcategories
        sidebar = ctk.CTkFrame(container, width=255)
        sidebar.pack(side="left", fill="y", padx=(0, 10), pady=2)
        sidebar.pack_propagate(False)

        ctk.CTkLabel(sidebar, text="Scan Scope", font=ctk.CTkFont(size=13, weight="bold")).pack(
            anchor="w", padx=12, pady=(10, 4)
        )
        ctk.CTkOptionMenu(
            sidebar,
            values=["User Folders (Fast)", "All Local Drives (Full Device)", "Target Folder Only"],
            variable=self.pull_scope,
            command=lambda _: self._scan_device_files_async(),
        ).pack(fill="x", padx=12, pady=(0, 6))

        self.pull_scan_btn = ctk.CTkButton(
            sidebar,
            text="Pull / Refresh Files",
            fg_color="#0277bd",
            hover_color="#01579b",
            command=self._scan_device_files_async,
        )
        self.pull_scan_btn.pack(fill="x", padx=12, pady=(0, 10))

        ctk.CTkLabel(sidebar, text="Category", font=ctk.CTkFont(size=13, weight="bold")).pack(
            anchor="w", padx=12, pady=(2, 4)
        )
        cat_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        cat_frame.pack(fill="x", padx=10)

        categories = ["Videos", "Documents", "Images", "Audio", "Archives", "Installers", "Code", "All Files"]
        for idx, cat in enumerate(categories):
            rb = ctk.CTkRadioButton(
                cat_frame,
                text=cat,
                variable=self.pull_category,
                value=cat,
                command=self._on_category_changed,
            )
            rb.grid(row=idx // 2, column=idx % 2, sticky="w", padx=4, pady=3)

        ctk.CTkLabel(sidebar, text="Subcategory / Format", font=ctk.CTkFont(size=13, weight="bold")).pack(
            anchor="w", padx=12, pady=(10, 4)
        )
        self.subcat_scroll = ctk.CTkScrollableFrame(sidebar, height=175)
        self.subcat_scroll.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        self._rebuild_subcategory_radios()

        # RIGHT SIDE: Showup Results Window + Controls
        right_pane = ctk.CTkFrame(container)
        right_pane.pack(side="right", fill="both", expand=True, pady=2)

        # Top Search / Sort / Popout Bar
        top_bar = ctk.CTkFrame(right_pane, fg_color="transparent")
        top_bar.pack(fill="x", padx=10, pady=(10, 6))

        self.pull_status_lbl = ctk.CTkLabel(
            top_bar, text="Scanning files...", font=ctk.CTkFont(size=13, weight="bold")
        )
        self.pull_status_lbl.pack(side="left")

        ctk.CTkButton(
            top_bar,
            text="Pop Out Side Window",
            width=145,
            fg_color="#546e7a",
            hover_color="#37474f",
            command=self._open_popout_window,
        ).pack(side="right", padx=(6, 0))

        ctk.CTkOptionMenu(
            top_bar,
            width=135,
            values=["Newest First", "Largest Size", "Name A-Z", "Format / Ext"],
            variable=self.pull_sort,
            command=lambda _: self._apply_pull_filters(),
        ).pack(side="right", padx=6)

        search_entry = ctk.CTkEntry(
            top_bar,
            width=190,
            placeholder_text="Filter by filename...",
            textvariable=self.pull_search,
        )
        search_entry.pack(side="right", padx=4)
        self.pull_search.trace_add("write", lambda *_: self._apply_pull_filters())

        # Results Treeview
        tree_wrap = tk.Frame(right_pane, bg="#1e1e1e")
        tree_wrap.pack(fill="both", expand=True, padx=10, pady=4)

        self.pull_tree = self._create_file_treeview(tree_wrap)

        # Quick Info Bar
        self.quick_info_var = ctk.StringVar(value="Select a file to inspect details, play/open, or delete.")
        info_strip = ctk.CTkLabel(
            right_pane,
            textvariable=self.quick_info_var,
            anchor="w",
            font=("Consolas", 11),
            fg_color=("gray88", "gray18"),
            corner_radius=6,
            height=28,
            padx=10,
        )
        info_strip.pack(fill="x", padx=10, pady=(4, 6))

        # Action Buttons Bar
        action_bar = ctk.CTkFrame(right_pane, fg_color="transparent")
        action_bar.pack(fill="x", padx=10, pady=(0, 10))

        ctk.CTkButton(
            action_bar,
            text="Play / Open",
            width=105,
            fg_color="#2e7d32",
            hover_color="#1b5e20",
            command=lambda: self._action_play_open(self.pull_tree),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            action_bar,
            text="See Info",
            width=90,
            fg_color="#0277bd",
            hover_color="#01579b",
            command=lambda: self._action_see_info(self.pull_tree),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            action_bar,
            text="Open Location",
            width=115,
            command=lambda: self._action_open_location(self.pull_tree),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            action_bar,
            text="Move To...",
            width=95,
            fg_color="#546e7a",
            hover_color="#37474f",
            command=lambda: self._action_move_to(self.pull_tree),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            action_bar,
            text="Copy Path",
            width=90,
            fg_color="#546e7a",
            hover_color="#37474f",
            command=lambda: self._action_copy_path(self.pull_tree),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            action_bar,
            text="Delete (Recycle Bin)",
            width=145,
            fg_color="#c62828",
            hover_color="#8e0000",
            command=lambda: self._action_delete_selected(self.pull_tree),
        ).pack(side="right")

    def _create_file_treeview(self, parent_widget) -> ttk.Treeview:
        cols = ("name", "ext", "size", "modified", "folder")
        tree = ttk.Treeview(parent_widget, columns=cols, show="headings", style="Win11.Treeview", selectmode="extended")
        tree.heading("name", text="File Name", command=lambda: self._set_sort_mode("Name A-Z"))
        tree.heading("ext", text="Type", command=lambda: self._set_sort_mode("Format / Ext"))
        tree.heading("size", text="Size", command=lambda: self._set_sort_mode("Largest Size"))
        tree.heading("modified", text="Modified", command=lambda: self._set_sort_mode("Newest First"))
        tree.heading("folder", text="Folder Location")

        tree.column("name", width=250, minwidth=150)
        tree.column("ext", width=65, minwidth=55, anchor="center")
        tree.column("size", width=85, minwidth=70, anchor="e")
        tree.column("modified", width=125, minwidth=110, anchor="center")
        tree.column("folder", width=240, minwidth=140)

        vsb = ttk.Scrollbar(parent_widget, orient="vertical", command=tree.yview)
        hsb = ttk.Scrollbar(parent_widget, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        vsb.pack(side="right", fill="y")
        hsb.pack(side="bottom", fill="x")
        tree.pack(side="left", fill="both", expand=True)

        tree.bind("<<TreeviewSelect>>", lambda e, t=tree: self._on_tree_select(t))
        tree.bind("<Double-1>", lambda e, t=tree: self._action_play_open(t))
        tree.bind("<Delete>", lambda e, t=tree: self._action_delete_selected(t))
        return tree

    def _set_sort_mode(self, mode: str):
        self.pull_sort.set(mode)
        self._apply_pull_filters()

    def _on_category_changed(self):
        cat = self.pull_category.get()
        presets = SUBCATEGORY_PRESETS.get(cat, [("All", None)])
        self.pull_subcat.set(presets[0][0])
        self._rebuild_subcategory_radios()
        self._apply_pull_filters()

    def _rebuild_subcategory_radios(self):
        for w in self.subcat_scroll.winfo_children():
            w.destroy()

        cat = self.pull_category.get()
        presets = list(SUBCATEGORY_PRESETS.get(cat, [("All", None)]))

        # Dynamically append extra extensions actually found on disk for this category
        known_exts: set[str] = set()
        for _, ext_set in presets:
            if ext_set:
                known_exts |= ext_set

        extra_exts: set[str] = set()
        for item in self.pulled_index:
            if cat == "All Files" or item["category"] == cat:
                if item["ext"] and item["ext"] not in known_exts:
                    extra_exts.add(item["ext"])

        for ext in sorted(extra_exts):
            presets.append((f"Other ({ext})", {ext}))

        for label, _ in presets:
            ctk.CTkRadioButton(
                self.subcat_scroll,
                text=label,
                variable=self.pull_subcat,
                value=label,
                command=self._apply_pull_filters,
            ).pack(anchor="w", padx=4, pady=3)

    def _get_scan_roots(self) -> list[Path]:
        scope = self.pull_scope.get()
        _ext_roots = resolve_scope_roots(scope)
        if _ext_roots is not None:
            return _ext_roots
        if scope == "Target Folder Only":
            p = Path(self.target_dir.get())
            return [p] if p.is_dir() else [Path.home()]
        _ext_roots = resolve_scope_roots(scope)
        if _ext_roots is not None:
            return _ext_roots
        if scope == "All Local Drives (Full Device)":
            return get_windows_drives()
        # User Folders (Fast)
        home = Path.home()
        candidates = [
            home / "Desktop",
            home / "Downloads",
            home / "Documents",
            home / "Videos",
            home / "Pictures",
            home / "Music",
        ]
        existing = [c for c in candidates if c.is_dir()]
        return existing or [home]

    def _scan_device_files_async(self):
        self.pull_scan_btn.configure(state="disabled")
        self.pull_status_lbl.configure(text=f"Scanning {self.pull_scope.get()}...")

        def worker():
            roots = self._get_scan_roots()
            seen_paths: set[str] = set()
            indexed: list[dict] = []

            for root_dir in roots:
                for dirpath, dirnames, filenames in os.walk(root_dir):
                    dirnames[:] = [
                        d for d in dirnames
                        if d.lower() not in SKIP_SCAN_DIRS and not d.startswith("$")
                    ]
                    for fname in filenames:
                        if fname.lower() == "desktop.ini" or fname.startswith("~$"):
                            continue
                        full_path = Path(dirpath) / fname
                        key = str(full_path).lower()
                        if key in seen_paths:
                            continue
                        seen_paths.add(key)
                        ext = full_path.suffix.lower()
                        if ext in TEMP_EXTENSIONS:
                            continue
                        try:
                            st = full_path.stat()
                            if st.st_size == 0:
                                continue
                            indexed.append({
                                "path": full_path,
                                "name": fname,
                                "ext": ext,
                                "category": get_top_category(ext),
                                "size": st.st_size,
                                "mtime": st.st_mtime,
                                "folder": str(full_path.parent),
                            })
                        except OSError:
                            pass

            self.pulled_index = indexed

            def finish():
                self.pull_scan_btn.configure(state="normal")
                self._rebuild_subcategory_radios()
                self._apply_pull_filters()

            self.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def _resolve_active_subcat_exts(self) -> set[str] | None:
        cat = self.pull_category.get()
        sub = self.pull_subcat.get()
        for label, ext_set in SUBCATEGORY_PRESETS.get(cat, []):
            if label == sub:
                return ext_set
        m = re.match(r"^Other \((\.[^)]+)\)$", sub)
        if m:
            return {m.group(1)}
        return None

    def _apply_pull_filters(self):
        cat = self.pull_category.get()
        sub_exts = self._resolve_active_subcat_exts()
        query = self.pull_search.get().strip().lower()
        sort_mode = self.pull_sort.get()

        results = []
        for item in self.pulled_index:
            if cat != "All Files" and item["category"] != cat:
                continue
            if sub_exts is not None and item["ext"] not in sub_exts:
                continue
            if query and query not in item["name"].lower() and query not in item["folder"].lower():
                continue
            results.append(item)

        if sort_mode == "Newest First":
            results.sort(key=lambda x: x["mtime"], reverse=True)
        elif sort_mode == "Largest Size":
            results.sort(key=lambda x: x["size"], reverse=True)
        elif sort_mode == "Name A-Z":
            results.sort(key=lambda x: x["name"].lower())
        elif sort_mode == "Format / Ext":
            results.sort(key=lambda x: (x["ext"], x["name"].lower()))

        self.filtered_items = results
        total_bytes = sum(x["size"] for x in results)
        self.pull_status_lbl.configure(
            text=f"{cat} ({self.pull_subcat.get()}) — {len(results):,} file(s) • {format_size(total_bytes)}"
        )

        self._populate_tree(self.pull_tree, results)
        if self.popout_tree is not None and self.popout_win is not None and self.popout_win.winfo_exists():
            self._populate_tree(self.popout_tree, results)

    def _populate_tree(self, tree: ttk.Treeview, items: list[dict]):
        tree.delete(*tree.get_children())
        for idx, item in enumerate(items[:5000]):  # Cap render at 5,000 rows for instant UI
            mod_str = time.strftime("%Y-%m-%d %H:%M", time.localtime(item["mtime"]))
            tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    item["name"],
                    item["ext"].upper() or "FILE",
                    format_size(item["size"]),
                    mod_str,
                    item["folder"],
                ),
            )

    def _get_selected_items(self, tree: ttk.Treeview) -> list[dict]:
        selected_iids = tree.selection()
        picked = []
        for iid in selected_iids:
            try:
                idx = int(iid)
                if 0 <= idx < len(self.filtered_items):
                    picked.append(self.filtered_items[idx])
            except ValueError:
                pass
        return picked

    def _on_tree_select(self, tree: ttk.Treeview):
        picked = self._get_selected_items(tree)
        if not picked:
            self.quick_info_var.set("Select a file to inspect details, play/open, or delete.")
            return
        if len(picked) == 1:
            it = picked[0]
            self.quick_info_var.set(f"{it['name']}  |  {format_size(it['size'])}  |  {it['folder']}")
        else:
            tot = sum(x["size"] for x in picked)
            self.quick_info_var.set(f"{len(picked)} files selected  |  Total size: {format_size(tot)}")

    def _action_play_open(self, tree: ttk.Treeview):
        picked = self._get_selected_items(tree)
        if not picked:
            messagebox.showinfo("No Selection", "Select a file first to play or open it.")
            return
        for item in picked[:5]:
            p: Path = item["path"]
            if p.exists():
                try:
                    import threading; threading.Thread(target=os.startfile, args=(str(p),), daemon=True).start()
                except Exception as exc:
                    messagebox.showerror("Open Error", f"Could not open {p.name}:\n{exc}")

    def _action_open_location(self, tree: ttk.Treeview):
        picked = self._get_selected_items(tree)
        if not picked:
            return
        p: Path = picked[0]["path"]
        if p.exists():
            subprocess.Popen(["explorer", "/select,", str(p)])

    def _action_copy_path(self, tree: ttk.Treeview):
        picked = self._get_selected_items(tree)
        if not picked:
            return
        text = "\n".join(str(x["path"]) for x in picked)
        self.clipboard_clear()
        self.clipboard_append(text)
        self.quick_info_var.set(f"Copied {len(picked)} file path(s) to clipboard.")

    def _action_move_to(self, tree: ttk.Treeview):
        picked = self._get_selected_items(tree)
        if not picked:
            return
        dest = filedialog.askdirectory(title="Select Destination Folder")
        if not dest:
            return
        dest_dir = Path(dest)
        batch_id = f"pull-move-{int(time.time())}"
        records = []
        moved_paths: set[Path] = set()

        for item in picked:
            src: Path = item["path"]
            if src.exists():
                target = unique_destination(dest_dir, src.name)
                try:
                    shutil.move(str(src), str(target))
                    records.append({"batch": batch_id, "src": str(src), "dst": str(target)})
                    item["path"] = target
                    item["folder"] = str(target.parent)
                    moved_paths.add(target)
                except Exception as exc:
                    messagebox.showerror("Move Error", f"Could not move {src.name}: {exc}")

        if records:
            history = load_history()
            history.extend(records)
            save_history(history)
            self._apply_pull_filters()
            self.quick_info_var.set(f"Moved {len(records)} file(s) to {dest_dir}.")

    def _action_delete_selected(self, tree: ttk.Treeview):
        picked = self._get_selected_items(tree)
        if not picked:
            return
        total_sz = format_size(sum(x["size"] for x in picked))
        if not messagebox.askyesno(
            "Move to Recycle Bin",
            f"Send {len(picked)} selected file(s) ({total_sz}) to the Windows 11 Recycle Bin?",
        ):
            return

        deleted_paths: set[Path] = set()
        for item in picked:
            p: Path = item["path"]
            if p.exists():
                try:
                    send2trash(str(p))
                    deleted_paths.add(p)
                except Exception as exc:
                    messagebox.showerror("Delete Error", f"Could not delete {p.name}: {exc}")

        if deleted_paths:
            self.pulled_index = [x for x in self.pulled_index if x["path"] not in deleted_paths]
            self._apply_pull_filters()
            self.quick_info_var.set(f"Moved {len(deleted_paths)} file(s) to the Windows Recycle Bin.")

    def _action_see_info(self, tree: ttk.Treeview):
        picked = self._get_selected_items(tree)
        if not picked:
            messagebox.showinfo("No Selection", "Select a file first to view its details.")
            return
        p: Path = picked[0]["path"]
        details = inspect_file_metadata(p)

        win = ctk.CTkToplevel(self)
        win.title(f"File Info — {p.name}")
        win.geometry("580x420")
        win.attributes("-topmost", True)

        box = ctk.CTkTextbox(win, font=("Consolas", 12))
        box.pack(fill="both", expand=True, padx=14, pady=(14, 8))
        box.insert("end", details)

        btn_row = ctk.CTkFrame(win, fg_color="transparent")
        btn_row.pack(fill="x", padx=14, pady=(0, 12))

        def calc_hash():
            if not p.exists():
                return
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            box.insert("end", f"\n\nSHA-256:     {h.hexdigest()}")

        ctk.CTkButton(btn_row, text="Compute SHA-256", width=140, command=calc_hash).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btn_row, text="Play / Open", width=110, fg_color="#2e7d32", command=lambda: os.startfile(str(p))).pack(side="left", padx=(0, 8))
        ctk.CTkButton(btn_row, text="Open Folder", width=110, command=lambda: subprocess.Popen(["explorer", "/select,", str(p)])).pack(side="left")
        ctk.CTkButton(btn_row, text="Close", width=80, fg_color="#546e7a", command=win.destroy).pack(side="right")

    def _open_popout_window(self):
        if self.popout_win is not None and self.popout_win.winfo_exists():
            self.popout_win.focus()
            return

        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        w = min(720, sw // 2)
        h = max(560, sh - 120)
        x = sw - w - 20
        y = 40

        win = ctk.CTkToplevel(self)
        win.title("File Assistant — Pulled Files Side Window")
        win.geometry(f"{w}x{h}+{x}+{y}")
        self.popout_win = win

        top = ctk.CTkFrame(win, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(10, 6))
        ctk.CTkLabel(
            top,
            textvariable=self.pull_status_lbl.cget("textvariable") if False else self.quick_info_var,
            font=ctk.CTkFont(size=12, weight="bold"),
        ).pack(side="left")

        wrap = tk.Frame(win, bg="#1e1e1e")
        wrap.pack(fill="both", expand=True, padx=12, pady=4)
        self.popout_tree = self._create_file_treeview(wrap)
        self._populate_tree(self.popout_tree, self.filtered_items)

        bar = ctk.CTkFrame(win, fg_color="transparent")
        bar.pack(fill="x", padx=12, pady=(4, 12))

        ctk.CTkButton(bar, text="Play / Open", width=100, fg_color="#2e7d32", command=lambda: self._action_play_open(self.popout_tree)).pack(side="left", padx=(0, 6))
        ctk.CTkButton(bar, text="See Info", width=85, fg_color="#0277bd", command=lambda: self._action_see_info(self.popout_tree)).pack(side="left", padx=(0, 6))
        ctk.CTkButton(bar, text="Open Location", width=110, command=lambda: self._action_open_location(self.popout_tree)).pack(side="left", padx=(0, 6))
        ctk.CTkButton(bar, text="Move To...", width=90, fg_color="#546e7a", command=lambda: self._action_move_to(self.popout_tree)).pack(side="left", padx=(0, 6))
        ctk.CTkButton(bar, text="Delete", width=90, fg_color="#c62828", command=lambda: self._action_delete_selected(self.popout_tree)).pack(side="right")

    # -------------------- TAB 2: SMART ORGANIZER --------------------
    def _build_organizer_tab(self):
        controls = ctk.CTkFrame(self.tab_org, fg_color="transparent")
        controls.pack(fill="x", padx=8, pady=8)

        ctk.CTkButton(
            controls,
            text="Preview Plan (Dry Run)",
            fg_color="#0277bd",
            hover_color="#01579b",
            command=lambda: self._run_organizer_async(dry_run=True),
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            controls,
            text="Organize Now",
            command=lambda: self._run_organizer_async(dry_run=False),
        ).pack(side="left", padx=(0, 8))

        self.watch_btn = ctk.CTkButton(
            controls,
            text="Start Live Watch",
            fg_color="#2e7d32",
            hover_color="#1b5e20",
            command=self._toggle_watch,
        )
        self.watch_btn.pack(side="left", padx=(0, 12))

        ctk.CTkCheckBox(
            controls,
            text="Deep-sort category subfolders",
            variable=self.deep_sort_var,
        ).pack(side="left")

        ctk.CTkButton(
            controls,
            text="Undo Last Batch",
            fg_color="#546e7a",
            hover_color="#37474f",
            command=self._undo_last_batch,
        ).pack(side="right")

        self.log_box = ctk.CTkTextbox(self.tab_org, font=("Consolas", 12))
        self.log_box.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self._log("Ready. Click 'Preview Plan (Dry Run)' to inspect sorting rules before moving files.")

    # -------------------- TAB 3: DUPLICATE CLEANER --------------------
    def _build_duplicate_tab(self):
        dup_top = ctk.CTkFrame(self.tab_dup, fg_color="transparent")
        dup_top.pack(fill="x", padx=8, pady=8)

        self.scan_btn = ctk.CTkButton(
            dup_top, text="Scan for Exact Duplicates (SHA-256)", command=self._scan_duplicates_async
        )
        self.scan_btn.pack(side="left")

        self.trash_dup_btn = ctk.CTkButton(
            dup_top,
            text="Move Duplicates to Recycle Bin",
            fg_color="#c62828",
            hover_color="#8e0000",
            state="disabled",
            command=self._trash_duplicates,
        )
        self.trash_dup_btn.pack(side="right")

        self.dup_box = ctk.CTkTextbox(self.tab_dup, font=("Consolas", 12))
        self.dup_box.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self.dup_box.insert("end", "Scans files by SHA-256 content hash and keeps the oldest copy.\n")

    def _log(self, msg: str):
        timestamp = time.strftime("%H:%M:%S")
        self.log_box.insert("end", f"[{timestamp}] {msg}\n")
        self.log_box.see("end")

    def _choose_folder(self):
        selected = filedialog.askdirectory(initialdir=self.target_dir.get())
        if selected:
            self.target_dir.set(selected)
            self._log(f"Target folder set to: {selected}")

    def _register_explorer_context_menu(self):
        try:
            script_path = Path(__file__).resolve()
            if getattr(sys, "frozen", False):
                cmd_folder = f'"{sys.executable}" "%1"'
                cmd_bg = f'"{sys.executable}" "%V"'
                icon_path = f'"{sys.executable}",0'
            else:
                pyw = Path(sys.executable).with_name("pythonw.exe")
                runner = str(pyw) if pyw.exists() else sys.executable
                cmd_folder = f'"{runner}" "{script_path}" "%1"'
                cmd_bg = f'"{runner}" "{script_path}" "%V"'
                icon_path = "imageres.dll,-5302"

            for base_key, cmd in [
                (r"Software\Classes\Directory\shell\FileAssistant", cmd_folder),
                (r"Software\Classes\Directory\Background\shell\FileAssistant", cmd_bg),
            ]:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base_key) as k:
                    winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "Organize with File Assistant")
                    winreg.SetValueEx(k, "Icon", 0, winreg.REG_SZ, icon_path)
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base_key + r"\command") as ck:
                    winreg.SetValueEx(ck, "", 0, winreg.REG_SZ, cmd)

            self._log("Added 'Organize with File Assistant' to Windows 11 File Explorer right-click menu.")
            messagebox.showinfo(
                "Explorer Integrated",
                "Right-click any folder in Windows 11 File Explorer (click 'Show more options' or hold Shift + Right-Click) and select 'Organize with File Assistant'.",
            )
        except Exception as exc:
            messagebox.showerror("Registry Error", f"Could not add Explorer menu item: {exc}")

    def _unwrap_accidental_nesting(self, folder: Path, batch_id: str, dry_run: bool) -> int:
        nested = folder / folder.name
        if not nested.is_dir():
            return 0
        moved = 0
        records = []
        for item in list(nested.iterdir()):
            if item.is_file():
                target = unique_destination(folder, item.name)
                if dry_run:
                    self.after(0, self._log, f"[PREVIEW UNWRAP] {folder.name}\\{item.name} -> {target.name}")
                    moved += 1
                else:
                    shutil.move(str(item), str(target))
                    records.append({"batch": batch_id, "src": str(item), "dst": str(target)})
                    moved += 1
        if not dry_run:
            if records:
                history = load_history()
                history.extend(records)
                save_history(history)
            try:
                if not any(nested.iterdir()):
                    nested.rmdir()
            except OSError:
                pass
        return moved

    def _plan_folder_moves(self, folder: Path) -> list[tuple[Path, Path]]:
        plan: list[tuple[Path, Path]] = []
        if not folder.is_dir():
            return plan
        for item in sorted(folder.iterdir()):
            if not item.is_file():
                continue
            if item.suffix.lower() in TEMP_EXTENSIONS or item.name.startswith("~$") or item.name.lower() == "desktop.ini":
                continue
            sub_rel = get_contextual_subfolder(folder, item)
            dest_dir = folder / sub_rel
            if dest_dir == folder:
                continue
            plan.append((item, dest_dir))
        return plan

    def _run_organizer_async(self, dry_run: bool = False):
        base_dir = Path(self.target_dir.get())
        if not base_dir.is_dir():
            messagebox.showerror("Invalid Folder", "Please select a valid directory.")
            return

        def worker():
            batch_id = str(int(time.time()))
            mode_tag = "PREVIEW" if dry_run else "MOVED"
            self.after(0, self._log, f"--- Starting {'Dry-Run Preview' if dry_run else 'Smart Organization'} on {base_dir} ---")

            unwrapped = self._unwrap_accidental_nesting(base_dir, batch_id, dry_run)
            if unwrapped:
                self.after(0, self._log, f"{mode_tag}: Unwrapped {unwrapped} nested file(s) from {base_dir.name}\\{base_dir.name}.")

            plan = self._plan_folder_moves(base_dir)
            executed_records = []
            summary_counts: dict[str, int] = {}

            for src, dest_dir in plan:
                rel_label = str(dest_dir.relative_to(base_dir))
                summary_counts[rel_label] = summary_counts.get(rel_label, 0) + 1
                if dry_run:
                    self.after(0, self._log, f"[PREVIEW] {src.name} -> {rel_label}\\")
                else:
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    dst = unique_destination(dest_dir, src.name)
                    try:
                        shutil.move(str(src), str(dst))
                        executed_records.append({"batch": batch_id, "src": str(src), "dst": str(dst)})
                    except Exception as exc:
                        self.after(0, self._log, f"Skipped {src.name}: {exc}")

            if self.deep_sort_var.get() and base_dir.name.lower() not in {"documents", "images", "audio", "videos", "other"}:
                for cat_name in ("Documents", "Images", "Audio", "Videos", "Other"):
                    cat_dir = base_dir / cat_name
                    if not cat_dir.is_dir():
                        continue
                    self._unwrap_accidental_nesting(cat_dir, batch_id, dry_run)
                    sub_plan = self._plan_folder_moves(cat_dir)
                    for src, dest_dir in sub_plan:
                        rel_label = str(dest_dir.relative_to(base_dir))
                        summary_counts[rel_label] = summary_counts.get(rel_label, 0) + 1
                        if dry_run:
                            self.after(0, self._log, f"[PREVIEW] {cat_name}\\{src.name} -> {rel_label}\\")
                        else:
                            dest_dir.mkdir(parents=True, exist_ok=True)
                            dst = unique_destination(dest_dir, src.name)
                            try:
                                shutil.move(str(src), str(dst))
                                executed_records.append({"batch": batch_id, "src": str(src), "dst": str(dst)})
                            except Exception as exc:
                                self.after(0, self._log, f"Skipped {src.name}: {exc}")

            if executed_records:
                history = load_history()
                history.extend(executed_records)
                save_history(history)

            total = sum(summary_counts.values())
            self.after(0, self._log, f"--- {'Preview' if dry_run else 'Organization'} Complete: {total} file(s) across {len(summary_counts)} folder(s) ---")
            for folder_rel, cnt in sorted(summary_counts.items()):
                self.after(0, self._log, f"   • {folder_rel}: {cnt} file(s)")

        threading.Thread(target=worker, daemon=True).start()

    def _on_watch_event(self, file_path: Path):
        def single_worker():
            if not file_path.exists() or not file_path.is_file():
                return
            if file_path.suffix.lower() in TEMP_EXTENSIONS or file_path.name.startswith("~$"):
                return
            base_dir = Path(self.target_dir.get())
            if file_path.parent != base_dir:
                return
            sub_rel = get_contextual_subfolder(base_dir, file_path)
            dest_dir = base_dir / sub_rel
            if self.deep_sort_var.get() and sub_rel in {"Documents", "Images", "Audio", "Videos", "Other"}:
                dest_dir = dest_dir / get_contextual_subfolder(dest_dir, file_path)
            dest_dir.mkdir(parents=True, exist_ok=True)
            dst = unique_destination(dest_dir, file_path.name)
            for _ in range(6):
                try:
                    shutil.move(str(file_path), str(dst))
                    history = load_history()
                    history.append({"batch": f"watch-{int(time.time())}", "src": str(file_path), "dst": str(dst)})
                    save_history(history)
                    self.after(0, self._log, f"[LIVE] {file_path.name} -> {dst.relative_to(base_dir)}")
                    return
                except PermissionError:
                    time.sleep(0.5)
                except Exception:
                    return

        threading.Thread(target=single_worker, daemon=True).start()

    def _toggle_watch(self):
        if not self.watching:
            base_dir = Path(self.target_dir.get())
            if not base_dir.is_dir():
                messagebox.showerror("Invalid Folder", "Please select a valid directory.")
                return
            self.observer = Observer()
            self.observer.schedule(FolderWatchHandler(self._on_watch_event), str(base_dir), recursive=False)
            self.observer.start()
            self.watching = True
            self.watch_btn.configure(text="Stop Live Watch", fg_color="#c62828", hover_color="#8e0000")
            self._log(f"Live Watch started on: {base_dir}")
        else:
            if self.observer:
                self.observer.stop()
                self.observer.join(timeout=2)
                self.observer = None
            self.watching = False
            self.watch_btn.configure(text="Start Live Watch", fg_color="#2e7d32", hover_color="#1b5e20")
            self._log("Live Watch stopped.")

    def _undo_last_batch(self):
        history = load_history()
        if not history:
            self._log("Nothing to undo.")
            return
        last_batch = history[-1]["batch"]
        to_revert = [entry for entry in history if entry["batch"] == last_batch]
        remaining = [entry for entry in history if entry["batch"] != last_batch]

        restored = 0
        for entry in reversed(to_revert):
            dst = Path(entry["dst"])
            src = Path(entry["src"])
            if dst.exists():
                src.parent.mkdir(parents=True, exist_ok=True)
                target = unique_destination(src.parent, src.name)
                shutil.move(str(dst), str(target))
                restored += 1
                try:
                    if not any(dst.parent.iterdir()):
                        dst.parent.rmdir()
                except OSError:
                    pass

        save_history(remaining)
        self._log(f"Undo complete: restored {restored} file(s).")

    def _scan_duplicates_async(self):
        base_dir = Path(self.target_dir.get())
        if not base_dir.is_dir():
            return
        self.scan_btn.configure(state="disabled")
        self.dup_box.delete("1.0", "end")
        self.dup_box.insert("end", f"Scanning {base_dir} recursively...\n\n")

        def worker():
            by_size: dict[int, list[Path]] = {}
            for root, _, files in os.walk(base_dir):
                for name in files:
                    p = Path(root) / name
                    try:
                        size = p.stat().st_size
                        if size > 0:
                            by_size.setdefault(size, []).append(p)
                    except OSError:
                        pass

            hashes: dict[str, list[Path]] = {}
            for paths in by_size.values():
                if len(paths) < 2:
                    continue
                for p in paths:
                    try:
                        h = hashlib.sha256()
                        with open(p, "rb") as f:
                            for chunk in iter(lambda: f.read(65536), b""):
                                h.update(chunk)
                        hashes.setdefault(h.hexdigest(), []).append(p)
                    except OSError:
                        pass

            groups = [sorted(g, key=lambda x: x.stat().st_mtime) for g in hashes.values() if len(g) > 1]
            self.duplicate_groups = groups

            def update_ui():
                self.scan_btn.configure(state="normal")
                if not groups:
                    self.dup_box.insert("end", "No exact duplicate files found.\n")
                    self.trash_dup_btn.configure(state="disabled")
                    return
                total_dups = sum(len(g) - 1 for g in groups)
                self.dup_box.insert("end", f"Found {total_dups} duplicate file(s) across {len(groups)} group(s):\n\n")
                for idx, group in enumerate(groups, 1):
                    self.dup_box.insert("end", f"Group {idx} — KEEP: {group[0]}\n")
                    for dup in group[1:]:
                        self.dup_box.insert("end", f"   TRASH: {dup}\n")
                self.trash_dup_btn.configure(state="normal")

            self.after(0, update_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _trash_duplicates(self):
        trashed = 0
        for group in self.duplicate_groups:
            for dup in group[1:]:
                if dup.exists():
                    try:
                        send2trash(str(dup))
                        trashed += 1
                    except Exception:
                        pass
        self.duplicate_groups = []
        self.trash_dup_btn.configure(state="disabled")
        self.dup_box.insert("end", f"\nMoved {trashed} duplicate file(s) to the Windows Recycle Bin.\n")

    def on_close(self):
        if self.observer:
            self.observer.stop()
            self.observer.join(timeout=1)
        self.destroy()


if __name__ == "__main__":
    arg_folder = sys.argv[1] if len(sys.argv) > 1 else None
    app = FileAssistantApp(initial_dir=arg_folder)
    app.protocol("WM_DELETE_WINDOW", app.on_close)
    from storage_analytics import attach_storage_analytics
    attach_storage_analytics(app)
    from neon_sorting_box import attach_neon_sorting_box
    attach_neon_sorting_box(app)
    app.mainloop()



