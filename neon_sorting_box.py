import json
import os
import re
import shutil
import threading
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import customtkinter as ctk

THEMES = {
    "dark": {
        "bg_root": "#181A1F",
        "bg_panel": "#21242B",
        "bg_surface": "#2A2E37",
        "bg_hover": "#333844",
        "bg_select": "#263B5E",
        "border": "#363B47",
        "accent": "#3B82F6",
        "accent_hover": "#2563EB",
        "accent_soft": "#1E3A5F",
        "text_primary": "#E6E8EE",
        "text_secondary": "#9CA3AF",
        "text_on_accent": "#FFFFFF",
        "danger_bg": "#3A2326",
        "danger_hover": "#4D2C30",
        "danger_border": "#6E3B41",
        "danger_text": "#F3A6AE",
    },
    "light": {
        "bg_root": "#F3F4F6",
        "bg_panel": "#FFFFFF",
        "bg_surface": "#E9ECF1",
        "bg_hover": "#DDE2EB",
        "bg_select": "#DBEAFE",
        "border": "#D1D5DB",
        "accent": "#2563EB",
        "accent_hover": "#1D4ED8",
        "accent_soft": "#EFF6FF",
        "text_primary": "#111827",
        "text_secondary": "#6B7280",
        "text_on_accent": "#FFFFFF",
        "danger_bg": "#FEE2E2",
        "danger_hover": "#FECACA",
        "danger_border": "#FCA5A5",
        "danger_text": "#B91C1C",
    },
}

UI_FONT = ("Segoe UI", 10)
UI_FONT_BOLD = ("Segoe UI", 10, "bold")
HEADER_FONT = ("Segoe UI", 11, "bold")

INVALID_WIN_CHARS = re.compile(r'[<>:"/\\|?*]')
TARGETS_FILE = Path(__file__).with_name("sorting_box_targets.json")


def _fmt_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024.0:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return f"{size:.1f} PB"


def apply_standard_theme(app: ctk.CTk, mode: str = "dark") -> dict[str, str]:
    """Applies a clean, low-glare Slate Dark or Daylight theme across CTk and ttk widgets."""
    t = THEMES.get(mode, THEMES["dark"])
    ctk.set_appearance_mode("dark" if mode == "dark" else "light")

    try:
        app.configure(fg_color=t["bg_root"])
    except Exception:
        pass

    style = ttk.Style(app)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    style.configure(
        "Treeview",
        background=t["bg_panel"],
        foreground=t["text_primary"],
        fieldbackground=t["bg_panel"],
        bordercolor=t["border"],
        borderwidth=1,
        rowheight=28,
        font=UI_FONT,
    )
    style.configure(
        "Treeview.Heading",
        background=t["bg_surface"],
        foreground=t["text_primary"],
        bordercolor=t["border"],
        relief="flat",
        font=UI_FONT_BOLD,
    )
    style.map(
        "Treeview",
        background=[("selected", t["bg_select"])],
        foreground=[("selected", t["text_on_accent"] if mode == "dark" else "#1E3A8A")],
    )
    style.map(
        "Treeview.Heading",
        background=[("active", t["bg_hover"])],
    )
    style.configure(
        "Vertical.TScrollbar",
        background=t["bg_surface"],
        troughcolor=t["bg_root"],
        bordercolor=t["border"],
        arrowcolor=t["text_secondary"],
    )

    def _restyle_widget(widget: tk.Misc) -> None:
        if getattr(widget, "_skip_auto_theme", False):
            return
        cls_name = widget.__class__.__name__
        try:
            if cls_name == "CTkFrame":
                cur_fg = str(widget.cget("fg_color")).lower()
                if cur_fg != "transparent":
                    widget.configure(fg_color=t["bg_panel"], border_color=t["border"])
            elif cls_name == "CTkTabview":
                widget.configure(
                    fg_color=t["bg_panel"],
                    segmented_button_fg_color=t["bg_surface"],
                    segmented_button_selected_color=t["accent"],
                    segmented_button_selected_hover_color=t["accent_hover"],
                    segmented_button_unselected_color=t["bg_surface"],
                    segmented_button_unselected_hover_color=t["bg_hover"],
                    text_color=t["text_primary"],
                    border_color=t["border"],
                    border_width=1,
                )
            elif cls_name == "CTkButton":
                cur_fg = str(widget.cget("fg_color")).lower()
                if any(k in cur_fg for k in ("red", "ff33", "d9", "2a0b", "fee2", "3a23")):
                    widget.configure(
                        fg_color=t["danger_bg"],
                        hover_color=t["danger_hover"],
                        border_color=t["danger_border"],
                        border_width=1,
                        text_color=t["danger_text"],
                    )
                else:
                    widget.configure(
                        fg_color=t["bg_surface"],
                        hover_color=t["bg_hover"],
                        border_color=t["border"],
                        border_width=1,
                        text_color=t["text_primary"],
                    )
            elif cls_name in ("CTkEntry", "CTkOptionMenu", "CTkComboBox"):
                widget.configure(
                    fg_color=t["bg_surface"],
                    border_color=t["border"],
                    text_color=t["text_primary"],
                )
            elif cls_name == "CTkTextbox":
                widget.configure(
                    fg_color=t["bg_panel"],
                    border_color=t["border"],
                    border_width=1,
                    text_color=t["text_primary"],
                )
            elif cls_name == "CTkLabel":
                widget.configure(text_color=t["text_primary"])
            elif cls_name in ("CTkCheckBox", "CTkSwitch"):
                widget.configure(
                    fg_color=t["accent"],
                    hover_color=t["accent_hover"],
                    border_color=t["border"],
                    text_color=t["text_primary"],
                )
        except Exception:
            pass

        for child in widget.winfo_children():
            _restyle_widget(child)

    _restyle_widget(app)
    return t


