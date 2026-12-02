# Crea EPUB

> **Languages:** **English** | [Italiano](README.it.md)

An intelligent, **100% offline** batch converter from **PDF** to clean, valid, standards-compliant **EPUB 2/3** ebooks — designed specifically for Italian books and novels.

It strips embedded images, headers, footers, page numbers, and amateur collection watermarks, detects chapters automatically (Arabic, Roman, Italian words like *"Uno".."Diciotto"*, *"Prologo"*, *"Nota"*), reconstructs flowing paragraphs across page breaks, preserves inline italics/bold and dialogue turns, and fixes Italian OCR glitches while preserving literary dialects.

---

## Features

- **Pure-Text Extraction & Clean Typography:** Ignores PDF raster images and filters page numbers, running headers/footers, and watermarks.
- **Smart Chapter Detection:** Recognizes Arabic/Roman numerals, spelled-out Italian numbers, literary sections, and centered/large headings.
- **Fluid Paragraph & Dialogue Reconstruction:** De-hyphenates across lines and pages (preserving compound words), separates dialogue turns, and keeps inline bold/italics.
- **Conservative Italian OCR Corrector (100% Offline):** Fixes mojibake, ligatures, missing accents, apostrophe accents, and fused words while leaving regional dialects intact.
- **Native Hybrid EPUB 2/3 Generator:** Generates valid OCF, OPF, NCX, EPUB3 Navigation, and clean CSS with zero extra libraries beyond **PyMuPDF**.
- **CLI Batch + Windows Portable Builder:** Batch convert `Input/` → `Output/` (or a single PDF) from Linux/macOS/Windows, plus `build_windows_portable.py` to build a zero-install Windows x64 Portable bundle (`CreaEpub.exe` native Win32 GUI + `CreaEpub_CLI.exe`).

---

## Quick Downloads (Latest Release)

- **English Manual (PDF):** [Manual_EN.pdf](https://github.com/Castore1977/crea-epub/releases/latest/download/Manual_EN.pdf)
- **Manuale Italiano (PDF):** [Manuale_IT.pdf](https://github.com/Castore1977/crea-epub/releases/latest/download/Manuale_IT.pdf)
- **Source Archive:** [All Releases](https://github.com/Castore1977/crea-epub/releases/latest)

---

## Quick Start (Linux)

```bash
git clone https://github.com/Castore1977/crea-epub.git
cd crea-epub
./install.sh

# Place your .pdf files inside Input/, then run:
./.venv/bin/python crea_epub.py

# Or convert a single PDF file:
./.venv/bin/python crea_epub.py -i /path/to/book.pdf -o ./Output
```

---

## Documentation

- [Installation Guide (Linux, Windows & macOS)](docs/en/installation.md)
- [User Guide & Windows Portable Builder](docs/en/user-guide.md)

---

## Running Tests

```bash
./.venv/bin/python -m unittest discover -s tests -v
```

---

## License

Licensed under the [GNU General Public License v3.0 or later](LICENSE).
