# Guida all'Uso

## Uso da Riga di Comando (Batch e Singolo File)

Per impostazione predefinita, **Crea EPUB** elabora tutti i file `.pdf` presenti in `Input/` e genera un ebook `.epub` per ciascun file dentro `Output/`:

```bash
python3 crea_epub.py
```

### Opzioni CLI

| Opzione | Descrizione |
| :--- | :--- |
| `-i`, `--input <percorso>` | Cartella contenente i `.pdf` oppure percorso di un singolo file `.pdf` (predefinito: `./Input`) |
| `-o`, `--output <dir>` | Cartella di destinazione per gli `.epub` generati (predefinito: `./Output`) |
| `--gui` | Avvia la GUI nativa Win32 su Windows 10/11 (su Linux/macOS esegue la conversione batch) |
| `--cli` | Forza l'esecuzione batch da riga di comando |

Esempi:
```bash
# Converti un'intera cartella personalizzata
python3 crea_epub.py -i ~/Libri/PDF -o ~/Libri/EPUB

# Converti un singolo file PDF
python3 crea_epub.py -i "~/Libri/Titolo - Autore.pdf" -o ~/Libri/EPUB
```

> **Suggerimento:** Nominare i file come `Titolo - Autore.pdf` consente a Crea EPUB di compilare automaticamente i metadati di titolo e autore quando mancano nel PDF.

---

## Creare il Pacchetto Windows 10/11 Portable (da Linux)

Esegui `build_windows_portable.py` per scaricare automaticamente Python 3.12 Embeddable (amd64) e la wheel Windows di `pymupdf`, generando gli eseguibili nativi PE64 (`CreaEpub.exe` e `CreaEpub_CLI.exe`):

```bash
./.venv/bin/python build_windows_portable.py
```

Output generati nella directory del progetto:
- `CreaEpub_Windows_Portable/` — cartella portabile pronta all'uso
- `CreaEpub_Windows_Portable.zip` — archivio ZIP pronto da condividere o copiare su chiavetta USB
