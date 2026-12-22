# File Assistant

A Windows desktop app by [Joshua Cordova](https://cordova-portfolio.vercel.app/) for taming messy folders — sort, preview, rename, and understand what's eating your storage, without losing track of what moved where.

Built with Python and CustomTkinter. Part of Joshua's personal software network alongside [Study Buddy](https://github.com/Iooping/StudyBuddy); both are showcased on his [portfolio](https://cordova-portfolio.vercel.app/).

## Features

- **Smart sorting** — classifies files into Documents, Images, Videos, Audio, Archives, Installers, and Code, with contextual subfolders (for example by document, image, audio, or video type)
- **Temporary Sorting Box** — a drag-and-drop staging area for files you want to route to chosen target folders
- **Storage analytics** — see which categories, ages, and drives are consuming space
- **External drive support** — scan scopes that include connected USB/external drives
- **Folder watching** — monitor a folder and organize new files as they arrive
- **Previews & metadata** — inspect document text, image EXIF, audio tags, and PDF/Word content before deciding
- **Undo history** — moves are recorded so an organizing run can be rolled back
- **Safe deletes** — sends files to the Recycle Bin instead of deleting permanently

## Run from source

Requires Windows and Python 3.11+.

```powershell
pip install -r requirements.txt
python file_assistant.py
```

Optional preview libraries (Pillow, mutagen, PyMuPDF, python-docx) are included in `requirements.txt`; the app degrades gracefully if one is missing.

## Build the Windows app

```powershell
pip install pyinstaller
pyinstaller FileAssistant.spec
```

The packaged app is produced under `dist/FileAssistant/`. Note: `FileAssistant.spec` references a local `app.ico` icon file that is not tracked in this repository — add your own `app.ico` beside the spec, or remove the `icon=` line, before building.

## Project layout

| File | Purpose |
| --- | --- |
| `file_assistant.py` | Main application: sorting engine, previews, folder watching, undo |
| `neon_sorting_box.py` | Temporary Sorting Box staging UI |
| `storage_analytics.py` | Storage analytics tab |
| `external_drives.py` | External/USB drive detection and scan scopes |
| `FileAssistant.spec` | PyInstaller packaging configuration |

Runtime data (undo history, sorting-box targets) is stored locally under `%LOCALAPPDATA%\FileAssistant` and is never committed.

## Author

Joshua Cordova — Computer Engineering graduate building systems and studying semiconductors in Taiwan.
Portfolio: https://cordova-portfolio.vercel.app/ · GitHub: https://github.com/Iooping
