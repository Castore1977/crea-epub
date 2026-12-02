# Guida all'Installazione

## Prerequisiti

- **Python 3.10+** (con `venv` e `pip`)

---

## Linux (Piattaforma Principale)

1. Clona il repository ed esegui l'installer:
   ```bash
   git clone https://github.com/Castore1977/crea-epub.git
   cd crea-epub
   ./install.sh
   ```
2. Avvia la conversione batch (`Input/` → `Output/`):
   ```bash
   ./.venv/bin/python crea_epub.py
   ```
   *(Suggerimento: `crea_epub.py` rileva e riavvia automaticamente l'interprete dentro `.venv` anche se lanciato con `python3 crea_epub.py`.)*

### Disinstallazione (Linux)

```bash
./uninstall.sh
```
Rimuove `.venv` e `__pycache__` senza toccare i tuoi libri in `Input/` e `Output/`.

---

## Windows

### Opzione A: Pacchetto Windows Portable (Zero-Install)
Genera la cartella portabile Windows x64 da Linux con `build_windows_portable.py` (vedi [Guida all'Uso](guida-uso.md)), copia `CreaEpub_Windows_Portable/` su qualsiasi PC Windows 10/11 e fai doppio clic su `CreaEpub.exe` (GUI nativa Win32) oppure `Avvia_CreaEpub.bat`.

### Opzione B: Python Nativo su Windows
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
