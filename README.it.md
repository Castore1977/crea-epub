# Crea EPUB

> **Lingue:** [English](README.md) | **Italiano**

Convertitore batch intelligente **100% offline** da **PDF** a libri elettronici **EPUB 2/3** validi, puliti e ben impaginati — progettato specificamente per libri e romanzi in lingua italiana.

Elimina automaticamente immagini, intestazioni, piè di pagina, numeri di pagina e watermark amatoriali, riconosce i capitoli (numeri arabi, romani, in lettere italiane come *"Uno".."Diciotto"*, *"Prologo"*, *"Nota"*), ricostruisce paragrafi fluidi a cavallo di pagina, preserva corsivi/grassetti e battute di dialogo, e corregge gli errori OCR italiani rispettando i dialetti d'autore.

---

## Funzionalità Principali

- **Estrazione Puramente Testuale e Tipografia Pulita:** Ignora le immagini raster nei PDF e filtra numeri di pagina, testatine/piè di pagina e watermark.
- **Riconoscimento Intelligente dei Capitoli:** Individua numeri arabi, romani, numeri in lettere italiane, sezioni letterarie e titoli centrati/ingranditi.
- **Ricostruzione Paragrafi e Dialoghi:** De-sillabazione intelligente a cavallo di riga e di pagina (preservando le parole composte), separazione delle battute di dialogo e mantenimento di corsivi/grassetti inline.
- **Correttore OCR Italiano Conservativo (100% Offline):** Corregge mojibake, ligature PDF, accenti mancanti, apostrofi usati come accenti e parole fuse, lasciando intatti i dialetti letterari.
- **Generatore Nativo EPUB 2/3 Ibrido:** Produce OCF, OPF, NCX, EPUB3 Nav e CSS pulito senza librerie aggiuntive oltre a **PyMuPDF**.
- **Batch CLI + Builder Windows Portable:** Conversione batch `Input/` → `Output/` (o singolo PDF) su Linux/macOS/Windows, più `build_windows_portable.py` per creare un pacchetto Windows x64 Portable "zero-install" (`CreaEpub.exe` con GUI nativa Win32 + `CreaEpub_CLI.exe`).

---

## Download Rapidi (Ultima Release)

- **Manuale Italiano (PDF):** [Manuale_IT.pdf](https://github.com/Castore1977/crea-epub/releases/latest/download/Manuale_IT.pdf)
- **English Manual (PDF):** [Manual_EN.pdf](https://github.com/Castore1977/crea-epub/releases/latest/download/Manual_EN.pdf)
- **Archivio Sorgenti:** [Tutte le Release](https://github.com/Castore1977/crea-epub/releases/latest)

---

## Avvio Rapido (Linux)

```bash
git clone https://github.com/Castore1977/crea-epub.git
cd crea-epub
./install.sh

# Inserisci i file .pdf nella cartella Input/, poi esegui:
./.venv/bin/python crea_epub.py

# Oppure converti un singolo file PDF:
./.venv/bin/python crea_epub.py -i /percorso/al/libro.pdf -o ./Output
```

---

## Documentazione

- [Guida all'Installazione (Linux, Windows e macOS)](docs/it/installazione.md)
- [Guida all'Uso e Creazione Pacchetto Windows Portable](docs/it/guida-uso.md)

---

## Esecuzione dei Test

```bash
./.venv/bin/python -m unittest discover -s tests -v
```

---

## Licenza

Rilasciato sotto licenza [GNU General Public License v3.0 o successiva](LICENSE).
