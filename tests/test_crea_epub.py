#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Suite di Test Automatizzati End-to-End per Crea EPUB.
Verifica:
1. Normalizzazione conservativa italiana e preservazione del dialetto siciliano.
2. Riconoscimento capitoli (numeri in lettere, numeri romani, numeri arabi, titoli centrati/grandi).
3. Esclusione totale delle immagini dai PDF e de-sillabazione a cavallo di pagina.
4. Separazione delle battute di dialogo e preservazione di corsivi/grassetti.
5. Elaborazione batch multi-PDF e conformità strutturale OCF/OPF/NCX/Nav dell'EPUB generato.
6. Collaudo integrale sul PDF reale di esempio 'La luna di carta - Camilleri Andrea.pdf'.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import crea_epub  # noqa: E402
from crea_epub import fitz  # noqa: E402


class TestCreaEpub(unittest.TestCase):
    def test_italian_normalization_and_dialect_preservation(self) -> None:
        raw = (
            "É la solita verita: non e che lui puo correre a questa velocita! "
            "C'e un'oscenita nel libro II cane di terracotta, Il ladro di mercndine, "
            "La voce delviolino e Un filo difumo. "
            "Quann'era picciliddro, aviva una cicarata di cafè pirchì la fìmmina diciva accussì."
        )
        norm = crea_epub.normalize_italian_text(raw)
        self.assertIn("È la solita verità", norm)
        self.assertIn("non è che lui può correre a questa velocità!", norm)
        self.assertIn("C'è un'oscenità", norm)
        self.assertIn("Il cane di terracotta", norm)
        self.assertIn("Il ladro di merendine", norm)
        self.assertIn("La voce del violino", norm)
        self.assertIn("Un filo di fumo", norm)
        # Verifica che il dialetto di Camilleri sia rimasto intatto
        self.assertIn("Quann'era picciliddro", norm)
        self.assertIn("aviva una cicarata di cafè pirchì la fìmmina diciva accussì.", norm)

    def test_synthetic_pdf_with_images_roman_chapters_and_hyphenation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            in_dir = tmp_path / "Input"
            out_dir = tmp_path / "Output"
            in_dir.mkdir()
            out_dir.mkdir()

            # Crea 2 PDF sintetici con immagini, capitoli romani/numerati e sillabazione
            pdf1 = in_dir / "Il barone rampante - Italo Calvino.pdf"
            doc = fitz.open()

            # Pagina 1: Capitolo I + Immagine + Paragrafo spezzato con sillabazione
            p1 = doc.new_page(width=595, height=842)
            p1.insert_text((290, 100), "I", fontsize=18, fontname="tiro")
            # Inserisce un'immagine raster (che DEVE essere ignorata nell'EPUB)
            pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 40), False)
            pix.set_rect(pix.irect, (255, 0, 0))
            p1.insert_image(fitz.Rect(100, 120, 200, 220), pixmap=pix)
            p1.insert_text(
                (60, 260),
                "Cosimo salì sull'elce e decise che non sarebbe piu sceso. Era una straordin-",
                fontsize=11,
                fontname="tiro",
            )
            p1.insert_text((290, 810), "1", fontsize=9, fontname="tiro")  # numero di pagina da filtrare

            # Pagina 2: Continuazione parola sillabata + Capitolo II centrato
            p2 = doc.new_page(width=595, height=842)
            p2.insert_text(
                (60, 80),
                "aria avventura filosofica nella citta d'Ombrosa.",
                fontsize=11,
                fontname="tiro",
            )
            p2.insert_text((285, 180), "II", fontsize=18, fontname="tiro")
            p2.insert_text(
                (60, 230),
                "«Dove vai?». «Sull'albero!».",
                fontsize=11,
                fontname="tiro",
            )
            p2.insert_text((290, 810), "2", fontsize=9, fontname="tiro")
            doc.save(str(pdf1))
            doc.close()

            # Secondo PDF senza capitoli espliciti
            pdf2 = in_dir / "Racconto Breve - Mario Rossi.pdf"
            doc2 = fitz.open()
            p_single = doc2.new_page(width=595, height=842)
            p_single.insert_text(
                (60, 100),
                "Questo e un racconto breve senza capitoli numerati ma con piu paragrafi.",
                fontsize=11,
                fontname="tiro",
            )
            doc2.save(str(pdf2))
            doc2.close()

            ok_cnt, err_cnt, generated = crea_epub.process_batch(in_dir, out_dir)
            self.assertEqual(ok_cnt, 2)
            self.assertEqual(err_cnt, 0)
            self.assertEqual(len(generated), 2)

            epub1 = out_dir / "Il barone rampante - Italo Calvino.epub"
            self.assertTrue(epub1.is_file())
            with zipfile.ZipFile(epub1, "r") as zf:
                names = zf.namelist()
                self.assertEqual(names[0], "mimetype")
                # Nessuna immagine deve essere presente nell'EPUB
                for n in names:
                    self.assertFalse(n.endswith((".png", ".jpg", ".jpeg", ".gif")))
                ch1_txt = zf.read("OEBPS/chapter_001.xhtml").decode("utf-8")
                self.assertIn("straordinaria avventura filosofica nella città", ch1_txt)
                self.assertIn("non sarebbe più sceso", ch1_txt)
                ch2_txt = zf.read("OEBPS/chapter_002.xhtml").decode("utf-8")
                self.assertIn('<p class="first-para">«Dove vai?».</p>', ch2_txt)
                self.assertIn("<p>«Sull'albero!».</p>", ch2_txt)

    def test_sample_camilleri_pdf_end_to_end(self) -> None:
        sample_pdf = ROOT_DIR / "Input" / "La luna di carta - Camilleri Andrea.pdf"
        if not sample_pdf.is_file():
            self.skipTest("PDF di esempio locale non presente nel repository pubblico")

        book = crea_epub.parse_pdf_to_book(sample_pdf)
        self.assertEqual(book.title, "La luna di carta")
        self.assertEqual(book.author, "Andrea Camilleri")
        self.assertEqual(book.publisher, "Sellerio")

        expected_chapters = [
            "Uno", "Due", "Tre", "Quattro", "Cinque", "Sei", "Sette", "Otto", "Nove",
            "Dieci", "Undici", "Dodici", "Tredici", "Quattordici", "Quindici", "Sedici",
            "Diciassette", "Diciotto", "Nota",
        ]
        self.assertEqual([c.title for c in book.chapters], expected_chapters)

        out_epub = ROOT_DIR / "Output" / "La luna di carta - Camilleri Andrea.epub"
        crea_epub.write_epub_file(book, out_epub)
        self.assertTrue(out_epub.is_file())

        with zipfile.ZipFile(out_epub, "r") as zf:
            # Verifica container.xml per compatibilità Foliate / EPUB OCF 3.0
            container_root = ET.fromstring(zf.read("META-INF/container.xml"))
            ns = {"c": "urn:oasis:names:tc:opendocument:xmlns:container"}
            rootfiles = container_root.findall(".//c:rootfile", ns)
            self.assertEqual(len(rootfiles), 1)
            self.assertEqual(rootfiles[0].attrib.get("media-type"), "application/oebps-package+xml")
            self.assertEqual(rootfiles[0].attrib.get("full-path"), "OEBPS/content.opf")

            # Verifica che tutti i file XML/XHTML siano ben formati
            for name in zf.namelist():
                if name.endswith((".xml", ".opf", ".ncx", ".xhtml")):
                    ET.fromstring(zf.read(name))
            # Verifica assenza watermark pirata
            all_xhtml = "\n".join(
                zf.read(n).decode("utf-8") for n in zf.namelist() if n.endswith(".xhtml")
            )
            self.assertNotIn("Filuck", all_xhtml)
            self.assertNotIn("Calibre Collection", all_xhtml)
            self.assertNotIn("0090", all_xhtml)
            self.assertIn("roseo-maialisca", all_xhtml)

    def test_05_win32_gui_64bit_folder_selection_signatures(self) -> None:
        """Verifica che la GUI Win32 configuri puntatori 64-bit e callback iniziale per Sfoglia cartelle."""
        src = (ROOT_DIR / "crea_epub.py").read_text(encoding="utf-8")
        self.assertIn("shell32.SHBrowseForFolderW.restype = ctypes.c_void_p", src)
        self.assertIn("shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]", src)
        self.assertIn("ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]", src)
        self.assertIn("user32.CreateWindowExW.restype = wintypes.HWND", src)
        self.assertIn("gdi32.CreateFontW.restype = wintypes.HFONT", src)
        self.assertIn("BFFM_SETSELECTIONW", src)
        self.assertIn("initial_dir=get_control_text(ID_EDIT_IN)", src)
        self.assertIn("initial_dir=get_control_text(ID_EDIT_OUT)", src)


if __name__ == "__main__":
    unittest.main()
