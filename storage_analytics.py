from external_drives import attach_external_drive_support, resolve_scope_roots
import ctypes
import datetime
import hashlib
import os
import re
import shutil
import subprocess
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
import customtkinter as ctk
from send2trash import send2trash

CATEGORY_MAP = {
    "Videos": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".flv", ".m4v"},
    "Documents": {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".txt", ".md", ".csv", ".rtf", ".odt"},
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp", ".heic", ".ico", ".tiff"},
    "Audio": {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".wma", ".opus"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"},
    "Installers": {".exe", ".msi", ".msix"},
    "Code": {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".sql", ".cpp", ".c", ".h", ".java", ".cs", ".ps1"},
}

CATEGORY_COLORS = {
    "Videos": "#3B82F6",      # Steel Blue
    "Documents": "#10B981",   # Emerald
    "Images": "#8B5CF6",      # Violet
    "Audio": "#F59E0B",       # Amber
    "Archives": "#EC4899",    # Rose
    "Installers": "#EF4444",  # Coral Red
    "Code": "#06B6D4",        # Cyan
    "Other": "#64748B",       # Slate
}

SKIP_DIRS = {
    "windows", "program files", "program files (x86)", "programdata",
    "$recycle.bin", "system volume information", "recovery", "perflogs",
    "appdata", ".venv", "venv", "node_modules", ".git", "__pycache__",
    ".gradle", ".npm", ".cache", "site-packages",
}

LENSES = [
    "Largest to Smallest",
    "Oldest File",
    "Newest File",
    "Most Recently Opened",
    "Never Opened",
    "Opened the Longest Time",
    "Recommended to be Deleted",
    "Duplicated Files",
]

DUP_NAME_PATTERN = re.compile(r"^(?:Copy of .+|.+\s\(\d+\))$", re.IGNORECASE)


def _fmt_size(num_bytes: int) -> str:
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{num_bytes} B"


def _fmt_age(days: float) -> str:
    d = int(max(0, days))
    if d == 0:
        return "Today"
    if d == 1:
        return "1 day ago"
    if d < 30:
        return f"{d}d ago"
    if d < 365:
        return f"{d // 30}mo ago"
    return f"{d // 365}y {(d % 365) // 30}mo ago"


def _categorize(ext: str) -> str:
    e = ext.lower()
    for cat, exts in CATEGORY_MAP.items():
        if e in exts:
            return cat
    return "Other"


def _get_local_drives() -> list[Path]:
    drives: list[Path] = []
    try:
        bitmask = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if bitmask & (1 << i):
                letter = f"{chr(65 + i)}:\\"
                if ctypes.windll.kernel32.GetDriveTypeW(letter) in (2, 3):
                    drives.append(Path(letter))
    except Exception:
        pass
    return drives or [Path("C:\\")]


