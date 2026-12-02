# User Guide

## Command-Line (Batch & Single File) Usage

By default, **Crea EPUB** scans `Input/` for `.pdf` files and generates one `.epub` ebook per PDF inside `Output/`:

```bash
python3 crea_epub.py
```

### CLI Options

| Flag | Description |
| :--- | :--- |
| `-i`, `--input <path>` | Input folder containing `.pdf` files, or path to a single `.pdf` file (default: `./Input`) |
| `-o`, `--output <dir>` | Destination folder for generated `.epub` files (default: `./Output`) |
| `--gui` | Launch the native Win32 GUI on Windows 10/11 (falls back to batch mode on Linux/macOS) |
| `--cli` | Force command-line batch execution |

Examples:
```bash
# Convert a custom folder
python3 crea_epub.py -i ~/Books/PDFs -o ~/Books/EPUBs

# Convert a single PDF file
python3 crea_epub.py -i "~/Books/Title - Author.pdf" -o ~/Books/EPUBs
```

> **Tip:** Naming input files as `Title - Author.pdf` helps Crea EPUB automatically populate EPUB title and author metadata when PDF metadata is missing.

---

## Building the Windows 10/11 Portable Package (from Linux)

Run `build_windows_portable.py` to automatically download Python 3.12 Embeddable (amd64) and the Windows `pymupdf` wheel, assembling native PE64 executables (`CreaEpub.exe` and `CreaEpub_CLI.exe`):

```bash
./.venv/bin/python build_windows_portable.py
```

Outputs created in the project directory:
- `CreaEpub_Windows_Portable/` — ready-to-use portable folder
- `CreaEpub_Windows_Portable.zip` — compressed archive ready to share or copy to USB
