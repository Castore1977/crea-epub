# Installation Guide

## Prerequisites

- **Python 3.10+** (with `venv` and `pip`)

---

## Linux (Primary Platform)

1. Clone the repository and run the installer:
   ```bash
   git clone https://github.com/Castore1977/crea-epub.git
   cd crea-epub
   ./install.sh
   ```
2. Run batch conversion (`Input/` → `Output/`):
   ```bash
   ./.venv/bin/python crea_epub.py
   ```
   *(Tip: `crea_epub.py` automatically detects and re-executes using `.venv` even if invoked with system `python3 crea_epub.py`.)*

### Uninstall (Linux)

```bash
./uninstall.sh
```
This removes `.venv` and `__pycache__` without deleting your books in `Input/` or `Output/`.

---

## Windows

### Option A: Windows Portable Bundle (Zero-Install)
Build a self-contained Windows x64 portable folder from Linux using `build_windows_portable.py` (see [User Guide](user-guide.md)), copy `CreaEpub_Windows_Portable/` to any Windows 10/11 PC, and double-click `CreaEpub.exe` (native Win32 GUI) or `Avvia_CreaEpub.bat`.

### Option B: Native Windows Python
```powershell
git clone https://github.com/Castore1977/crea-epub.git
cd crea-epub
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python crea_epub.py --gui
```

---

## macOS

```bash
git clone https://github.com/Castore1977/crea-epub.git
cd crea-epub
./install.sh
./.venv/bin/python crea_epub.py
```