class StorageAnalyticsTab:
    """Storage consumption and file lifecycle review engine."""

    def __init__(self, app: ctk.CTk, parent_tab: ctk.CTkFrame):
        self.app = app
        self.parent = parent_tab
        self.records: list[dict] = []
        self.displayed: list[dict] = []
        self.hash_cache: dict[tuple[str, int, float], str] = {}

        self.scope_var = ctk.StringVar(value="User Folders (Fast)")
        self.lens_var = ctk.StringVar(value="Largest to Smallest")
        self.cat_filter_var = ctk.StringVar(value="All Categories")
        self.search_var = ctk.StringVar(value="")

        self.kpi_storage_var = ctk.StringVar(value="—")
        self.kpi_storage_sub_var = ctk.StringVar(value="Ready to analyze")
        self.kpi_disk_var = ctk.StringVar(value="—")
        self.kpi_disk_sub_var = ctk.StringVar(value="Drive free space")
        self.kpi_unused_var = ctk.StringVar(value="—")
        self.kpi_unused_sub_var = ctk.StringVar(value="Never opened / stale")
        self.kpi_reclaim_var = ctk.StringVar(value="—")
        self.kpi_reclaim_sub_var = ctk.StringVar(value="Duplicates & recommended")
        self.status_var = ctk.StringVar(value="Click 'Analyze Storage' to inspect file consumption and usage patterns.")

        self._build_ui()
        self.parent.after(350, self.run_analysis_async)

    def _build_ui(self) -> None:
        # 1. Top Control Strip
        top_bar = ctk.CTkFrame(self.parent)
        top_bar.pack(fill="x", padx=8, pady=(6, 6))

        ctk.CTkLabel(top_bar, text="Scope:", font=("Segoe UI", 10, "bold")).pack(side="left", padx=(10, 6), pady=8)
        ctk.CTkOptionMenu(
            top_bar,
            variable=self.scope_var,
            values=["User Folders (Fast)", "Target Folder Only", "All Local Drives (Full PC)"],
            width=195,
            command=lambda _v: self.run_analysis_async(),
        ).pack(side="left", padx=(0, 8), pady=8)

        self.analyze_btn = ctk.CTkButton(
            top_bar,
            text="Analyze Storage",
            width=130,
            command=self.run_analysis_async,
        )
        self.analyze_btn.pack(side="left", padx=(0, 12), pady=8)

        ctk.CTkLabel(top_bar, text="Review Lens:", font=("Segoe UI", 10, "bold")).pack(side="left", padx=(4, 6), pady=8)
        ctk.CTkOptionMenu(
            top_bar,
            variable=self.lens_var,
            values=LENSES,
            width=215,
            command=lambda _v: self.apply_lens(),
        ).pack(side="left", padx=(0, 8), pady=8)

        ctk.CTkOptionMenu(
            top_bar,
            variable=self.cat_filter_var,
            values=["All Categories"] + list(CATEGORY_COLORS.keys()),
            width=145,
            command=lambda _v: self.apply_lens(),
        ).pack(side="left", padx=(0, 8), pady=8)

        search_entry = ctk.CTkEntry(
            top_bar,
            textvariable=self.search_var,
            placeholder_text="Search filename or path...",
            width=180,
        )
        search_entry.pack(side="right", padx=(6, 10), pady=8)
        self.search_var.trace_add("write", lambda *_a: self.apply_lens())

        # 2. KPI Summary Cards
        kpi_row = ctk.CTkFrame(self.parent, fg_color="transparent")
        kpi_row.pack(fill="x", padx=8, pady=(0, 6))
        for col in range(4):
            kpi_row.grid_columnconfigure(col, weight=1, uniform="kpi")

        self._make_kpi_card(kpi_row, 0, "SCANNED STORAGE", self.kpi_storage_var, self.kpi_storage_sub_var)
        self._make_kpi_card(kpi_row, 1, "DRIVE CAPACITY", self.kpi_disk_var, self.kpi_disk_sub_var)
        self._make_kpi_card(kpi_row, 2, "NEVER OPENED", self.kpi_unused_var, self.kpi_unused_sub_var)
        self._make_kpi_card(kpi_row, 3, "RECLAIMABLE SPACE", self.kpi_reclaim_var, self.kpi_reclaim_sub_var)

        # 3. Storage Consumption Visual Bar + Legend
        chart_frame = ctk.CTkFrame(self.parent)
        chart_frame.pack(fill="x", padx=8, pady=(0, 6))

        self.chart_canvas = tk.Canvas(chart_frame, height=58, highlightthickness=0, bd=0)
        self.chart_canvas.pack(fill="x", padx=10, pady=6)
        self.chart_canvas.bind("<Configure>", lambda _e: self._draw_storage_chart())

        # 4. Review Table
        table_frame = ctk.CTkFrame(self.parent)
        table_frame.pack(fill="both", expand=True, padx=8, pady=(0, 6))

        cols = ("name", "category", "size", "opened", "modified", "status", "folder")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="extended")
        self.tree.heading("name", text="File Name")
        self.tree.heading("category", text="Category")
        self.tree.heading("size", text="Size")
        self.tree.heading("opened", text="Last Opened")
        self.tree.heading("modified", text="Modified")
        self.tree.heading("status", text="Analysis / Recommendation")
        self.tree.heading("folder", text="Folder Location")

        self.tree.column("name", width=230, minwidth=140, anchor="w")
        self.tree.column("category", width=90, minwidth=75, anchor="center")
        self.tree.column("size", width=85, minwidth=70, anchor="e")
        self.tree.column("opened", width=130, minwidth=105, anchor="center")
        self.tree.column("modified", width=110, minwidth=95, anchor="center")
        self.tree.column("status", width=210, minwidth=140, anchor="w")
        self.tree.column("folder", width=220, minwidth=130, anchor="w")

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        vsb.pack(side="right", fill="y", padx=(0, 1), pady=1)
        hsb.pack(side="bottom", fill="x", padx=1, pady=(0, 1))
        self.tree.pack(side="left", fill="both", expand=True, padx=(1, 0), pady=1)

        self.tree.bind("<Double-1>", lambda _e: self._open_selected())
        self.tree.bind("<Delete>", lambda _e: self._delete_selected())

        # 5. Bottom Action Strip
        action_bar = ctk.CTkFrame(self.parent, fg_color="transparent")
        action_bar.pack(fill="x", padx=8, pady=(0, 6))

        ctk.CTkLabel(action_bar, textvariable=self.status_var, font=("Segoe UI", 10)).pack(side="left", padx=(2, 10))

        ctk.CTkButton(
            action_bar,
            text="Delete Selected (Recycle Bin)",
            width=185,
            fg_color="#3A2326",
            hover_color="#4D2C30",
            border_color="#6E3B41",
            border_width=1,
            text_color="#F3A6AE",
            command=self._delete_selected,
        ).pack(side="right", padx=(6, 0))

        ctk.CTkButton(
            action_bar,
            text="+ Send to Sorting Box",
            width=155,
            command=self._send_to_sorting_box,
        ).pack(side="right", padx=(6, 0))

        ctk.CTkButton(
            action_bar,
            text="Open Folder",
            width=105,
            command=self._open_folder,
        ).pack(side="right", padx=(6, 0))

        ctk.CTkButton(
            action_bar,
            text="Open File",
            width=95,
            command=self._open_selected,
        ).pack(side="right", padx=(6, 0))

    def _make_kpi_card(
        self,
        parent: ctk.CTkFrame,
        col: int,
        title: str,
        val_var: ctk.StringVar,
        sub_var: ctk.StringVar,
    ) -> None:
        card = ctk.CTkFrame(parent)
        card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 4, 0 if col == 3 else 4))
        ctk.CTkLabel(card, text=title, font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=12, pady=(8, 0))
        ctk.CTkLabel(card, textvariable=val_var, font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=12, pady=(2, 0))
        ctk.CTkLabel(card, textvariable=sub_var, font=("Segoe UI", 9)).pack(anchor="w", padx=12, pady=(0, 8))

    def _get_roots(self) -> list[Path]:
        scope = self.scope_var.get()
        if scope == "Target Folder Only" and hasattr(self.app, "target_dir"):
            p = Path(self.app.target_dir.get())
            return [p] if p.is_dir() else [Path.home()]
        _ext_roots = resolve_scope_roots(scope)
        if _ext_roots is not None:
            return _ext_roots
        if scope == "All Local Drives (Full PC)":
            return _get_local_drives()
        home = Path.home()
        folders = [home / n for n in ("Desktop", "Downloads", "Documents", "Videos", "Pictures", "Music")]
        existing = [f for f in folders if f.is_dir()]
        return existing or [home]

    def run_analysis_async(self) -> None:
        self.analyze_btn.configure(state="disabled")
        self.status_var.set(f"Scanning files in {self.scope_var.get()}...")

        def worker() -> None:
            now = time.time()
            roots = self._get_roots()
            seen: set[str] = set()
            raw_files: list[dict] = []
            by_size: dict[int, list[dict]] = {}
            folder_entries: dict[Path, set[str]] = {}

            for root_dir in roots:
                for dirpath, dirnames, filenames in os.walk(root_dir):
                    dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith("$")]
                    parent_p = Path(dirpath)
                    folder_entries[parent_p] = {fn.lower() for fn in filenames} | {dn.lower() for dn in dirnames}

                    for fname in filenames:
                        if fname.lower() == "desktop.ini" or fname.startswith("~$"):
                            continue
                        fp = parent_p / fname
                        key = str(fp).lower()
                        if key in seen:
                            continue
                        seen.add(key)
                        try:
                            st = fp.stat()
                            if st.st_size <= 0:
                                continue
                            ext = fp.suffix.lower()
                            cat = _categorize(ext)
                            age_created_days = (now - st.st_ctime) / 86400.0
                            age_mod_days = (now - st.st_mtime) / 86400.0
                            age_access_days = (now - st.st_atime) / 86400.0
                            never_opened = abs(st.st_atime - st.st_ctime) <= 2.0

                            rec = {
                                "path": fp,
                                "name": fname,
                                "stem": fp.stem,
                                "ext": ext,
                                "category": cat,
                                "size": st.st_size,
                                "ctime": st.st_ctime,
                                "mtime": st.st_mtime,
                                "atime": st.st_atime,
                                "age_created_days": age_created_days,
                                "age_mod_days": age_mod_days,
                                "age_access_days": age_access_days,
                                "never_opened": never_opened,
                                "folder": str(parent_p),
                                "dup_group": None,
                                "is_dup_copy": False,
                                "rec_reason": "",
                                "rec_score": 0,
                            }
                            raw_files.append(rec)
                            by_size.setdefault(st.st_size, []).append(rec)
                        except OSError:
                            pass

            self.app.after(0, lambda: self.status_var.set("Checking SHA-256 hashes for duplicate candidates..."))

            # Phase 2: Hash only files sharing an identical byte size
            hash_groups: dict[str, list[dict]] = {}
            for size_val, candidates in by_size.items():
                if len(candidates) < 2:
                    continue
                for rec in candidates:
                    fp: Path = rec["path"]
                    cache_key = (str(fp), rec["size"], rec["mtime"])
                    digest = self.hash_cache.get(cache_key)
                    if not digest:
                        try:
                            h = hashlib.sha256()
                            with open(fp, "rb") as f:
                                for chunk in iter(lambda: f.read(65536), b""):
                                    h.update(chunk)
                            digest = h.hexdigest()
                            self.hash_cache[cache_key] = digest
                        except OSError:
                            continue
                    hash_groups.setdefault(digest, []).append(rec)

            dup_group_idx = 0
            for digest, grp in hash_groups.items():
                if len(grp) < 2:
                    continue
                dup_group_idx += 1
                grp.sort(key=lambda r: r["mtime"])
                grp[0]["dup_group"] = dup_group_idx
                grp[0]["is_dup_copy"] = False
                for dup_rec in grp[1:]:
                    dup_rec["dup_group"] = dup_group_idx
                    dup_rec["is_dup_copy"] = True

            # Phase 3: Compute smart deletion recommendations
            for rec in raw_files:
                reasons: list[str] = []
                score = 0
                if rec["is_dup_copy"]:
                    reasons.append(f"Duplicate Copy (Group #{rec['dup_group']})")
                    score += 100
                if rec["ext"] in {".exe", ".msi", ".msix"} and rec["age_mod_days"] > 30:
                    reasons.append(f"Old Installer ({int(rec['age_mod_days'])}d old)")
                    score += 75
                if DUP_NAME_PATTERN.match(rec["stem"]):
                    reasons.append("Duplicate Download Filename")
                    score += 65
                if rec["ext"] in {".torrent", ".tmp", ".bak"} and rec["age_mod_days"] > 14:
                    reasons.append(f"Old {rec['ext'].upper()} File ({int(rec['age_mod_days'])}d)")
                    score += 60
                if rec["never_opened"] and rec["size"] >= 25 * 1024 * 1024 and rec["age_created_days"] > 30:
                    reasons.append(f"Never Opened ({_fmt_size(rec['size'])})")
                    score += 55
                elif not rec["never_opened"] and rec["age_access_days"] > 180 and rec["size"] >= 10 * 1024 * 1024:
                    reasons.append(f"Unopened {int(rec['age_access_days'])}d")
                    score += 45

                if reasons:
                    rec["rec_reason"] = " • ".join(reasons)
                    rec["rec_score"] = score

            self.records = raw_files
            self.app.after(0, self._on_analysis_ready)

        threading.Thread(target=worker, daemon=True).start()

    def _on_analysis_ready(self) -> None:
        self.analyze_btn.configure(state="normal")
        self._update_kpis()
        self._draw_storage_chart()
        self.apply_lens()

    def _update_kpis(self) -> None:
        total_bytes = sum(r["size"] for r in self.records)
        total_count = len(self.records)
        self.kpi_storage_var.set(_fmt_size(total_bytes))
        self.kpi_storage_sub_var.set(f"Across {total_count:,} scanned files")

        try:
            anchor = self._get_roots()[0]
            du = shutil.disk_usage(str(anchor))
            used_pct = (du.used / du.total) * 100 if du.total else 0
            self.kpi_disk_var.set(f"{_fmt_size(du.free)} free")
            self.kpi_disk_sub_var.set(f"{used_pct:.0f}% used of {_fmt_size(du.total)}")
        except Exception:
            self.kpi_disk_var.set("N/A")
            self.kpi_disk_sub_var.set("Drive telemetry unavailable")

        never_list = [r for r in self.records if r["never_opened"]]
        never_bytes = sum(r["size"] for r in never_list)
        self.kpi_unused_var.set(_fmt_size(never_bytes))
        self.kpi_unused_sub_var.set(f"{len(never_list):,} file(s) never opened")

        reclaim_list = [r for r in self.records if r["rec_score"] > 0]
        reclaim_bytes = sum(r["size"] for r in reclaim_list)
        dup_count = sum(1 for r in self.records if r["is_dup_copy"])
        self.kpi_reclaim_var.set(_fmt_size(reclaim_bytes))
        self.kpi_reclaim_sub_var.set(f"{len(reclaim_list):,} flagged ({dup_count:,} duplicates)")

    def _draw_storage_chart(self) -> None:
        c = self.chart_canvas
        c.delete("all")
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 60:
            return

        is_dark = ctk.get_appearance_mode().lower() == "dark"
        bg_col = "#21242B" if is_dark else "#FFFFFF"
        track_col = "#2A2E37" if is_dark else "#E5E7EB"
        txt_col = "#E6E8EE" if is_dark else "#111827"
        sub_col = "#9CA3AF" if is_dark else "#6B7280"
        c.configure(bg=bg_col)

        totals: dict[str, int] = {k: 0 for k in CATEGORY_COLORS}
        for r in self.records:
            totals[r["category"]] = totals.get(r["category"], 0) + r["size"]

        grand_total = sum(totals.values())
        bar_x0, bar_y0, bar_x1, bar_y1 = 4, 6, w - 4, 24
        c.create_rectangle(bar_x0, bar_y0, bar_x1, bar_y1, fill=track_col, outline="")

        if grand_total <= 0:
            c.create_text(w // 2, 15, text="No files indexed yet", fill=sub_col, font=("Segoe UI", 9))
            return

        sorted_cats = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
        cur_x = float(bar_x0)
        usable_w = float(bar_x1 - bar_x0)
        for cat, sz in sorted_cats:
            if sz <= 0:
                continue
            seg_w = max(2.0, (sz / grand_total) * usable_w)
            if cur_x + seg_w > bar_x1:
                seg_w = bar_x1 - cur_x
            if seg_w > 0:
                c.create_rectangle(cur_x, bar_y0, cur_x + seg_w, bar_y1, fill=CATEGORY_COLORS[cat], outline="")
                cur_x += seg_w

        # Legend row beneath bar
        lx = 6
        ly = 40
        for cat, sz in sorted_cats:
            if sz <= 0:
                continue
            pct = (sz / grand_total) * 100
            label = f"{cat}: {_fmt_size(sz)} ({pct:.1f}%)"
            needed_w = len(label) * 6 + 24
            if lx + needed_w > w - 8:
                break
            c.create_rectangle(lx, ly - 5, lx + 10, ly + 5, fill=CATEGORY_COLORS[cat], outline="")
            c.create_text(lx + 15, ly, text=label, anchor="w", fill=txt_col, font=("Segoe UI", 9))
            lx += needed_w

    def apply_lens(self) -> None:
        lens = self.lens_var.get()
        cat_filter = self.cat_filter_var.get()
        query = self.search_var.get().strip().lower()

        items = self.records
        if cat_filter != "All Categories":
            items = [r for r in items if r["category"] == cat_filter]
        if query:
            items = [r for r in items if query in r["name"].lower() or query in r["folder"].lower()]

        if lens == "Largest to Smallest":
            items = sorted(items, key=lambda r: r["size"], reverse=True)
        elif lens == "Oldest File":
            items = sorted(items, key=lambda r: min(r["ctime"], r["mtime"]))
        elif lens == "Newest File":
            items = sorted(items, key=lambda r: max(r["ctime"], r["mtime"]), reverse=True)
        elif lens == "Most Recently Opened":
            items = sorted(items, key=lambda r: r["atime"], reverse=True)
        elif lens == "Never Opened":
            items = [r for r in items if r["never_opened"]]
            items.sort(key=lambda r: r["size"], reverse=True)
        elif lens == "Opened the Longest Time":
            items = [r for r in items if not r["never_opened"]]
            items.sort(key=lambda r: r["atime"])
        elif lens == "Recommended to be Deleted":
            items = [r for r in items if r["rec_score"] > 0]
            items.sort(key=lambda r: (r["rec_score"], r["size"]), reverse=True)
        elif lens == "Duplicated Files":
            items = [r for r in items if r["dup_group"] is not None]
            items.sort(key=lambda r: (r["dup_group"], r["is_dup_copy"], r["mtime"]))

        self.displayed = items
        self.tree.delete(*self.tree.get_children())

        for idx, r in enumerate(items[:4000]):
            mod_str = datetime.datetime.fromtimestamp(r["mtime"]).strftime("%Y-%m-%d")
            if r["never_opened"]:
                open_str = f"Never ({_fmt_age(r['age_created_days'])})"
            else:
                open_dt = datetime.datetime.fromtimestamp(r["atime"]).strftime("%Y-%m-%d")
                open_str = f"{open_dt} ({_fmt_age(r['age_access_days'])})"

            if r["dup_group"] is not None and lens == "Duplicated Files":
                status_str = (
                    f"[DUPLICATE #{r['dup_group']}] Safe to delete"
                    if r["is_dup_copy"]
                    else f"[KEEP ORIGINAL #{r['dup_group']}]"
                )
            elif r["rec_reason"]:
                status_str = r["rec_reason"]
            elif r["never_opened"]:
                status_str = "Never opened since creation"
            else:
                status_str = f"Opened {_fmt_age(r['age_access_days'])}"

            self.tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    r["name"],
                    r["category"],
                    _fmt_size(r["size"]),
                    open_str,
                    mod_str,
                    status_str,
                    r["folder"],
                ),
            )

        shown_bytes = sum(r["size"] for r in items)
        self.status_var.set(f"{lens}: showing {len(items):,} file(s) ({_fmt_size(shown_bytes)})")

    def _selected_records(self) -> list[dict]:
        picked: list[dict] = []
        for iid in self.tree.selection():
            try:
                idx = int(iid)
                if 0 <= idx < len(self.displayed):
                    picked.append(self.displayed[idx])
            except ValueError:
                pass
        return picked

    def _open_selected(self) -> None:
        picked = self._selected_records()
        if not picked:
            return
        for r in picked[:5]:
            p: Path = r["path"]
            if p.exists():
                threading.Thread(target=os.startfile, args=(str(p),), daemon=True).start()

    def _open_folder(self) -> None:
        picked = self._selected_records()
        if not picked:
            return
        p: Path = picked[0]["path"]
        if p.exists():
            subprocess.Popen(["explorer", "/select,", str(p)])

    def _send_to_sorting_box(self) -> None:
        picked = self._selected_records()
        if not picked:
            messagebox.showinfo("Data Analysis", "Select one or more files first.")
            return
        paths = [r["path"] for r in picked if r["path"].exists()]
        if hasattr(self.app, "sorting_box") and paths:
            self.app.sorting_box.add_files(paths)

    def _delete_selected(self) -> None:
        picked = self._selected_records()
        if not picked:
            return
        total_sz = _fmt_size(sum(r["size"] for r in picked))
        if not messagebox.askyesno(
            "Move to Recycle Bin",
            f"Send {len(picked)} selected file(s) ({total_sz}) to the Windows Recycle Bin?",
        ):
            return

        removed: set[Path] = set()
        for r in picked:
            p: Path = r["path"]
            if p.exists():
                try:
                    send2trash(str(p))
                    removed.add(p)
                except Exception as exc:
                    messagebox.showerror("Delete Error", f"Could not delete {p.name}:\n{exc}")

        if removed:
            self.records = [r for r in self.records if r["path"] not in removed]
            self._update_kpis()
            self._draw_storage_chart()
            self.apply_lens()


def attach_storage_analytics(app: ctk.CTk) -> StorageAnalyticsTab:
    """Attaches the Data Analysis tab to FileAssistantApp."""
    tab = app.tabs.add("Data Analysis")
    controller = StorageAnalyticsTab(app, tab)
    app.storage_analytics = controller
    return controller
