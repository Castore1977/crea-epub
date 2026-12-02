#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Builder per la distribuzione Windows 10 / Windows 11 Portabile (Zero Installazione)
di "Crea EPUB".

Assembla in locale (sfruttando la build_cache offline):
1. Python 3.12.8 Embeddable Package ufficiale per Windows 64-bit (win_amd64)
2. Ruota precompilata Windows 64-bit di PyMuPDF (cp312-win_amd64.whl)
3. Launcher eseguibili nativi Windows 64-bit:
   - CreaEpub.exe     (GUI Nativa Windows 10/11 senza console)
   - CreaEpub_CLI.exe (Riga di comando per automazione / batch)
   - Avvia_CreaEpub.bat
4. Cartella portabile `CreaEpub_Windows_Portable/` e archivio `CreaEpub_Windows_Portable.zip`
"""

from __future__ import annotations

import io
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path


PYTHON_EMBED_VERSION = "3.12.8"
PYTHON_EMBED_URL = f"https://www.python.org/ftp/python/{PYTHON_EMBED_VERSION}/python-{PYTHON_EMBED_VERSION}-embed-amd64.zip"


def build_windows_exe(
    stub_exe_path: Path,
    shebang_rel_interpreter: str,
    main_code: str,
    output_exe_path: Path,
) -> None:
    """
    Costruisce un eseguibile PE64 nativo Windows (PEP 441 / distlib Simple Launcher):
    [stub PE64 (w64.exe o t64.exe)] + [#!<launcher_dir>\\runtime\\pythonw.exe\\r\\n] + [zip payload con __main__.py]
    """
    stub_bytes = stub_exe_path.read_bytes()
    shebang_bytes = f"#!{shebang_rel_interpreter}\r\n".encode("utf-8")

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("__main__.py", main_code.encode("utf-8"))
    zip_bytes = zip_buf.getvalue()

    output_exe_path.parent.mkdir(parents=True, exist_ok=True)
    output_exe_path.write_bytes(stub_bytes + shebang_bytes + zip_bytes)


def main() -> int:
    root_dir = Path(__file__).resolve().parent
    cache_dir = root_dir / "build_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    dist_dir = root_dir / "CreaEpub_Windows_Portable"
    if dist_dir.exists():
        shutil.rmtree(dist_dir)
    runtime_dir = dist_dir / "runtime"
    site_packages_dir = runtime_dir / "Lib" / "site-packages"
    site_packages_dir.mkdir(parents=True, exist_ok=True)

    # 1. Usa o scarica Python Embeddable Windows amd64
    embed_zip = cache_dir / f"python-{PYTHON_EMBED_VERSION}-embed-amd64.zip"
    if not embed_zip.is_file():
        print(f"[1/5] Scaricamento Python {PYTHON_EMBED_VERSION} Windows Embeddable (amd64)...")
        urllib.request.urlretrieve(PYTHON_EMBED_URL, embed_zip)
    else:
        print(f"[1/5] Uso Python Embeddable in cache: {embed_zip.name}")

    print("[2/5] Estrazione runtime Python Windows 64-bit...")
    with zipfile.ZipFile(embed_zip, "r") as zf:
        zf.extractall(runtime_dir)

    # Configura python312._pth per abilitare Lib/site-packages e la directory radice dell'app
    pth_files = list(runtime_dir.glob("python*._pth"))
    if not pth_files:
        raise RuntimeError("File python*._pth non trovato nel pacchetto embeddable.")
    for pth_file in pth_files:
        zip_name = pth_file.stem + ".zip"
        pth_content = (
            f"{zip_name}\r\n"
            f".\r\n"
            f"Lib\\site-packages\r\n"
            f"..\r\n"
            f"import site\r\n"
        )
        pth_file.write_bytes(pth_content.encode("utf-8"))

    # 2. Usa o scarica la wheel Windows 64-bit di PyMuPDF
    wheel_dir = cache_dir / "wheels_win_amd64"
    wheel_dir.mkdir(parents=True, exist_ok=True)
    existing_wheels = list(wheel_dir.glob("pymupdf-*.whl")) + list(wheel_dir.glob("PyMuPDF-*.whl"))
    if not existing_wheels:
        print("[3/5] Scaricamento wheel Windows 64-bit (win_amd64) di PyMuPDF...")
        pip_exe = root_dir / ".venv" / "bin" / "pip"
        cmd = [
            str(pip_exe), "download",
            "--only-binary=:all:",
            "--no-deps",
            "--platform", "win_amd64",
            "--python-version", "312",
            "--implementation", "cp",
            "--abi", "cp312",
            "-d", str(wheel_dir),
            "pymupdf",
        ]
        subprocess.run(cmd, check=True)
        existing_wheels = list(wheel_dir.glob("pymupdf-*.whl")) + list(wheel_dir.glob("PyMuPDF-*.whl"))

    if not existing_wheels:
        raise RuntimeError("Impossibile trovare la wheel win_amd64 di PyMuPDF.")

    pymupdf_wheel = existing_wheels[0]
    print(f"[3/5] Estrazione {pymupdf_wheel.name} in runtime/Lib/site-packages...")
    with zipfile.ZipFile(pymupdf_wheel, "r") as zf:
        zf.extractall(site_packages_dir)

    # 3. Copia crea_epub.py e genera gli eseguibili Windows nativi (CreaEpub.exe e CreaEpub_CLI.exe)
    print("[4/5] Creazione eseguibili Windows 10/11 (CreaEpub.exe e CreaEpub_CLI.exe)...")
    shutil.copy2(root_dir / "crea_epub.py", dist_dir / "crea_epub.py")

    distlib_candidates = list((root_dir / ".venv" / "lib").glob("python*/site-packages/pip/_vendor/distlib"))
    if not distlib_candidates:
        raise FileNotFoundError("Impossibile trovare distlib in .venv/lib")
    distlib_dir = distlib_candidates[0]
    w64_stub = distlib_dir / "w64.exe"
    t64_stub = distlib_dir / "t64.exe"
    if not w64_stub.is_file() or not t64_stub.is_file():
        raise FileNotFoundError(f"Stub distlib w64.exe/t64.exe non trovati in {distlib_dir}")

    gui_entry_code = """# -*- coding: utf-8 -*-
import os
import sys
from pathlib import Path

app_dir = Path(sys.argv[0]).resolve().parent
if str(app_dir) not in sys.path:
    sys.path.insert(0, str(app_dir))
os.environ["CREA_EPUB_REEXEC"] = "1"

import crea_epub

if __name__ == "__main__":
    argv = sys.argv[1:]
    if "--cli" not in argv and "--gui" not in argv:
        argv = ["--gui", *argv]
    sys.exit(crea_epub.main(argv))
"""

    cli_entry_code = """# -*- coding: utf-8 -*-
import os
import sys
from pathlib import Path

app_dir = Path(sys.argv[0]).resolve().parent
if str(app_dir) not in sys.path:
    sys.path.insert(0, str(app_dir))
os.environ["CREA_EPUB_REEXEC"] = "1"

import crea_epub

if __name__ == "__main__":
    sys.exit(crea_epub.main(sys.argv[1:]))
"""

    build_windows_exe(
        stub_exe_path=w64_stub,
        shebang_rel_interpreter=r"<launcher_dir>\runtime\pythonw.exe",
        main_code=gui_entry_code,
        output_exe_path=dist_dir / "CreaEpub.exe",
    )

    build_windows_exe(
        stub_exe_path=t64_stub,
        shebang_rel_interpreter=r"<launcher_dir>\runtime\python.exe",
        main_code=cli_entry_code,
        output_exe_path=dist_dir / "CreaEpub_CLI.exe",
    )

    bat_content = (
        "@echo off\r\n"
        "setlocal\r\n"
        "cd /d \"%~dp0\"\r\n"
        "start \"\" \"%~dp0runtime\\pythonw.exe\" \"%~dp0crea_epub.py\" --gui %*\r\n"
    )
    (dist_dir / "Avvia_CreaEpub.bat").write_bytes(bat_content.encode("utf-8"))

    # 4. Prepara le cartelle Input e Output con il file di esempio e la guida LEGGIMI.txt
    dist_input = dist_dir / "Input"
    dist_output = dist_dir / "Output"
    dist_input.mkdir(parents=True, exist_ok=True)
    dist_output.mkdir(parents=True, exist_ok=True)

    for pdf_sample in (root_dir / "Input").glob("*.pdf"):
        shutil.copy2(pdf_sample, dist_input / pdf_sample.name)
    for epub_sample in (root_dir / "Output").glob("*.epub"):
        shutil.copy2(epub_sample, dist_output / epub_sample.name)

    leggimi = (
        "========================================================================\r\n"
        " CREA EPUB — Applicazione Portabile per Windows 10 e Windows 11\r\n"
        "========================================================================\r\n\r\n"
        "CARATTERISTICHE:\r\n"
        "- 100% Portabile e Offline: non richiede alcuna installazione né connessione\r\n"
        "  internet su Windows 10 o Windows 11. Include al suo interno il runtime\r\n"
        "  Python 64-bit e il motore PDF PyMuPDF.\r\n"
        "- Elaborazione Batch: converte tutti i file .pdf presenti nella cartella Input\r\n"
        "  e genera un libro elettronico (.epub) per ciascun PDF nella cartella Output.\r\n"
        "- Formattazione Intelligente per Lettori E-Book:\r\n"
        "  * Ignora le immagini e si concentra esclusivamente sul testo.\r\n"
        "  * Riconosce in autonomia i Capitoli (numeri arabi, numeri romani, numeri in\r\n"
        "    lettere italiane come 'Uno'..'Diciotto', sezioni come 'Prologo'/'Nota',\r\n"
        "    oppure titoli centrati o con carattere più grande) e crea l'Indice (TOC).\r\n"
        "  * Ricostruisce i paragrafi e le battute di dialogo anche a cavallo di pagina,\r\n"
        "    preservando corsivi e grassetti e rimuovendo intestazioni/watermark.\r\n"
        "  * Corregge i caratteri corrotti e gli errori tipografici/OCR in italiano\r\n"
        "    preservando i dialetti d'autore.\r\n\r\n"
        "COME USARE L'APPLICAZIONE (MODALITÀ GRAFICA):\r\n"
        "1. Fai doppio clic su `CreaEpub.exe` (oppure `Avvia_CreaEpub.bat`).\r\n"
        "2. Scegli la cartella di Input contenente i PDF (di default `Input`).\r\n"
        "3. Scegli la cartella di Output per gli EPUB (di default `Output`).\r\n"
        "4. Premi il pulsante 'Converti tutti i PDF in EPUB'.\r\n\r\n"
        "COME USARE L'APPLICAZIONE DA RIGA DI COMANDO (BATCH AUTOMATICO):\r\n"
        "  CreaEpub_CLI.exe --input \"C:\\percorso\\pdf\" --output \"C:\\percorso\\epub\"\r\n"
    )
    (dist_dir / "LEGGIMI.txt").write_bytes(leggimi.encode("utf-8"))

    # 5. Crea l'archivio ZIP portabile pronto per il trasferimento su Windows 10/11
    zip_path = root_dir / "CreaEpub_Windows_Portable.zip"
    if zip_path.exists():
        zip_path.unlink()
    print(f"[5/5] Creazione archivio {zip_path.name}...")
    shutil.make_archive(
        str(root_dir / "CreaEpub_Windows_Portable"),
        "zip",
        root_dir,
        "CreaEpub_Windows_Portable",
    )

    size_mb = zip_path.stat().st_size / (1024 * 1024)
    print(
        f"Completato! Pacchetto portabile creato in:\n"
        f"  - Cartella: {dist_dir}\n"
        f"  - Archivio: {zip_path} ({size_mb:.1f} MB)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
