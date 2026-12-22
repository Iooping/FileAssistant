import ctypes
import os
import re
import string
from pathlib import Path
import customtkinter as ctk

DRIVE_TYPES = {
    2: "USB",
    3: "Drive",
    4: "Network",
    5: "CD/DVD",
    6: "RAM",
}

DRIVE_PREFIX_RE = re.compile(r"^([A-Za-z]:\\)")


def get_connected_drives() -> list[dict]:
    """Returns all actively mounted Windows drives, ignoring ejected/empty USB slots."""
    kernel32 = ctypes.windll.kernel32
    old_mode = kernel32.SetErrorMode(0x0001)
    drives: list[dict] = []
    try:
        bitmask = kernel32.GetLogicalDrives()
        for idx, letter in enumerate(string.ascii_uppercase):
            if not (bitmask & (1 << idx)):
                continue
            root = f"{letter}:\\"
            dtype = kernel32.GetDriveTypeW(ctypes.c_wchar_p(root))
            if dtype in (0, 1):
                continue

            vol_buf = ctypes.create_unicode_buffer(261)
            fs_buf = ctypes.create_unicode_buffer(261)
            ok = kernel32.GetVolumeInformationW(
                ctypes.c_wchar_p(root),
                vol_buf,
                261,
                None,
                None,
                None,
                fs_buf,
                261,
            )
            # Skip removable/optical drives with no media inserted (prevents ghost drives after unplug)
            if dtype in (2, 5) and not ok:
                continue
            if not os.path.exists(root):
                continue

            raw_label = vol_buf.value.strip() if ok else ""
            if letter == "C":
                label = raw_label or "Windows"
                display = f"{root} ({label})"
            elif dtype == 2:
                label = raw_label or "Flash Drive"
                display = f"{root} ({label} - USB)"
            else:
                type_tag = DRIVE_TYPES.get(dtype, "External")
                label = raw_label or "External Drive"
                display = f"{root} ({label} - {type_tag})"

            drives.append(
                {
                    "letter": letter,
                    "root": root,
                    "type": dtype,
                    "is_external": dtype == 2 or (dtype == 3 and letter != "C"),
                    "label": label,
                    "display": display,
                }
            )
    finally:
        kernel32.SetErrorMode(old_mode)
    return drives


def build_scan_scope_options(
    drives: list[dict] | None = None, base_options: list[str] | None = None
) -> list[str]:
    """Preserves existing local scope labels and appends All Drives + connected drives."""
    if drives is None:
        drives = get_connected_drives()

    options: list[str] = []
    if base_options:
        for opt in base_options:
            if opt != "All Drives (Local + External)" and not DRIVE_PREFIX_RE.match(opt):
                if opt not in options:
                    options.append(opt)
    if not options:
        options = ["User Folders", "All Local Drives"]

    if "All Drives (Local + External)" not in options:
        options.append("All Drives (Local + External)")

    for d in drives:
        if d["display"] not in options:
            options.append(d["display"])
    return options


def resolve_scope_roots(scope_text: str) -> list[Path] | None:
    """Resolves external/specific drive Scan Scope selections to Path roots."""
    if not scope_text:
        return None
    cleaned = scope_text.strip()
    if cleaned == "All Drives (Local + External)":
        return [Path(d["root"]) for d in get_connected_drives() if Path(d["root"]).exists()]
    match = DRIVE_PREFIX_RE.match(cleaned)
    if match:
        root = Path(match.group(1).upper())
        return [root] if root.exists() else []
    return None


def _is_scope_widget(widget) -> bool:
    cls_name = widget.__class__.__name__
    if cls_name not in ("CTkOptionMenu", "CTkComboBox", "CTkSegmentedButton", "Combobox"):
        return False
    try:
        vals = [str(v) for v in (widget.cget("values") or [])]
        cur = str(widget.get())
        all_texts = vals + [cur]
        if any(
            ("User Folders" in t or "All Local Drives" in t or "All Drives" in t or DRIVE_PREFIX_RE.match(t))
            for t in all_texts
        ):
            return True
        parent = getattr(widget, "master", None)
        if parent is not None:
            for sib in parent.winfo_children():
                if sib is not widget and hasattr(sib, "cget"):
                    try:
                        lbl = str(sib.cget("text") or "")
                        if "scan scope" in lbl.lower():
                            return True
                    except Exception:
                        pass
    except Exception:
        pass
    return False


def _find_scope_widgets(root_widget) -> list:
    found = []
    for child in root_widget.winfo_children():
        if _is_scope_widget(child):
            found.append(child)
        found.extend(_find_scope_widgets(child))
    return found


def attach_external_drive_support(app: ctk.CTk) -> None:
    """Hot-plug watcher that keeps every Scan Scope menu updated live."""
    if getattr(app, "_external_drive_watcher_active", False):
        return
    app._external_drive_watcher_active = True

    state = {"last_sig": None, "base_map": {}, "bound_ids": set()}

    def _sync_drives(force: bool = False) -> None:
        drives = get_connected_drives()
        sig = tuple(d["display"] for d in drives)
        widgets = _find_scope_widgets(app)

        if sig != state["last_sig"] or force or any(id(w) not in state["bound_ids"] for w in widgets):
            old_sig = state["last_sig"]
            state["last_sig"] = sig

            for w in widgets:
                wid = id(w)
                try:
                    cur_vals = [str(v) for v in (w.cget("values") or [])]
                    if wid not in state["base_map"]:
                        state["base_map"][wid] = cur_vals
                    options = build_scan_scope_options(drives, state["base_map"][wid])
                    cur = str(w.get())
                    w.configure(values=options)
                    if cur not in options:
                        w.set(options[0])
                    if wid not in state["bound_ids"]:
                        state["bound_ids"].add(wid)
                        w.bind("<Button-1>", lambda _e: _sync_drives(True), add="+")
                except Exception:
                    pass

            if not force and old_sig is not None and sig != old_sig:
                added = [s for s in sig if s not in old_sig]
                removed = [s for s in old_sig if s not in sig]
                if added and hasattr(app, "quick_info_var"):
                    try:
                        app.quick_info_var.set(f"External drive connected: {added[0]}")
                    except Exception:
                        pass
                elif removed and hasattr(app, "quick_info_var"):
                    try:
                        app.quick_info_var.set(f"Drive disconnected: {removed[0]}")
                    except Exception:
                        pass

        app.after(1000, lambda: _sync_drives(False))

    app.after(200, lambda: _sync_drives(True))