class CleanRenameDialog(ctk.CTkToplevel):
    """Modal dialog for renaming a staged file or applying a batch prefix."""

    def __init__(self, parent: tk.Misc, title: str, prompt: str, initial_value: str, theme: dict[str, str]):
        super().__init__(parent)
        self.result: str | None = None
        self.title(title)
        self.geometry("450x175")
        self.resizable(False, False)
        self.configure(fg_color=theme["bg_root"])
        self.transient(parent)
        self.grab_set()

        box = ctk.CTkFrame(
            self,
            fg_color=theme["bg_panel"],
            border_color=theme["border"],
            border_width=1,
            corner_radius=8,
        )
        box.pack(fill="both", expand=True, padx=12, pady=12)

        ctk.CTkLabel(
            box,
            text=prompt,
            text_color=theme["text_primary"],
            font=UI_FONT_BOLD,
        ).pack(anchor="w", padx=14, pady=(12, 6))

        self.var = tk.StringVar(value=initial_value)
        self.entry = ctk.CTkEntry(
            box,
            textvariable=self.var,
            fg_color=theme["bg_surface"],
            border_color=theme["accent"],
            text_color=theme["text_primary"],
            font=UI_FONT,
            height=34,
        )
        self.entry.pack(fill="x", padx=14, pady=4)
        self.entry.focus_set()
        self.entry.select_range(0, tk.END)

        btn_row = ctk.CTkFrame(box, fg_color="transparent")
        btn_row.pack(fill="x", padx=14, pady=(12, 10))

        ctk.CTkButton(
            btn_row,
            text="Save",
            width=100,
            fg_color=theme["accent"],
            hover_color=theme["accent_hover"],
            border_width=0,
            text_color=theme["text_on_accent"],
            font=UI_FONT_BOLD,
            command=self._confirm,
        ).pack(side="right", padx=(6, 0))

        ctk.CTkButton(
            btn_row,
            text="Cancel",
            width=90,
            fg_color=theme["bg_surface"],
            hover_color=theme["bg_hover"],
            border_color=theme["border"],
            border_width=1,
            text_color=theme["text_primary"],
            font=UI_FONT,
            command=self.destroy,
        ).pack(side="right")

        self.bind("<Return>", lambda _e: self._confirm())
        self.bind("<Escape>", lambda _e: self.destroy())

    def _confirm(self) -> None:
        val = self.var.get().strip()
        if val:
            self.result = val
        self.destroy()


class TemporarySortingBox(ctk.CTkFrame):
    """Collapsible staging tray for dragging, renaming, and relocating files."""

    def __init__(self, app: ctk.CTk, mode: str = "dark"):
        self.mode = mode
        self.theme = THEMES[mode]
        super().__init__(
            app,
            fg_color=self.theme["bg_panel"],
            border_color=self.theme["border"],
            border_width=1,
            corner_radius=8,
        )
        self._skip_auto_theme = True
        self.app = app
        self.staged_paths: list[Path] = []
        self.expanded = True
        self.recent_targets: list[str] = self._load_recent_targets()
        self._drag_ghost: tk.Toplevel | None = None
        self._drag_start: tuple[int, int] | None = None
        self._dragging = False
        self._drag_payload: list[Path] = []

        self._build_ui()
        self._bind_app_trees()

    def _load_recent_targets(self) -> list[str]:
        if TARGETS_FILE.exists():
            try:
                data = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return [str(x) for x in data if Path(x).exists()][:6]
            except Exception:
                pass
        return []

    def _save_recent_target(self, folder: Path) -> None:
        s = str(folder)
        self.recent_targets = [s] + [x for x in self.recent_targets if x != s]
        self.recent_targets = self.recent_targets[:6]
        try:
            TARGETS_FILE.write_text(json.dumps(self.recent_targets, indent=2), encoding="utf-8")
        except Exception:
            pass
        values = self.recent_targets if self.recent_targets else ["No recent folders"]
        self.target_menu.configure(values=values)
        self.target_var.set(values[0])

    def _build_ui(self) -> None:
        t = self.theme

        # Header Bar
        self.header = ctk.CTkFrame(self, fg_color=t["bg_surface"], corner_radius=6, height=38)
        self.header.pack(fill="x", padx=8, pady=(8, 4))

        self.toggle_btn = ctk.CTkButton(
            self.header,
            text="▼",
            width=28,
            height=26,
            fg_color=t["bg_panel"],
            hover_color=t["bg_hover"],
            border_color=t["border"],
            border_width=1,
            text_color=t["text_primary"],
            font=UI_FONT_BOLD,
            command=self.toggle_collapse,
        )
        self.toggle_btn.pack(side="left", padx=(6, 8), pady=5)

        self.title_lbl = ctk.CTkLabel(
            self.header,
            text="Temporary Sorting Box",
            text_color=t["text_primary"],
            font=HEADER_FONT,
        )
        self.title_lbl.pack(side="left", padx=(0, 10))

        self.count_var = tk.StringVar(value="0 files staged — drag files here or press Ctrl+B")
        self.count_lbl = ctk.CTkLabel(
            self.header,
            textvariable=self.count_var,
            text_color=t["text_secondary"],
            font=UI_FONT,
        )
        self.count_lbl.pack(side="left", padx=4)

        self.stage_btn = ctk.CTkButton(
            self.header,
            text="+ Stage Selected",
            width=125,
            height=28,
            fg_color=t["accent"],
            hover_color=t["accent_hover"],
            border_width=0,
            text_color=t["text_on_accent"],
            font=UI_FONT_BOLD,
            command=self.stage_from_active_trees,
        )
        self.stage_btn.pack(side="right", padx=(6, 8), pady=5)

        self.theme_btn = ctk.CTkButton(
            self.header,
            text="Light Mode" if self.mode == "dark" else "Dark Mode",
            width=92,
            height=28,
            fg_color=t["bg_panel"],
            hover_color=t["bg_hover"],
            border_color=t["border"],
            border_width=1,
            text_color=t["text_secondary"],
            font=UI_FONT,
            command=self.toggle_theme,
        )
        self.theme_btn.pack(side="right", padx=4, pady=5)

        # Collapsible Body
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=8, pady=(2, 8))

        self.tree_wrap = ctk.CTkFrame(
            self.body,
            fg_color=t["bg_panel"],
            border_color=t["border"],
            border_width=1,
            corner_radius=6,
        )
        self.tree_wrap.pack(fill="x", pady=(2, 8))

        cols = ("name", "ext", "size", "folder")
        self.box_tree = ttk.Treeview(self.tree_wrap, columns=cols, show="headings", height=4, selectmode="extended")
        self.box_tree.heading("name", text="Staged File Name")
        self.box_tree.heading("ext", text="Type")
        self.box_tree.heading("size", text="Size")
        self.box_tree.heading("folder", text="Current Folder")

        self.box_tree.column("name", width=270, anchor="w")
        self.box_tree.column("ext", width=75, anchor="center")
        self.box_tree.column("size", width=95, anchor="e")
        self.box_tree.column("folder", width=420, anchor="w")

        sb = ttk.Scrollbar(self.tree_wrap, orient="vertical", command=self.box_tree.yview)
        self.box_tree.configure(yscrollcommand=sb.set)
        self.box_tree.pack(side="left", fill="both", expand=True, padx=(1, 0), pady=1)
        sb.pack(side="right", fill="y", padx=(0, 1), pady=1)

        self.box_tree.bind("<Double-1>", lambda _e: self.open_selected())
        self.box_tree.bind("<F2>", lambda _e: self.rename_selected())
        self.box_tree.bind("<Delete>", lambda _e: self.unstage_selected())

        # Action Bar
        actions = ctk.CTkFrame(self.body, fg_color="transparent")
        actions.pack(fill="x")

        self.rename_btn = ctk.CTkButton(
            actions,
            text="Rename (F2)",
            width=110,
            height=29,
            fg_color=t["bg_surface"],
            hover_color=t["bg_hover"],
            border_color=t["border"],
            border_width=1,
            text_color=t["text_primary"],
            font=UI_FONT_BOLD,
            command=self.rename_selected,
        )
        self.rename_btn.pack(side="left", padx=(0, 6))

        self.prefix_btn = ctk.CTkButton(
            actions,
            text="Batch Prefix",
            width=105,
            height=29,
            fg_color=t["bg_surface"],
            hover_color=t["bg_hover"],
            border_color=t["border"],
            border_width=1,
            text_color=t["text_primary"],
            font=UI_FONT,
            command=self.batch_prefix_selected,
        )
        self.prefix_btn.pack(side="left", padx=(0, 6))

        self.unstage_btn = ctk.CTkButton(
            actions,
            text="Remove (Del)",
            width=110,
            height=29,
            fg_color=t["danger_bg"],
            hover_color=t["danger_hover"],
            border_color=t["danger_border"],
            border_width=1,
            text_color=t["danger_text"],
            font=UI_FONT,
            command=self.unstage_selected,
        )
        self.unstage_btn.pack(side="left", padx=(0, 12))

        # Move controls on the right
        self.move_all_btn = ctk.CTkButton(
            actions,
            text="Move All...",
            width=100,
            height=29,
            fg_color=t["accent"],
            hover_color=t["accent_hover"],
            border_width=0,
            text_color=t["text_on_accent"],
            font=UI_FONT_BOLD,
            command=lambda: self.move_items(move_all=True),
        )
        self.move_all_btn.pack(side="right", padx=(6, 0))

        self.move_sel_btn = ctk.CTkButton(
            actions,
            text="Move Selected...",
            width=125,
            height=29,
            fg_color=t["accent"],
            hover_color=t["accent_hover"],
            border_width=0,
            text_color=t["text_on_accent"],
            font=UI_FONT_BOLD,
            command=lambda: self.move_items(move_all=False),
        )
        self.move_sel_btn.pack(side="right", padx=(6, 0))

        self.quick_move_btn = ctk.CTkButton(
            actions,
            text="Quick Move",
            width=95,
            height=29,
            fg_color=t["bg_surface"],
            hover_color=t["bg_hover"],
            border_color=t["border"],
            border_width=1,
            text_color=t["text_primary"],
            font=UI_FONT_BOLD,
            command=self.quick_move_to_recent,
        )
        self.quick_move_btn.pack(side="right", padx=(6, 0))

        init_targets = self.recent_targets if self.recent_targets else ["No recent folders"]
        self.target_var = tk.StringVar(value=init_targets[0])
        self.target_menu = ctk.CTkOptionMenu(
            actions,
            variable=self.target_var,
            values=init_targets,
            width=210,
            height=29,
            fg_color=t["bg_surface"],
            button_color=t["bg_hover"],
            button_hover_color=t["accent"],
            text_color=t["text_primary"],
            font=UI_FONT,
        )
        self.target_menu.pack(side="right", padx=(4, 0))

        self.app.bind_all("<Control-b>", lambda _e: self.stage_from_active_trees())
        self.app.bind_all("<Control-B>", lambda _e: self.stage_from_active_trees())

    def toggle_theme(self) -> None:
        self.mode = "light" if self.mode == "dark" else "dark"
        self.theme = apply_standard_theme(self.app, mode=self.mode)
        t = self.theme

        self.configure(fg_color=t["bg_panel"], border_color=t["border"])
        self.header.configure(fg_color=t["bg_surface"])
        self.title_lbl.configure(text_color=t["text_primary"])
        self.count_lbl.configure(text_color=t["text_secondary"])
        self.tree_wrap.configure(fg_color=t["bg_panel"], border_color=t["border"])

        for btn in (self.toggle_btn, self.theme_btn):
            btn.configure(
                fg_color=t["bg_panel"],
                hover_color=t["bg_hover"],
                border_color=t["border"],
                text_color=t["text_primary"] if btn is self.toggle_btn else t["text_secondary"],
            )
        self.theme_btn.configure(text="Light Mode" if self.mode == "dark" else "Dark Mode")

        for btn in (self.rename_btn, self.prefix_btn, self.quick_move_btn):
            btn.configure(
                fg_color=t["bg_surface"],
                hover_color=t["bg_hover"],
                border_color=t["border"],
                text_color=t["text_primary"],
            )

        for btn in (self.stage_btn, self.move_all_btn, self.move_sel_btn):
            btn.configure(
                fg_color=t["accent"],
                hover_color=t["accent_hover"],
                text_color=t["text_on_accent"],
            )

        self.unstage_btn.configure(
            fg_color=t["danger_bg"],
            hover_color=t["danger_hover"],
            border_color=t["danger_border"],
            text_color=t["danger_text"],
        )
        self.target_menu.configure(
            fg_color=t["bg_surface"],
            button_color=t["bg_hover"],
            button_hover_color=t["accent"],
            text_color=t["text_primary"],
        )

    def toggle_collapse(self) -> None:
        if self.expanded:
            self.body.pack_forget()
            self.toggle_btn.configure(text="▲")
            self.expanded = False
        else:
            self.body.pack(fill="both", expand=True, padx=8, pady=(2, 8))
            self.toggle_btn.configure(text="▼")
            self.expanded = True

    def _collect_app_trees(self, root: tk.Misc) -> list[ttk.Treeview]:
        found: list[ttk.Treeview] = []
        for child in root.winfo_children():
            if isinstance(child, ttk.Treeview) and child is not self.box_tree:
                found.append(child)
            found.extend(self._collect_app_trees(child))
        return found

    def _extract_paths_from_tree(self, tree: ttk.Treeview) -> list[Path]:
        paths: list[Path] = []
        if hasattr(self.app, "_get_selected_items"):
            try:
                items = self.app._get_selected_items(tree)
                for it in items:
                    p = it.get("path")
                    if isinstance(p, Path) and p.is_file():
                        paths.append(p)
                if paths:
                    return paths
            except Exception:
                pass

        for iid in tree.selection():
            vals = tree.item(iid, "values") or ()
            for v in vals:
                cand = Path(str(v))
                if cand.is_file():
                    paths.append(cand)
                    break
        return paths

    def _bind_app_trees(self) -> None:
        for tree in self._collect_app_trees(self.app):
            tree.bind("<ButtonPress-1>", lambda e, t=tree: self._on_tree_press(e, t), add="+")
            tree.bind("<B1-Motion>", lambda e, t=tree: self._on_tree_motion(e, t), add="+")
            tree.bind("<ButtonRelease-1>", lambda e: self._on_tree_release(e), add="+")

    def _on_tree_press(self, event: tk.Event, tree: ttk.Treeview) -> None:
        self._drag_start = (event.x_root, event.y_root)
        self._dragging = False
        self._drag_payload = []

    def _is_over_box(self, x_root: int, y_root: int) -> bool:
        bx1 = self.winfo_rootx()
        by1 = self.winfo_rooty()
        bx2 = bx1 + self.winfo_width()
        by2 = by1 + self.winfo_height()
        return bx1 <= x_root <= bx2 and by1 <= y_root <= by2

    def _on_tree_motion(self, event: tk.Event, tree: ttk.Treeview) -> None:
        if not self._drag_start:
            return
        dx = abs(event.x_root - self._drag_start[0])
        dy = abs(event.y_root - self._drag_start[1])
        if not self._dragging and (dx > 10 or dy > 10):
            payload = self._extract_paths_from_tree(tree)
            if not payload:
                return
            self._dragging = True
            self._drag_payload = payload
            self._show_drag_ghost(event.x_root, event.y_root, len(payload), over=False)

        if self._dragging:
            over = self._is_over_box(event.x_root, event.y_root)
            self.configure(border_color=self.theme["accent"] if over else self.theme["border"])
            self._show_drag_ghost(event.x_root, event.y_root, len(self._drag_payload), over=over)

    def _on_tree_release(self, event: tk.Event) -> None:
        self._destroy_drag_ghost()
        self.configure(border_color=self.theme["border"])
        if self._dragging and self._drag_payload and self._is_over_box(event.x_root, event.y_root):
            self.add_files(self._drag_payload)
        self._dragging = False
        self._drag_start = None
        self._drag_payload = []

    def _show_drag_ghost(self, x_root: int, y_root: int, count: int, over: bool) -> None:
        t = self.theme
        if self._drag_ghost is None:
            ghost = tk.Toplevel(self.app)
            ghost.overrideredirect(True)
            ghost.attributes("-topmost", True)
            lbl = tk.Label(
                ghost,
                font=UI_FONT_BOLD,
                padx=10,
                pady=5,
                bd=1,
                relief="solid",
            )
            lbl.pack()
            self._drag_ghost = ghost
            self._ghost_label = lbl

        if over:
            self._ghost_label.configure(
                text=f"Drop to stage {count} file(s)",
                bg=t["accent"],
                fg=t["text_on_accent"],
            )
        else:
            self._ghost_label.configure(
                text=f"Move {count} file(s) to Sorting Box",
                bg=t["bg_surface"],
                fg=t["text_primary"],
            )
        self._drag_ghost.geometry(f"+{x_root + 16}+{y_root + 14}")

    def _destroy_drag_ghost(self) -> None:
        if self._drag_ghost is not None:
            try:
                self._drag_ghost.destroy()
            except Exception:
                pass
            self._drag_ghost = None

    def stage_from_active_trees(self) -> None:
        collected: list[Path] = []
        for tree in self._collect_app_trees(self.app):
            collected.extend(self._extract_paths_from_tree(tree))
        if not collected:
            self._set_status("Select one or more files first, then drag or press Ctrl+B.")
            return
        self.add_files(collected)

    def add_files(self, paths: list[Path]) -> None:
        if not self.expanded:
            self.toggle_collapse()
        existing = {p.resolve() for p in self.staged_paths if p.exists()}
        added = 0
        for p in paths:
            if p.is_file() and p.resolve() not in existing:
                self.staged_paths.append(p)
                existing.add(p.resolve())
                added += 1
        self._refresh_box_tree()
        if added:
            self._set_status(f"Staged {added} file(s) in Temporary Sorting Box.")

    def _refresh_box_tree(self) -> None:
        for iid in self.box_tree.get_children():
            self.box_tree.delete(iid)

        valid_paths: list[Path] = []
        total_size = 0
        for idx, p in enumerate(self.staged_paths):
            if not p.exists():
                continue
            valid_paths.append(p)
            sz = p.stat().st_size
            total_size += sz
            ext = p.suffix.upper().lstrip(".") or "FILE"
            self.box_tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(p.name, ext, _fmt_size(sz), str(p.parent)),
            )
        self.staged_paths = valid_paths
        if valid_paths:
            self.count_var.set(f"{len(valid_paths)} file(s) staged • {_fmt_size(total_size)}")
        else:
            self.count_var.set("0 files staged — drag files here or press Ctrl+B")

    def _get_box_selected_indices(self) -> list[int]:
        indices: list[int] = []
        for iid in self.box_tree.selection():
            try:
                indices.append(int(iid))
            except ValueError:
                pass
        return sorted(indices)

    def open_selected(self) -> None:
        indices = self._get_box_selected_indices()
        if not indices:
            return
        p = self.staged_paths[indices[0]]
        if p.exists():
            threading.Thread(target=os.startfile, args=(str(p),), daemon=True).start()

    def rename_selected(self) -> None:
        indices = self._get_box_selected_indices()
        if not indices:
            messagebox.showinfo("Sorting Box", "Select a file inside the Temporary Sorting Box to rename.")
            return
        idx = indices[0]
        target = self.staged_paths[idx]
        if not target.exists():
            self._refresh_box_tree()
            return

        dlg = CleanRenameDialog(
            self.app,
            title="Rename Staged File",
            prompt=f"New name for: {target.name}",
            initial_value=target.name,
            theme=self.theme,
        )
        self.app.wait_window(dlg)
        if not dlg.result or dlg.result == target.name:
            return

        new_name = dlg.result
        if INVALID_WIN_CHARS.search(new_name):
            messagebox.showerror("Invalid Name", 'Filename cannot contain <>:"/\\|?*')
            return

        if target.suffix and "." not in new_name:
            new_name += target.suffix

        dest = target.with_name(new_name)
        if dest.exists():
            messagebox.showerror("Name Exists", f"'{new_name}' already exists in {target.parent}.")
            return

        try:
            target.rename(dest)
            self.staged_paths[idx] = dest
            self._refresh_box_tree()
            self._set_status(f"Renamed to {dest.name}")
        except Exception as exc:
            messagebox.showerror("Rename Failed", f"Could not rename file:\n{exc}")

    def batch_prefix_selected(self) -> None:
        indices = self._get_box_selected_indices()
        if not indices:
            messagebox.showinfo("Sorting Box", "Select one or more staged files to add a prefix.")
            return

        dlg = CleanRenameDialog(
            self.app,
            title="Batch Prefix Staged Files",
            prompt=f"Prefix to prepend to {len(indices)} staged file(s):",
            initial_value="Sorted_",
            theme=self.theme,
        )
        self.app.wait_window(dlg)
        if not dlg.result:
            return

        prefix = dlg.result
        if INVALID_WIN_CHARS.search(prefix):
            messagebox.showerror("Invalid Prefix", 'Prefix cannot contain <>:"/\\|?*')
            return

        renamed = 0
        for idx in indices:
            src = self.staged_paths[idx]
            if not src.exists():
                continue
            dst = src.with_name(f"{prefix}{src.name}")
            if not dst.exists():
                try:
                    src.rename(dst)
                    self.staged_paths[idx] = dst
                    renamed += 1
                except Exception:
                    pass
        self._refresh_box_tree()
        self._set_status(f"Prefixed {renamed} staged file(s) with '{prefix}'.")

    def unstage_selected(self) -> None:
        indices = self._get_box_selected_indices()
        if not indices:
            return
        keep = [p for i, p in enumerate(self.staged_paths) if i not in set(indices)]
        self.staged_paths = keep
        self._refresh_box_tree()
        self._set_status(f"Removed {len(indices)} file(s) from Sorting Box (originals kept).")

    def _safe_destination_path(self, dest_dir: Path, filename: str) -> Path:
        candidate = dest_dir / filename
        if not candidate.exists():
            return candidate
        stem = Path(filename).stem
        suffix = Path(filename).suffix
        counter = 1
        while True:
            cand = dest_dir / f"{stem} ({counter}){suffix}"
            if not cand.exists():
                return cand
            counter += 1

    def quick_move_to_recent(self) -> None:
        chosen = self.target_var.get()
        dest_dir = Path(chosen)
        if not chosen or chosen == "No recent folders" or not dest_dir.is_dir():
            self.move_items(move_all=False)
            return
        self._execute_move(dest_dir, move_all=False)

    def move_items(self, move_all: bool = False) -> None:
        if not self.staged_paths:
            messagebox.showinfo("Sorting Box Empty", "Drag or stage files into the Sorting Box first.")
            return
        if not move_all and not self._get_box_selected_indices():
            messagebox.showinfo("No Selection", "Select files in the Sorting Box or click 'Move All...'.")
            return

        folder = filedialog.askdirectory(title="Select Target Folder for Staged Files")
        if not folder:
            return
        dest_dir = Path(folder)
        self._save_recent_target(dest_dir)
        self._execute_move(dest_dir, move_all=move_all)

    def _execute_move(self, dest_dir: Path, move_all: bool) -> None:
        if move_all:
            target_indices = set(range(len(self.staged_paths)))
        else:
            target_indices = set(self._get_box_selected_indices())

        moved = 0
        remaining: list[Path] = []
        for idx, src in enumerate(self.staged_paths):
            if idx not in target_indices:
                remaining.append(src)
                continue
            if not src.exists():
                continue
            try:
                final_dst = self._safe_destination_path(dest_dir, src.name)
                shutil.move(str(src), str(final_dst))
                moved += 1
            except Exception as exc:
                remaining.append(src)
                messagebox.showerror("Move Error", f"Failed to move {src.name}:\n{exc}")

        self.staged_paths = remaining
        self._refresh_box_tree()
        self._set_status(f"Moved {moved} file(s) to {dest_dir}")

    def _set_status(self, msg: str) -> None:
        if hasattr(self.app, "quick_info_var"):
            try:
                self.app.quick_info_var.set(msg)
            except Exception:
                pass


def attach_neon_sorting_box(app: ctk.CTk, mode: str = "dark") -> TemporarySortingBox:
    """Applies the eye-friendly standard theme and docks the Temporary Sorting Box."""
    apply_standard_theme(app, mode=mode)
    box = TemporarySortingBox(app, mode=mode)
    box.pack(side="bottom", fill="x", padx=10, pady=(4, 10))
    app.sorting_box = box
    return box


attach_sorting_box = attach_neon_sorting_box
