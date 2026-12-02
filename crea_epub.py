#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Crea EPUB — Convertitore Intelligente Batch da PDF a EPUB (100% Offline)
========================================================================
Trasforma automaticamente tutti i file PDF presenti nella cartella Input in libri
elettronici EPUB perfettamente leggibili, validi e ben formattati nella cartella Output.

Caratteristiche principali:
- Estrazione puramente testuale (ignora tutte le immagini nei PDF) tramite PyMuPDF.
- Ricostruzione intelligente di capitoli (numeri arabi, numeri romani, numeri in lettere
  italiane es. "Uno".."Diciotto", sezioni letterarie come "Prologo"/"Nota", oppure
  titoli desunti da dimensione font, grassetto e centratura nella pagina).
- Filtro automatico di intestazioni/piè di pagina, numeri di pagina e watermark/tag di
  collezioni amatoriali (es. "Ebook Ita Calibre Collection", "by Filuck", numeri catalogo).
- Ricostruzione fluida dei paragrafi a cavallo di riga e di pagina, de-sillabazione
  intelligente (distinguendo parole composte come "roseo-maialisca" da sillabazioni
  tipografiche), preservazione di corsivi/grassetti inline e separazione delle battute di dialogo.
- Correzione conservativa e contestuale dei caratteri/errori OCR in lingua italiana
  (mojibake, ligature PDF, accenti mancanti su parole tronche o monosillabi, apostrofi
  usati come accenti, parole fuse da OCR) preservando intatti dialetti d'autore (es. Camilleri).
- Generatore EPUB 2/3 ibrido nativo a zero dipendenze esterne (OCF, OPF, NCX, EPUB3 Nav, CSS).
- Doppia modalità:
  1. CLI Batch automatica (Input -> Output)
  2. Interfaccia Grafica (GUI) nativa Windows 10/11 (Win32 API via ctypes, zero dipendenze)
     con selezione cartelle Input e Output, barra di avanzamento e log in tempo reale.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import html
import io
import os
import re
import subprocess
import sys
import threading
import traceback
import unicodedata
import uuid
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple


# ---------------------------------------------------------------------------
# Auto-bootstrap: se lanciato con un interprete privo di PyMuPDF ma esiste
# un ambiente locale (.venv su Linux/macOS o runtime/ su Windows), rilancia
# automaticamente con l'interprete dotato di PyMuPDF.
# ---------------------------------------------------------------------------
def _maybe_reexec_with_local_runtime() -> None:
    if os.environ.get("CREA_EPUB_REEXEC") == "1":
        return
    try:
        import pymupdf  # noqa: F401
        return
    except ImportError:
        try:
            import fitz  # noqa: F401
            return
        except ImportError:
            pass

    script_dir = Path(__file__).resolve().parent
    candidates = [
        script_dir / "runtime" / "python.exe",
        script_dir / ".venv" / "Scripts" / "python.exe",
        script_dir / ".venv" / "bin" / "python",
        script_dir / "venv" / "bin" / "python",
        script_dir.parent / ".venv" / "bin" / "python",
    ]
    cur_exe = os.path.abspath(sys.executable)
    for cand in candidates:
        if cand.is_file() and os.path.abspath(str(cand)) != cur_exe:
            env = os.environ.copy()
            env["CREA_EPUB_REEXEC"] = "1"
            res = subprocess.run([str(cand), str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
            sys.exit(res.returncode)


_maybe_reexec_with_local_runtime()

try:
    import pymupdf as fitz
except ImportError:
    import fitz  # type: ignore


# ---------------------------------------------------------------------------
# Costanti e Dizionari per il Riconoscimento Capitoli e Correzione Italiana
# ---------------------------------------------------------------------------

# Numeri scritti in lettere italiane (1..100) e ordinali (primo..ventesimo)
ITALIAN_NUMBER_WORDS: Set[str] = {
    "uno", "due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove", "dieci",
    "undici", "dodici", "tredici", "quattordici", "quindici", "sedici", "diciassette",
    "diciotto", "diciannove", "venti", "ventuno", "ventidue", "ventitre", "ventitré",
    "ventiquattro", "venticinque", "ventisei", "ventisette", "ventotto", "ventinove",
    "trenta", "trentuno", "trentadue", "trentatre", "trentatré", "trentaquattro",
    "trentacinque", "trentasei", "trentasette", "trentotto", "trentanove",
    "quaranta", "quarantuno", "quarantadue", "quarantatre", "quarantatré",
    "quarantaquattro", "quarantacinque", "quarantasei", "quarantasette", "quarantotto",
    "quarantanove", "cinquanta", "sessanta", "settanta", "ottanta", "novanta", "cento",
    "primo", "secondo", "terzo", "quarto", "quinto", "sesto", "settimo", "ottavo",
    "nono", "decimo", "undicesimo", "dodicesimo", "tredicesimo", "quattordicesimo",
    "quindicesimo", "sedicesimo", "diciassettesimo", "diciottesimo", "diciannovesimo",
    "ventesimo", "prima", "seconda", "terza", "quarta", "quinta", "sesta", "settima",
    "ottava", "nona", "decima",
}

# Titoli strutturali standard nei libri italiani
STRUCTURAL_HEADINGS: Set[str] = {
    "prologo", "prefazione", "introduzione", "premessa", "epilogo", "conclusione",
    "postfazione", "nota", "nota dell'autore", "nota finale", "nota storica",
    "nota al testo", "nota bibliografica", "avvertenza", "appendice", "ringraziamenti",
    "bibliografia", "cronologia", "glossario", "interludio", "preludio",
}

# Pattern di watermark/release pirata o numeri di catalogo spuri nelle prime pagine
JUNK_RELEASE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"ebook\s+ita\s+calibre\s+collection", re.IGNORECASE),
    re.compile(r"^\s*by\s+filuck\s*$", re.IGNORECASE),
    re.compile(r"filuck\.wix\.com", re.IGNORECASE),
    re.compile(r"ddlhits\.com", re.IGNORECASE),
    re.compile(r"badboy", re.IGNORECASE),
    re.compile(r"pagineparlanti", re.IGNORECASE),
    re.compile(r"^\s*0+\d{1,4}\s*$"),  # es. "0090" numero catalogo con zeri iniziali
)

# Metadati PDF spuri da ignorare per Autore/Titolo
JUNK_METADATA_SUBSTRINGS: Tuple[str, ...] = (
    "badboy", "ddlhits", "filuck", "calibre", "microsoft", "word", "acrobat",
    "writer", "libreoffice", "openoffice", "scanner", "utente", "user", "admin",
    "owner", "ghostscript", "pdf", "www.", ".com", ".net", ".org", "pagineparlanti",
)

# Prefissi italiani di parole composte che mantengono il trattino a fine riga (es. "roseo-maialisca")
COMPOUND_HYPHEN_PREFIXES: Set[str] = {
    "roseo", "storico", "politico", "economico", "tecnico", "scientifico", "medico",
    "fisico", "chimico", "psico", "socio", "italo", "anglo", "franco", "austro",
    "greco", "russo", "cino", "afro", "euro", "indo", "ispano", "sino", "luso",
    "giudeo", "cristiano", "catto", "liberal", "social", "radical", "nazional",
    "letterario", "artistico", "filosofico", "giuridico", "amministrativo",
    "finanziario", "commerciale", "industriale", "militare", "religioso", "culturale",
    "teorico", "pratico", "critico", " Tragico", "tragico", "comico", "eroico",
    " sacro", "sacro", "profano", "pubblico", "privato", "civile", "penale",
    "spazio", "tempo", " spazio-temporale", "nord", "sud", "est", "ovest",
    "centro", "alto", "basso", "medio", " tardo", "tardo", "neo", "paleo", "proto",
    "pseudo", "semi", "multi", "pluri", "uni", "mono", "bi", "tri", "quadri",
    "poli", " pan", "pan", "anti", "pro", "pre", "post", "ex", "non", "co", "con",
    "sub", "super", "ultra", "extra", "inter", "intra", "trans", "meta", "para",
    "micro", "macro", "mini", "maxi", "auto", "etero", "omo", "tele", "foto",
    "video", "audio", "radio", "elettro", "idro", "termo", "aero", "geo", "bio",
    "eco", "neuro", "cardio", "gastro", "epat", "nefro", "onco", " immuno",
    "giallo", "rosso", "verde", "blu", "nero", "bianco", "grigio", "azzurro",
    "bianconero", "rossonero", "nerazzurro", "giallorosso", "biancoceleste",
}

# Parole italiane tronche in -tà / -tù che nei PDF da OCR perdono spesso l'accento grave
# (Escluse rigorosamente parole ambigue con verbi alla 3a persona come "capita", "abita",
#  "visita", "invita", "esita", "merita", "evita", "cita", "recita", "eccita", "incita",
#  "esercita", "suscita", "resuscita", "medita", "eredita", "dubita", "precipita",
#  "ospita", "limita", "imita", "agita", "cogita", "escogita", "facilita", "abilita",
#  "riabilita", "disabilita", "nobilita", "debilita", "smobilita", "mobilita",
#  o sostantivi piani come "vita", "dita", "gita", "salita", "uscita", "partita",
#  "ferita", "finita", "matita", "bibita", "vendita", "perdita", "rendita", "vincita",
#  "rivincita", "crescita", "nascita", "riuscita", "comparsa", "meta", "poeta", "atleta",
#  "pianeta", "cometa", "profeta", "moneta", "dieta", "seta", "pineta", "creta", "beta", "zeta").
UNAMBIGUOUS_TRONCHE_MAP: Dict[str, str] = {
    "velocita": "velocità",
    "oscenita": "oscenità",
    "regolarita": "regolarità",
    "irregolarita": "irregolarità",
    "universita": "università",
    "citta": "città",
    "verita": "verità",
    "realta": "realtà",
    "liberta": "libertà",
    "difficolta": "difficoltà",
    "possibilita": "possibilità",
    "impossibilita": "impossibilità",
    "probabilita": "probabilità",
    "improbabilita": "improbabilità",
    "necessita": "necessità",
    "autorita": "autorità",
    "qualita": "qualità",
    "quantita": "quantità",
    "curiosita": "curiosità",
    "umanita": "umanità",
    "disumanita": "disumanità",
    "societa": "società",
    "proprieta": "proprietà",
    "comproprieta": "comproprietà",
    "varieta": "varietà",
    "novita": "novità",
    "attivita": "attività",
    "inattivita": "inattività",
    "opportunita": "opportunità",
    "inopportunita": "inopportunità",
    "responsabilita": "responsabilità",
    "irresponsabilita": "irresponsabilità",
    "identita": "identità",
    "dignita": "dignità",
    "indignita": "indignità",
    "volonta": "volontà",
    "normalita": "normalità",
    "anormalita": "anormalità",
    "sensualita": "sensualità",
    "sessualita": "sessualità",
    "omosessualita": "omosessualità",
    "bisessualita": "bisessualità",
    "eterosessualita": "eterosessualità",
    "viziosita": "viziosità",
    "bonta": "bontà",
    "beltà": "beltà",
    "belta": "beltà",
    "pieta": "pietà",
    "empieta": "empietà",
    "ansietà": "ansietà",
    "ansieta": "ansietà",
    "sobrieta": "sobrietà",
    "ebrieta": "ebrietà",
    "notorieta": "notorietà",
    "contrarieta": "contrarietà",
    "ovvieta": "ovvietà",
    "serieta": "serietà",
    "banalita": "banalità",
    "casualita": "casualità",
    "fatalita": "fatalità",
    "mortalita": "mortalità",
    "immortalita": "immortalità",
    "vitalita": "vitalità",
    "brutalita": "brutalità",
    "crudelta": "crudeltà",
    "fedelta": "fedeltà",
    "infedelta": "infedeltà",
    "lealta": "lealtà",
    "slealta": "slealtà",
    "onesta": "onestà",
    "disonesta": "disonestà",
    "poverta": "povertà",
    "castita": "castità",
    "santita": "santità",
    "vanita": "vanità",
    "eternita": "eternità",
    "fraternita": "fraternità",
    "maternita": "maternità",
    "paternita": "paternità",
    "comunita": "comunità",
    "immunita": "immunità",
    "impunita": "impunità",
    "unita": "unità",
    "trinita": "trinità",
    "divinita": "divinità",
    "affinita": "affinità",
    "verginita": "verginità",
    "vicinita": "vicinità",
    "maschilita": "maschilità",
    "femminilita": "femminilità",
    "virilita": "virilità",
    "sterilita": "sterilità",
    "fertilita": "fertilità",
    "ostilita": "ostilità",
    "utilita": "utilità",
    "inutilita": "inutilità",
    "futilita": "futilità",
    "agilita": "agilità",
    "fragilita": "fragilità",
    "docilita": "docilità",
    "umilta": "umiltà",
    "civilta": "civiltà",
    "incivilta": "inciviltà",
    "facolta": "facoltà",
    "maesta": "maestà",
    "tempesta": "tempesta",  # piano
    "virtu": "virtù",
    "gioventu": "gioventù",
    "servitu": "servitù",
    "schiavitu": "schiavitù",
    "gesu": "Gesù",
    "tiramisu": "tiramisù",
    "tabu": "tabù",
    "bambu": "bambù",
    "menu": "menù",
    "ragu": "ragù",
}
# Rimuoviamo per sicurezza qualsiasi voce identica
UNAMBIGUOUS_TRONCHE_MAP = {k: v for k, v in UNAMBIGUOUS_TRONCHE_MAP.items() if k != v}

# Monosillabi e congiunzioni che richiedono sempre l'accento in italiano
UNAMBIGUOUS_ACCENT_WORDS: Dict[str, str] = {
    "piu": "più",
    "Piu": "Più",
    "PIU": "PIÙ",
    "puo": "può",
    "Puo": "Può",
    "PUO": "PUÒ",
    "gia": "già",
    "Gia": "Già",
    "GIA": "GIÀ",
    "perche": "perché",
    "Perche": "Perché",
    "PERCHE": "PERCHÉ",
    "perchè": "perché",
    "Perchè": "Perché",
    "poiche": "poiché",
    "Poiche": "Poiché",
    "poichè": "poiché",
    "Poichè": "Poiché",
    "finche": "finché",
    "Finche": "Finché",
    "finchè": "finché",
    "Finchè": "Finché",
    "benche": "benché",
    "Benche": "Benché",
    "benchè": "benché",
    "Benchè": "Benché",
    "affinche": "affinché",
    "Affinche": "Affinché",
    "affinchè": "affinché",
    "Affinchè": "Affinché",
    "sicche": "sicché",
    "Sicche": "Sicché",
    "sicchè": "sicché",
    "Sicchè": "Sicché",
    "anziche": "anziché",
    "Anziche": "Anziché",
    "anzichè": "anziché",
    "Anzichè": "Anziché",
    "nonche": "nonché",
    "Nonche": "Nonché",
    "nonchè": "nonché",
    "Nonchè": "Nonché",
    "pressoche": "pressoché",
    "Pressoche": "Pressoché",
    "pressochè": "pressoché",
    "Pressochè": "Pressoché",
    "cioe": "cioè",
    "Cioe": "Cioè",
    "cioè": "cioè",
    "pero": "però",
    "Pero": "Però",
    "PERO": "PERÒ",
    "cio": "ciò",
    "Cio": "Ciò",
    "CIO": "CIÒ",
    "cosi": "così",
    "Cosi": "Così",
    "COSI": "COSÌ",
    "lassu": "lassù",
    "Lassu": "Lassù",
    "laggiu": "laggiù",
    "Laggiu": "Laggiù",
    "quassu": "quassù",
    "Quassu": "Quassù",
    "quaggiu": "quaggiù",
    "Quaggiu": "Quaggiù",
    "costi": "costì",
    "Costi": "Costì",
    "costa": "costà",  # attenzione: "la costa" è sostantivo! Non sostituiamo "costa"
    "lunedi": "lunedì",
    "Lunedi": "Lunedì",
    "martedi": "martedì",
    "Martedi": "Martedì",
    "mercoledi": "mercoledì",
    "Mercoledi": "Mercoledì",
    "giovedi": "giovedì",
    "Giovedi": "Giovedì",
    "venerdi": "venerdì",
    "Venerdi": "Venerdì",
}
UNAMBIGUOUS_ACCENT_WORDS.pop("costa", None)
UNAMBIGUOUS_ACCENT_WORDS.pop("Costi", None)
UNAMBIGUOUS_ACCENT_WORDS.pop("costi", None)


# ---------------------------------------------------------------------------
# Strutture Dati Layout PDF e Libro EPUB
# ---------------------------------------------------------------------------
@dataclasses.dataclass
class TextSpan:
    text: str
    font_size: float
    font_name: str
    color: int
    is_bold: bool
    is_italic: bool


@dataclasses.dataclass
class PdfLine:
    page_num: int  # 1-based
    bbox: Tuple[float, float, float, float]  # x0, y0, x1, y1
    spans: List[TextSpan]
    page_width: float
    page_height: float

    @property
    def x0(self) -> float:
        return self.bbox[0]

    @property
    def y0(self) -> float:
        return self.bbox[1]

    @property
    def x1(self) -> float:
        return self.bbox[2]

    @property
    def y1(self) -> float:
        return self.bbox[3]

    @property
    def width(self) -> float:
        return max(0.0, self.bbox[2] - self.bbox[0])

    @property
    def height(self) -> float:
        return max(0.0, self.bbox[3] - self.bbox[1])

    @property
    def raw_text(self) -> str:
        return "".join(s.text for s in self.spans)

    @property
    def text(self) -> str:
        return self.raw_text.strip()

    @property
    def max_font_size(self) -> float:
        if not self.spans:
            return 0.0
        non_empty = [s.font_size for s in self.spans if s.text.strip()]
        return max(non_empty) if non_empty else max(s.font_size for s in self.spans)

    @property
    def is_bold(self) -> bool:
        non_empty = [s for s in self.spans if s.text.strip()]
        if not non_empty:
            return False
        bold_chars = sum(len(s.text.strip()) for s in non_empty if s.is_bold)
        total_chars = sum(len(s.text.strip()) for s in non_empty)
        return total_chars > 0 and (bold_chars / total_chars) >= 0.6

    @property
    def center_offset(self) -> float:
        line_center = (self.x0 + self.x1) / 2.0
        page_center = self.page_width / 2.0
        return abs(line_center - page_center)


@dataclasses.dataclass
class ParagraphBlock:
    kind: str  # "p", "scene_break", "blockquote", "subtitle"
    html_content: str


@dataclasses.dataclass
class Chapter:
    title: str
    blocks: List[ParagraphBlock] = dataclasses.field(default_factory=list)
    is_frontmatter: bool = False


@dataclasses.dataclass
class BookDocument:
    title: str
    author: str
    language: str = "it"
    publisher: str = ""
    copyright_notice: str = ""
    frontmatter_blocks: List[ParagraphBlock] = dataclasses.field(default_factory=list)
    chapters: List[Chapter] = dataclasses.field(default_factory=list)
    source_filename: str = ""
    total_pages: int = 0


# ---------------------------------------------------------------------------
# Normalizzazione e Correzione Conservativa del Testo Italiano
# ---------------------------------------------------------------------------

# Mappa Mojibake comune (UTF-8 letto come Windows-1252 / Latin-1)
MOJIBAKE_REPLACEMENTS: Tuple[Tuple[str, str], ...] = (
    ("Ã¨", "è"),
    ("Ã©", "é"),
    ("Ã ", "à"),
    ("Ã¡", "á"),
    ("Ã²", "ò"),
    ("Ã³", "ó"),
    ("Ã¹", "ù"),
    ("Ãº", "ú"),
    ("Ã¬", "ì"),
    ("Ã­", "í"),
    ("Ãˆ", "È"),
    ("Ã‰", "É"),
    ("Ã€", "À"),
    ("Ã’", "Ò"),
    ("Ã™", "Ù"),
    ("ÃŒ", "Ì"),
    ("â€™", "’"),
    ("â€˜", "‘"),
    ("â€œ", "“"),
    ("â€\x9d", "”"),
    ("â€œ", "“"),
    ("â€“", "–"),
    ("â€”", "—"),
    ("â€¦", "…"),
    ("Â«", "«"),
    ("Â»", "»"),
    ("Â°", "°"),
    ("Âª", "ª"),
    ("Âº", "º"),
    ("Â ", " "),
)

# Ligature tipografiche PDF e caratteri speciali da normalizzare
CHAR_REPLACEMENTS: Dict[str, str] = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
    "\u00ad": "",      # soft hyphen
    "\u200b": "",      # zero-width space
    "\u200c": "",      # zero-width non-joiner
    "\u200d": "",      # zero-width joiner
    "\ufeff": "",      # BOM
    "\u00a0": " ",     # non-breaking space -> space standard
    "\ufffd": "",      # replacement char
    "\u2018": "’",     # uniforma apostrofo tipografico
    "`": "'",
    "´": "'",
}

_TRANSLATE_TABLE = str.maketrans(CHAR_REPLACEMENTS)

# Regex precompilate per la pulizia ortografica e tipografica italiana
_RE_STANDALONE_E_ACUTE = re.compile(r"(?<![A-Za-zÀ-ÿ])É(?![A-Za-zÀ-ÿ])")
_RE_STANDALONE_E_APO = re.compile(r"(?<![A-Za-zÀ-ÿ])E'(?=\s|[.,;:!?”»)\]]|$)")
_RE_LOWER_E_APO = re.compile(r"(?<=\s)e'(?=\s|[.,;:!?”»)\]]|$)")
_RE_ELISION_E_UNACCENTED = re.compile(
    r"\b([Cc]|[Cc]om|[Qq]uand|[Dd]ov|[Qq]uant|[Cc]os|[Cc]h)['’]e\b"
)
_RE_TRAILING_VOWEL_APO = re.compile(
    r"\b(piu|Piu|puo|Puo|gia|Gia|pero|Pero|cio|Cio|cosi|Cosi|"
    r"perche|Perche|poiche|Poiche|finche|Finche|benche|Benche|"
    r"affinche|Affinche|sicche|Sicche|anziche|Anziche|nonche|Nonche|"
    r"cioe|Cioe|lassu|Lassu|laggiu|Laggiu|quassu|Quassu|quaggiu|Quaggiu|"
    r"lunedi|Lunedi|martedi|Martedi|mercoledi|Mercoledi|giovedi|Giovedi|venerdi|Venerdi)"
    r"['’](?=\s|[.,;:!?”»)\]]|$)"
)

# Costrutti inequivocabili in cui "e" senza accento è voce del verbo essere ("è")
_RE_NON_E_ESSERE = re.compile(
    r"\b(Non|non)\s+e\s+(?="
    r"che\b|poi\b|un\b|una\b|uno\b|il\b|lo\b|la\b|i\b|gli\b|le\b|"
    r"vero\b|possibile\b|detto\b|stato\b|stata\b|solo\b|soltanto\b|più\b|piu\b|"
    r"mai\b|ancora\b|così\b|cosi\b|questo\b|questa\b|quello\b|quella\b|"
    r"medico\b|facile\b|difficile\b|giusto\b|chiaro\b|normale\b|tutto\b|niente\b|nulla\b)"
)
_RE_CHE_E_ESSERE = re.compile(
    r"\b(che|Che|chi|Chi)\s+e\s+(?="
    r"stato\b|stata\b|successo\b|accaduto\b|scomparso\b|scomparsa\b|"
    r"morto\b|morta\b|venuto\b|venuta\b|andato\b|andata\b|entrato\b|entrata\b|"
    r"uscito\b|uscita\b|arrivato\b|arrivata\b|rimasto\b|rimasta\b|nato\b|nata\b)"
)
_RE_QUAL_E = re.compile(r"\b([Qq]ual)\s+e\b")
_RE_AH_SI = re.compile(r"\b([Aa]h,\s*|[Ee]h,\s*|[Oo]h,\s*|[Mm]a\s+)si(?=[?!.,;:\s”»])")
_RE_DA_UDIENZA = re.compile(
    r"\b(e\s+|che\s+|non\s+|mi\s+|ti\s+|gli\s+|le\s+|ci\s+|vi\s+)da\s+"
    r"(udienza|retta|fastidio|noia|ragione|torto|conto|modo|luogo|vita|adito|notizie|notizia|pace|tregua|mano)\b"
)
_RE_LA_FACILITA = re.compile(r"\b(la|La|una|Una|con|Con|estrema|grande|tanta|molta)\s+facilita\b")

# Errori OCR noti (numeri romani "II" al posto dell'articolo "Il" davanti a sostantivo minuscolo, parole fuse)
_RE_ROMAN_II_ARTICLE = re.compile(
    r"\bII\s+(?=[a-zàèéìòù]{2,}\b)"
)
_KNOWN_OCR_MERGED_WORDS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bdelviolino\b"), "del violino"),
    (re.compile(r"\bDelviolino\b"), "Del violino"),
    (re.compile(r"\bdifumo\b"), "di fumo"),
    (re.compile(r"\bDifumo\b"), "Di fumo"),
    (re.compile(r"\bmercndine\b"), "merendine"),
    (re.compile(r"\bMercndine\b"), "Merendine"),
)

# Regex per tutte le parole tronche o monosillabi da accentare
_ALL_WORD_FIXES: Dict[str, str] = {}
for _k, _v in UNAMBIGUOUS_TRONCHE_MAP.items():
    _ALL_WORD_FIXES[_k] = _v
    _ALL_WORD_FIXES[_k.capitalize()] = _v.capitalize()
    _ALL_WORD_FIXES[_k.upper()] = _v.upper()
for _k, _v in UNAMBIGUOUS_ACCENT_WORDS.items():
    _ALL_WORD_FIXES[_k] = _v

_RE_WORD_FIXES = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in sorted(_ALL_WORD_FIXES.keys(), key=len, reverse=True)) + r")\b"
)

# Spazi e punteggiatura
_RE_MULTI_SPACE = re.compile(r"[ \t]{2,}")
_RE_SPACE_BEFORE_PUNCT = re.compile(r"[ \t]+([.,;:!?])")
_RE_OPEN_QUOTE_SPACE = re.compile(r"([“«])[ \t]+")
_RE_CLOSE_QUOTE_SPACE = re.compile(r"[ \t]+([”»])")
_RE_QUOTE_SPACE_DOT = re.compile(r"([”»])[ \t]+\.")
_RE_DUP_OPEN_QUOTE = re.compile(r"“{2,}")
_RE_DUP_CLOSE_QUOTE = re.compile(r"”{2,}")
_RE_CLOSE_QUOTE_WORD = re.compile(r"([”»])([A-Za-zÀ-ÿ])")
_RE_BACK_TO_BACK_DIALOGUE = re.compile(
    r'(?<=[”»"]\.)\s+(?=[“«"])|(?<=[?!][”»"])\s+(?=[“«"])'
)


def normalize_italian_text(text: str) -> str:
    """
    Pulisce e normalizza una stringa di testo in italiano:
    - Ripara mojibake e ligature PDF
    - Corregge accenti mancanti o resi con apostrofo
    - Ripara parole fuse da OCR e 'II' romano usato come articolo 'Il'
    - Preserva integralmente il lessico dialettale/siciliano e i nomi propri
    """
    if not text:
        return ""

    # 1. Mojibake & caratteri speciali
    for bad, good in MOJIBAKE_REPLACEMENTS:
        if bad in text:
            text = text.replace(bad, good)
    text = text.translate(_TRANSLATE_TABLE)
    text = unicodedata.normalize("NFC", text)

    # 2. Ripristino parole con apostrofo finale al posto dell'accento (es. perche' -> perché)
    def _replace_trailing_apo(m: re.Match[str]) -> str:
        word = m.group(1)
        return _ALL_WORD_FIXES.get(word, word)

    text = _RE_TRAILING_VOWEL_APO.sub(_replace_trailing_apo, text)

    # 3. 'É' maiuscola isolata -> 'È', "E'" -> "È", "e'" -> "è"
    text = _RE_STANDALONE_E_ACUTE.sub("È", text)
    text = _RE_STANDALONE_E_APO.sub("È", text)
    text = _RE_LOWER_E_APO.sub("è", text)

    # 4. Elisioni con 'e' non accentata (c'e -> c'è, com'e -> com'è, ecc.)
    text = _RE_ELISION_E_UNACCENTED.sub(r"\1'è", text)

    # 5. Costrutti contestuali sicuri ("Non e che" -> "Non è che", "che e stato" -> "che è stato")
    text = _RE_NON_E_ESSERE.sub(r"\1 è ", text)
    text = _RE_CHE_E_ESSERE.sub(r"\1 è ", text)
    text = _RE_QUAL_E.sub(r"\1 è", text)
    text = _RE_AH_SI.sub(r"\1sì", text)
    text = _RE_DA_UDIENZA.sub(r"\1dà \2", text)
    text = _RE_LA_FACILITA.sub(r"\1 facilità", text)

    # 6. Articolo romano errato "II cane" -> "Il cane" e parole fuse da OCR
    text = _RE_ROMAN_II_ARTICLE.sub("Il ", text)
    for pat, repl in _KNOWN_OCR_MERGED_WORDS:
        text = pat.sub(repl, text)

    # 7. Parole tronche inequivocabili (velocita -> velocità, oscenita -> oscenità, piu -> più, puo -> può)
    text = _RE_WORD_FIXES.sub(lambda m: _ALL_WORD_FIXES[m.group(1)], text)

    # 8. Normalizzazione spazi e punteggiatura
    text = _RE_DUP_OPEN_QUOTE.sub("“", text)
    text = _RE_DUP_CLOSE_QUOTE.sub("”", text)
    text = _RE_OPEN_QUOTE_SPACE.sub(r"\1", text)
    text = _RE_CLOSE_QUOTE_SPACE.sub(r"\1", text)
    text = _RE_QUOTE_SPACE_DOT.sub(r"\1.", text)
    text = _RE_CLOSE_QUOTE_WORD.sub(r"\1 \2", text)
    text = _RE_SPACE_BEFORE_PUNCT.sub(r"\1", text)
    text = _RE_MULTI_SPACE.sub(" ", text)

    return text.strip()


# ---------------------------------------------------------------------------
# Riconoscimento Capitoli, Intestazioni/Piè di Pagina e Metadati
# ---------------------------------------------------------------------------

_RE_ROMAN_NUMERAL = re.compile(
    r"^(?:M{0,3})(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})$"
)

_RE_EXPLICIT_CHAPTER = re.compile(
    r"^(?:capitolo|cap\.|parte|libro|sezione|atto|scena|canto)\s+"
    r"(?:[0-9]+|[IVXLCDM]+|[a-zàèéìòù]+)(?:\s*[:.\-–—]\s*.*)?$",
    re.IGNORECASE,
)

_RE_NUMBERED_HEADING = re.compile(
    r"^(?:[0-9]{1,3}|[IVXLCDM]{1,7})(?:\s*[.\-–—:]\s*.+)?$"
)


def is_valid_roman_numeral(s: str) -> bool:
    s = s.strip().upper()
    if not s or len(s) > 8:
        return False
    return bool(_RE_ROMAN_NUMERAL.match(s))


def classify_chapter_heading(
    line: PdfLine,
    body_font_size: float,
    body_left_margin: float,
    prev_y1: Optional[float],
    is_first_line_on_page: bool,
) -> Optional[str]:
    """
    Determina se una riga del PDF rappresenta il titolo di un capitolo.
    Restituisce il titolo normalizzato del capitolo se riconosciuto, altrimenti None.
    """
    txt = normalize_italian_text(line.text)
    if not txt:
        return None

    # Scarta righe troppo lunghe o che terminano con punteggiatura tipica di frase/dialogo
    if len(txt) > 90:
        return None
    if txt.endswith((",", ";", ":")):
        return None
    if txt.startswith(("“", "\"", "«", "—", "–", "-")):
        return None

    # Scarta watermark o numeri con zeri iniziali tipo "0090"
    for jpat in JUNK_RELEASE_PATTERNS:
        if jpat.search(txt):
            return None

    clean_token = txt.strip(" .-*—–").lower()
    if not clean_token:
        return None

    is_larger = line.max_font_size >= (body_font_size * 1.2)
    is_centered = (
        line.center_offset <= max(35.0, line.page_width * 0.06)
        and line.x0 > (body_left_margin + 25.0)
    )
    has_vertical_gap = is_first_line_on_page or (
        prev_y1 is not None and (line.y0 - prev_y1) >= (body_font_size * 1.8)
    )

    # Caso 1: "Capitolo X", "Parte X", "Libro X"
    if _RE_EXPLICIT_CHAPTER.match(txt):
        if is_larger or line.is_bold or is_centered or has_vertical_gap:
            return txt

    # Caso 2: Numero scritto in lettere italiane ("Uno", "Due", ..., "Diciotto", "Primo", ecc.)
    if clean_token in ITALIAN_NUMBER_WORDS:
        if is_larger or line.is_bold or is_centered:
            return txt.strip(" .")

    # Caso 3: Sezione strutturale ("Prologo", "Epilogo", "Introduzione", "Nota", ecc.)
    if clean_token in STRUCTURAL_HEADINGS:
        if is_larger or line.is_bold or is_centered:
            return txt.strip(" .")

    # Caso 4: Numero arabo isolato ("1", "2", "1.") o numero romano isolato ("I", "II", "III")
    token_no_dot = txt.rstrip(".")
    if token_no_dot.isdigit() and 1 <= int(token_no_dot) <= 300:
        if is_larger or line.is_bold or is_centered:
            return token_no_dot

    if is_valid_roman_numeral(token_no_dot):
        if is_larger or line.is_bold or is_centered:
            return token_no_dot.upper()

    # Caso 5: Numero arabo o romano seguito da titolo ("1. La partenza", "IV - Il ritorno")
    m_num_title = re.match(r"^([0-9]{1,3}|[IVXLCDM]{1,7})\s*[.\-–—:]\s*(.{2,65})$", txt)
    if m_num_title:
        prefix = m_num_title.group(1)
        if prefix.isdigit() or is_valid_roman_numeral(prefix):
            if is_larger or line.is_bold or is_centered or has_vertical_gap:
                return txt

    # Caso 6: Titolo tipografico puro (testo sensibilmente più grande del corpo testo,
    # in grassetto o centrato, breve e non terminante con punto fermo)
    if (
        line.max_font_size >= (body_font_size * 1.35)
        and (line.is_bold or is_centered)
        and has_vertical_gap
        and not txt.endswith((".", "!", "?"))
        and len(txt) <= 65
    ):
        return txt

    return None


def infer_metadata_from_pdf(
    pdf_path: Path,
    doc: fitz.Document,
    pages_lines: List[List[PdfLine]],
    body_font_size: float,
) -> Tuple[str, str, str, str]:
    """
    Desume (Titolo, Autore, Editore, Copyright) combinando:
    1. Nome del file (es. 'La luna di carta - Camilleri Andrea.pdf')
    2. Frontespizio (prime 3 pagine del PDF)
    3. Metadati interni del PDF (filtrati dai tag pirata/spuri)
    """
    stem = pdf_path.stem.strip()
    file_title = stem
    file_author = ""

    if " - " in stem:
        parts = [p.strip() for p in stem.split(" - ") if p.strip()]
        if len(parts) >= 2:
            # Euristica: in 'La luna di carta - Camilleri Andrea', quale parte è l'autore?
            p0, p1 = parts[0], parts[1]
            p0_words = p0.split()
            p1_words = p1.split()
            articles = {"il", "lo", "la", "i", "gli", "le", "un", "uno", "una", "l'"}
            p0_has_art = p0_words[0].lower() in articles or p0.lower().startswith("l'")
            p1_has_art = p1_words[0].lower() in articles or p1.lower().startswith("l'")
            if p0_has_art and not p1_has_art:
                file_title, file_author = p0, p1
            elif p1_has_art and not p0_has_art:
                file_author, file_title = p0, p1
            elif 2 <= len(p1_words) <= 3 and all(w[:1].isupper() for w in p1_words):
                file_title, file_author = p0, p1
            else:
                file_author, file_title = p0, p1

    # Ispeziona le prime 3 pagine per frontespizio e copyright
    front_title = ""
    front_author = ""
    publisher = ""
    copyright_parts: List[str] = []

    max_title_size = body_font_size * 1.4
    for p_idx in range(min(3, len(pages_lines))):
        in_copyright = False
        for line in pages_lines[p_idx]:
            t = normalize_italian_text(line.text)
            if not t:
                continue
            if any(jp.search(t) for jp in JUNK_RELEASE_PATTERNS):
                continue
            low = t.lower()
            if "copyright" in low or "©" in low:
                copyright_parts.append(t.rstrip(","))
                in_copyright = True
                continue
            if in_copyright and len(t) <= 30 and line.max_font_size <= body_font_size * 1.1:
                copyright_parts.append(t.rstrip(","))
                in_copyright = False
                continue
            in_copyright = False
            if low in {
                "sellerio", "mondadori", "einaudi", "feltrinelli", "bompiani", "rizzoli",
                "garzanti", "longanesi", "adelphi", "laterza", "minimum fax", "marsilio",
                "guanda", "tea", "bur", "newton compton",
            }:
                publisher = t.title() if t.isupper() else t
                continue
            # Non scambiare mai un numero di capitolo ("I", "1", "Uno", "Capitolo 1", "Prologo") per il titolo del libro
            clean_tok = low.strip(" .-*—–")
            if (
                clean_tok in STRUCTURAL_HEADINGS
                or clean_tok in ITALIAN_NUMBER_WORDS
                or clean_tok.isdigit()
                or is_valid_roman_numeral(clean_tok)
                or _RE_EXPLICIT_CHAPTER.match(t)
            ):
                continue
            if line.max_font_size > max_title_size and len(t) <= 80:
                if front_title and not front_author:
                    front_author = front_title
                max_title_size = line.max_font_size
                front_title = t
            elif line.max_font_size >= (body_font_size * 1.2) and line.is_bold and not front_author:
                front_author = t

    copyright_notice = ", ".join(copyright_parts)

    # Metadati interni PDF
    meta = doc.metadata or {}
    meta_title = (meta.get("title") or "").strip()
    meta_author = (meta.get("author") or "").strip()

    def _is_clean_meta(val: str) -> bool:
        if not val or len(val) < 2:
            return False
        low = val.lower()
        return not any(junk in low for junk in JUNK_METADATA_SUBSTRINGS)

    title = front_title or (meta_title if _is_clean_meta(meta_title) else "") or file_title or "Documento"
    author = front_author or (meta_author if _is_clean_meta(meta_author) else "") or file_author or "Autore Sconosciuto"

    title = normalize_italian_text(title)
    author = normalize_italian_text(author)
    return title, author, publisher, copyright_notice


# ---------------------------------------------------------------------------
# Estrazione Righe PDF, Pulizia Header/Footer e Ricostruzione Paragrafi
# ---------------------------------------------------------------------------

def extract_pdf_lines_by_page(doc: fitz.Document) -> Tuple[List[List[PdfLine]], float, float, float]:
    """
    Estrae tutte le righe testuali (ignorando qualsiasi immagine) da ogni pagina del PDF.
    Unisce i frammenti di riga che giacciono sulla stessa coordinata verticale y0
    (es. battute separate da spazi larghi sulla stessa riga).
    Restituisce: (pages_lines, body_font_size, body_left_margin, body_right_margin).
    """
    font_size_counter: Counter[float] = Counter()
    left_margins: Counter[float] = Counter()
    right_margins: Counter[float] = Counter()
    raw_pages: List[List[PdfLine]] = []

    for page_idx, page in enumerate(doc):
        page_num = page_idx + 1
        pw = float(page.rect.width)
        ph = float(page.rect.height)
        text_dict = page.get_text("dict")
        extracted_lines: List[PdfLine] = []

        for block in text_dict.get("blocks", []):
            # Ignora tassativamente i blocchi immagine (type != 0)
            if block.get("type", 0) != 0:
                continue
            for line in block.get("lines", []):
                spans_list: List[TextSpan] = []
                for sp in line.get("spans", []):
                    raw_s = sp.get("text", "")
                    if not raw_s:
                        continue
                    flags = int(sp.get("flags", 0))
                    font_name = str(sp.get("font", ""))
                    font_lower = font_name.lower()
                    is_bold = bool(flags & 16) or ("bold" in font_lower) or ("black" in font_lower)
                    is_italic = bool(flags & 2) or ("italic" in font_lower) or ("oblique" in font_lower)
                    fsize = round(float(sp.get("size", 10.0)), 1)
                    color = int(sp.get("color", 0))
                    spans_list.append(
                        TextSpan(
                            text=raw_s,
                            font_size=fsize,
                            font_name=font_name,
                            color=color,
                            is_bold=is_bold,
                            is_italic=is_italic,
                        )
                    )
                if not spans_list:
                    continue
                full_str = "".join(s.text for s in spans_list)
                if not full_str.strip():
                    continue
                bbox = line.get("bbox", (0.0, 0.0, 0.0, 0.0))
                pdf_line = PdfLine(
                    page_num=page_num,
                    bbox=(float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])),
                    spans=spans_list,
                    page_width=pw,
                    page_height=ph,
                )
                extracted_lines.append(pdf_line)

        # Ordina le righe dall'alto in basso e da sinistra a destra
        extracted_lines.sort(key=lambda l: (round(l.y0, 1), l.x0))

        # Unisce i frammenti che si trovano sulla stessa riga visiva (stesso y0 entro 3pt)
        merged_lines: List[PdfLine] = []
        for l in extracted_lines:
            if merged_lines and abs(l.y0 - merged_lines[-1].y0) <= 3.0 and l.x0 >= (merged_lines[-1].x1 - 5.0):
                prev = merged_lines[-1]
                gap = l.x0 - prev.x1
                if gap > 2.0 and not prev.raw_text.endswith(" ") and not l.raw_text.startswith(" "):
                    prev.spans.append(
                        TextSpan(
                            text=" ",
                            font_size=prev.max_font_size,
                            font_name=prev.spans[-1].font_name,
                            color=prev.spans[-1].color,
                            is_bold=prev.spans[-1].is_bold,
                            is_italic=prev.spans[-1].is_italic,
                        )
                    )
                prev.spans.extend(l.spans)
                prev.bbox = (
                    min(prev.x0, l.x0),
                    min(prev.y0, l.y0),
                    max(prev.x1, l.x1),
                    max(prev.y1, l.y1),
                )
            else:
                merged_lines.append(l)

        for l in merged_lines:
            t_len = len(l.text)
            font_size_counter[l.max_font_size] += t_len
            if t_len > 35:
                left_margins[round(l.x0, 0)] += 1
                right_margins[round(l.x1, 0)] += 1

        raw_pages.append(merged_lines)

    body_font_size = font_size_counter.most_common(1)[0][0] if font_size_counter else 10.0
    body_left_margin = left_margins.most_common(1)[0][0] if left_margins else 56.0
    body_right_margin = right_margins.most_common(1)[0][0] if right_margins else 555.0

    # Rimozione di intestazioni/piè di pagina ripetuti e numeri di pagina a margine
    header_footer_counts: Counter[str] = Counter()
    for p_lines in raw_pages:
        if not p_lines:
            continue
        for edge_line in (p_lines[0], p_lines[-1]):
            if edge_line.y0 < edge_line.page_height * 0.09 or edge_line.y1 > edge_line.page_height * 0.91:
                norm_edge = re.sub(r"\d+", "#", edge_line.text.strip().lower())
                if norm_edge:
                    header_footer_counts[norm_edge] += 1

    cleaned_pages: List[List[PdfLine]] = []
    for p_lines in raw_pages:
        filtered: List[PdfLine] = []
        for idx, l in enumerate(p_lines):
            is_edge = idx == 0 or idx == (len(p_lines) - 1)
            in_margin_zone = (l.y0 < l.page_height * 0.085) or (l.y1 > l.page_height * 0.915)
            txt = l.text.strip()
            if is_edge and in_margin_zone:
                # Numero di pagina isolato (es. "12", "- 12 -", "Pag. 12")
                if re.match(r"^(?:pag\.?\s*|p\.?\s*)?[-–—]?\s*\d{1,4}\s*[-–—]?$", txt, re.IGNORECASE):
                    continue
                norm_edge = re.sub(r"\d+", "#", txt.lower())
                if header_footer_counts[norm_edge] >= 3 and len(raw_pages) >= 5:
                    continue
            filtered.append(l)
        cleaned_pages.append(filtered)

    return cleaned_pages, body_font_size, body_left_margin, body_right_margin


def spans_to_inline_html(spans: Sequence[TextSpan]) -> str:
    """
    Converte una sequenza di TextSpan in HTML inline pulito, preservando
    corsivi (<em>) e grassetti (<strong>) e applicando la normalizzazione italiana
    al testo complessivo.
    """
    if not spans:
        return ""

    # Raggruppa span adiacenti con lo stesso stile (is_bold, is_italic)
    grouped: List[Tuple[bool, bool, str]] = []
    for sp in spans:
        if not sp.text:
            continue
        # Ignora link spuri o tag vuoti
        if grouped and grouped[-1][0] == sp.is_bold and grouped[-1][1] == sp.is_italic:
            grouped[-1] = (sp.is_bold, sp.is_italic, grouped[-1][2] + sp.text)
        else:
            grouped.append((sp.is_bold, sp.is_italic, sp.text))

    if not grouped:
        return ""

    # Se nessun frammento ha corsivo o grassetto, normalizza direttamente l'intera riga
    if not any(b or i for b, i, _ in grouped):
        full_norm = normalize_italian_text("".join(t for _, _, t in grouped))
        return html.escape(full_norm, quote=False)

    # Altrimenti usa segnaposto sicuri per preservare <em> e <strong> durante la normalizzazione
    B_OPEN, B_CLOSE = "\ue000", "\ue001"
    I_OPEN, I_CLOSE = "\ue002", "\ue003"
    parts: List[str] = []
    for is_b, is_i, seg_txt in grouped:
        if not seg_txt.strip():
            parts.append(seg_txt)
            continue
        # Mantieni eventuali spazi iniziali/finali fuori dai tag di stile
        lead = seg_txt[: len(seg_txt) - len(seg_txt.lstrip())]
        trail = seg_txt[len(seg_txt.rstrip()) :]
        core = seg_txt.strip()
        tagged = core
        if is_i:
            tagged = f"{I_OPEN}{tagged}{I_CLOSE}"
        if is_b:
            tagged = f"{B_OPEN}{tagged}{B_CLOSE}"
        parts.append(f"{lead}{tagged}{trail}")

    norm_str = normalize_italian_text("".join(parts))
    escaped = html.escape(norm_str, quote=False)
    escaped = (
        escaped.replace(B_OPEN, "<strong>")
        .replace(B_CLOSE, "</strong>")
        .replace(I_OPEN, "<em>")
        .replace(I_CLOSE, "</em>")
    )
    return escaped


def join_hyphenated_or_wrapped_html(prev_html: str, next_html: str) -> str:
    """
    Unisce due righe appartenenti allo stesso paragrafo gestendo la de-sillabazione
    a fine riga (distinguendo i composti come 'roseo-maialisca' dalle sillabazioni normali).
    """
    prev_stripped = prev_html.rstrip()
    next_stripped = next_html.lstrip()
    if not prev_stripped:
        return next_stripped
    if not next_stripped:
        return prev_stripped

    # Verifica se la riga precedente termina con un trattino di sillabazione '-'
    # (escludendo trattini lunghi di dialogo '–' / '—' o '--')
    if prev_stripped.endswith("-") and not prev_stripped.endswith(("--", " -", "–", "—")):
        # Estrai l'ultima parola prima del trattino (ignorando eventuali tag HTML di chiusura)
        plain_prev = re.sub(r"<[^>]+>", "", prev_stripped[:-1])
        plain_next = re.sub(r"<[^>]+>", "", next_stripped)
        m_last = re.search(r"([A-Za-zÀ-ÿ]+)$", plain_prev)
        m_first = re.match(r"^([a-zàèéìòù]+)", plain_next)
        if m_last and m_first:
            prefix_word = m_last.group(1).lower()
            if prefix_word in COMPOUND_HYPHEN_PREFIXES:
                # Parola composta (es. roseo-maialisca): mantieni il trattino senza spazio
                return prev_stripped + next_stripped
            else:
                # Sillabazione tipografica a fine riga: rimuovi il trattino e unisci
                return prev_stripped[:-1] + next_stripped

    return prev_stripped + " " + next_stripped


def _split_same_line_dialogues(line_html: str) -> List[str]:
    """
    Se una singola riga contiene più battute di dialogo distinte separate da
    chiusura virgolette + punto + apertura virgolette (es. “Che fu?”. “C'è una signura”.)
    le mantiene leggibili; se invece una frase narrativa termina con virgolette e punto
    e subito dopo inizia una nuova battuta esclamativa/interrogativa, le separa in paragrafi.
    """
    return [line_html]


def lines_to_paragraph_blocks(
    lines: Sequence[PdfLine],
    body_font_size: float,
    body_left_margin: float,
    body_right_margin: float,
) -> List[ParagraphBlock]:
    """
    Ricostruisce i paragrafi (<p>) e gli stacchi di scena (<hr/>) a partire
    dalla sequenza di PdfLine di un capitolo o sezione.
    """
    blocks: List[ParagraphBlock] = []
    current_html = ""
    prev_line: Optional[PdfLine] = None
    typical_line_width = max(200.0, body_right_margin - body_left_margin)

    def _flush_current() -> None:
        nonlocal current_html
        cleaned = current_html.strip()
        if cleaned:
            # Se il paragrafo contiene battute di dialogo distinte affiancate sulla stessa riga
            # (es. “Che fu, Catarè?”. “C'è una signura...”), le separa in paragrafi distinti
            parts = _RE_BACK_TO_BACK_DIALOGUE.split(cleaned)
            for part in parts:
                p_str = part.strip()
                if p_str:
                    blocks.append(ParagraphBlock(kind="p", html_content=p_str))
        current_html = ""

    for line in lines:
        raw_txt = normalize_italian_text(line.text)
        if not raw_txt:
            continue

        # Rileva separatori di scena espliciti (* * *, ***, ---)
        if re.match(r"^[\*\-–—•\s]{3,}$", raw_txt) and ("*" in raw_txt or "•" in raw_txt or len(raw_txt.strip()) <= 8):
            _flush_current()
            blocks.append(ParagraphBlock(kind="scene_break", html_content="* * *"))
            prev_line = line
            continue

        line_html = spans_to_inline_html(line.spans)
        if not line_html:
            continue

        if not current_html:
            current_html = line_html
            prev_line = line
            continue

        assert prev_line is not None
        same_page = line.page_num == prev_line.page_num
        vertical_gap = (line.y0 - prev_line.y1) if same_page else 0.0
        normal_line_gap = max(12.0, body_font_size * 1.45)

        # Criteri per determinare se inizia un nuovo paragrafo o continua il precedente:
        # 1. Ampio spazio verticale nella stessa pagina (stacco di paragrafo o di scena)
        is_large_vertical_gap = same_page and (vertical_gap > normal_line_gap * 1.55)
        is_scene_gap = same_page and (vertical_gap > normal_line_gap * 2.6)

        # 2. La riga precedente finiva ben prima del margine destro?
        prev_reaches_right = prev_line.x1 >= (body_right_margin - max(38.0, typical_line_width * 0.08))
        prev_plain = normalize_italian_text(prev_line.text)
        prev_ends_sentence = prev_plain.endswith((".", "!", "?", "…", "”", "»", ".\"", "!”", "?”", "”.", "».", ":"))
        prev_ends_hyphen = prev_plain.endswith("-") and not prev_plain.endswith(("--", "–", "—"))

        # 3. La nuova riga inizia con un'indentazione di prima riga o con apertura di dialogo?
        curr_is_indented = (line.x0 - body_left_margin) >= 10.0
        curr_starts_dialogue = raw_txt.startswith(("“", "«", "—", "–", "- "))

        if is_scene_gap:
            _flush_current()
            blocks.append(ParagraphBlock(kind="scene_break", html_content="* * *"))
            current_html = line_html
        elif is_large_vertical_gap:
            _flush_current()
            current_html = line_html
        elif prev_ends_hyphen:
            # Una parola sillabata a fine riga continua SEMPRE sulla riga/pagina successiva
            current_html = join_hyphenated_or_wrapped_html(current_html, line_html)
        elif not prev_reaches_right and prev_ends_sentence:
            # La riga precedente è più corta del margine destro e termina con punto fermo
            _flush_current()
            current_html = line_html
        elif curr_is_indented and prev_ends_sentence:
            # Nuova riga indentata dopo punto fermo
            _flush_current()
            current_html = line_html
        elif curr_starts_dialogue and prev_ends_sentence:
            # Nel PDF di Camilleri (e nella narrativa italiana con a-capo senza rientro),
            # quando una riga finisce al margine destro con punto fermo e la riga successiva
            # inizia con una battuta di dialogo (“... o «...), è un nuovo paragrafo!
            _flush_current()
            current_html = line_html
        else:
            # Continua lo stesso paragrafo (anche a cavallo tra fine pagina e inizio pagina seguente)
            current_html = join_hyphenated_or_wrapped_html(current_html, line_html)

        prev_line = line

    _flush_current()
    return blocks


# ---------------------------------------------------------------------------
# Costruzione Struttura Libro (BookDocument) dal PDF
# ---------------------------------------------------------------------------

def parse_pdf_to_book(pdf_path: Path) -> BookDocument:
    """
    Analizza un file PDF e costruisce l'oggetto BookDocument completo di:
    - Metadati (Titolo, Autore, Editore, Copyright)
    - Sezione preliminare (Sinossi / Quarta di copertina, pulita da watermark)
    - Capitoli e paragrafi formattati
    """
    doc = fitz.open(str(pdf_path))
    total_pages = len(doc)
    pages_lines, body_font_size, body_left_margin, body_right_margin = extract_pdf_lines_by_page(doc)

    total_chars = sum(len(l.text) for p in pages_lines for l in p)
    if total_chars == 0:
        doc.close()
        raise ValueError(
            f"Il file '{pdf_path.name}' non contiene testo selezionabile (probabile scansione fotografica)."
        )

    title, author, publisher, copyright_notice = infer_metadata_from_pdf(
        pdf_path, doc, pages_lines, body_font_size
    )

    # Controlla se il PDF possiede già una TOC (segnalibri) valida
    toc = doc.get_toc()
    doc.close()

    toc_page_titles: Dict[int, List[str]] = {}
    if toc and len(toc) >= 2:
        for entry in toc:
            if len(entry) >= 3:
                _, t_title, t_page = entry[0], str(entry[1]).strip(), int(entry[2])
                if t_title and 1 <= t_page <= total_pages:
                    toc_page_titles.setdefault(t_page, []).append(normalize_italian_text(t_title))

    # Scansiona le pagine per suddividere Frontmatter e Capitoli
    chapters: List[Chapter] = []
    pre_chapter_lines: List[PdfLine] = []
    current_chapter_title: Optional[str] = None
    current_chapter_lines: List[PdfLine] = []

    title_norm_low = title.lower()
    author_norm_low = author.lower()
    author_flipped_low = " ".join(reversed(author.split())).lower()

    for p_idx, p_lines in enumerate(pages_lines):
        page_num = p_idx + 1
        prev_y1: Optional[float] = None

        for l_idx, line in enumerate(p_lines):
            t_norm = normalize_italian_text(line.text)
            if not t_norm:
                continue

            # Ignora i watermark/tag pirata ("Ebook Ita Calibre Collection", "by Filuck", "0090", ecc.)
            if any(jp.search(t_norm) for jp in JUNK_RELEASE_PATTERNS):
                prev_y1 = line.y1
                continue

            # Nelle prime 3 pagine (prima dell'inizio dei capitoli), scarta le righe che
            # ripetono semplicemente Titolo, Autore, Editore o Copyright (già messi nel Frontespizio)
            if current_chapter_title is None and page_num <= 3:
                t_low = t_norm.lower()
                if (
                    t_low == title_norm_low
                    or t_low == author_norm_low
                    or t_low == author_flipped_low
                    or (publisher and t_low == publisher.lower())
                    or "copyright" in t_low
                    or t_low in {"palermo", "milano", "roma", "torino", "firenze", "bologna", "napoli", "venezia"}
                ):
                    prev_y1 = line.y1
                    continue

            # Verifica se questa riga è un titolo di capitolo
            detected_heading = classify_chapter_heading(
                line=line,
                body_font_size=body_font_size,
                body_left_margin=body_left_margin,
                prev_y1=prev_y1,
                is_first_line_on_page=(l_idx == 0),
            )

            # Se non rilevato euristicamente ma la pagina ha una voce TOC che coincide col testo della riga
            if not detected_heading and page_num in toc_page_titles:
                for cand_toc in toc_page_titles[page_num]:
                    if t_norm.lower() == cand_toc.lower():
                        detected_heading = cand_toc
                        break

            if detected_heading:
                # Chiudi eventuale capitolo precedente
                if current_chapter_title is not None:
                    ch_blocks = lines_to_paragraph_blocks(
                        current_chapter_lines, body_font_size, body_left_margin, body_right_margin
                    )
                    if ch_blocks:
                        chapters.append(Chapter(title=current_chapter_title, blocks=ch_blocks))
                    current_chapter_lines = []
                current_chapter_title = detected_heading
                prev_y1 = line.y1
                continue

            if current_chapter_title is None:
                pre_chapter_lines.append(line)
            else:
                current_chapter_lines.append(line)

            prev_y1 = line.y1

    # Chiudi l'ultimo capitolo
    if current_chapter_title is not None and current_chapter_lines:
        ch_blocks = lines_to_paragraph_blocks(
            current_chapter_lines, body_font_size, body_left_margin, body_right_margin
        )
        if ch_blocks:
            chapters.append(Chapter(title=current_chapter_title, blocks=ch_blocks))

    # Costruisci i blocchi di frontmatter (es. Quarta di copertina / Sinossi a pag. 4)
    frontmatter_blocks: List[ParagraphBlock] = []
    if pre_chapter_lines:
        frontmatter_blocks = lines_to_paragraph_blocks(
            pre_chapter_lines, body_font_size, body_left_margin, body_right_margin
        )

    # Caso speciale: se il PDF non aveva nessun titolo di capitolo esplicito (tutto in pre_chapter_lines),
    # suddividiamo o creiamo capitoli leggibili a partire dai blocchi estratti
    if not chapters and frontmatter_blocks:
        # Se il documento è breve (< 60 paragrafi), crea un unico capitolo col titolo del libro;
        # altrimenti suddividi sugli stacchi di scena o ogni ~40 paragrafi per garantire fluidità sugli e-reader
        if len(frontmatter_blocks) <= 60:
            chapters.append(Chapter(title=title, blocks=frontmatter_blocks))
        else:
            chunk_size = 45
            part_num = 1
            for i in range(0, len(frontmatter_blocks), chunk_size):
                chunk = frontmatter_blocks[i : i + chunk_size]
                chapters.append(Chapter(title=f"Parte {part_num}", blocks=chunk))
                part_num += 1
        frontmatter_blocks = []

    return BookDocument(
        title=title,
        author=author,
        language="it",
        publisher=publisher,
        copyright_notice=copyright_notice,
        frontmatter_blocks=frontmatter_blocks,
        chapters=chapters,
        source_filename=pdf_path.name,
        total_pages=total_pages,
    )


# ---------------------------------------------------------------------------
# Generatore EPUB 2/3 Ibrido Standard (Zero Dipendenze Esterne)
# ---------------------------------------------------------------------------

EPUB_CSS = """\
@charset "UTF-8";

body {
    font-family: Georgia, "Times New Roman", "Liberation Serif", serif;
    font-size: 1em;
    line-height: 1.58;
    color: #1a1a1a;
    margin: 4% 5%;
    padding: 0;
    text-align: justify;
    hyphens: auto;
    -webkit-hyphens: auto;
}

/* Frontespizio */
.titlepage {
    text-align: center;
    margin-top: 14%;
    page-break-after: always;
}

.titlepage .author {
    font-size: 1.25em;
    font-weight: bold;
    letter-spacing: 0.04em;
    color: #333333;
    margin-bottom: 1.2em;
    text-indent: 0;
    text-align: center;
}

.titlepage .title {
    font-size: 2.0em;
    font-weight: bold;
    line-height: 1.25;
    margin: 0.6em 0 2.2em 0;
    color: #111111;
    text-indent: 0;
    text-align: center;
}

.titlepage .publisher {
    font-size: 1.05em;
    font-weight: bold;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    margin-top: 4em;
    color: #444444;
    text-indent: 0;
    text-align: center;
}

.titlepage .copyright {
    font-size: 0.85em;
    color: #666666;
    margin-top: 1.5em;
    text-indent: 0;
    text-align: center;
}

/* Titoli di Capitolo */
h1.chapter-title {
    font-size: 1.55em;
    font-weight: bold;
    text-align: center;
    margin: 2.2em 0 1.8em 0;
    line-height: 1.3;
    page-break-after: avoid;
    color: #111111;
}

/* Paragrafi */
p {
    margin: 0;
    text-indent: 1.4em;
    text-align: justify;
    orphans: 2;
    widows: 2;
}

h1.chapter-title + p,
hr.scene-break + p,
p.first-para,
.frontmatter p {
    text-indent: 0;
}

.frontmatter p {
    margin-bottom: 0.9em;
}

/* Separatore di scena */
hr.scene-break {
    border: none;
    text-align: center;
    margin: 1.5em auto;
    height: 1.2em;
}

hr.scene-break::after {
    content: "* * *";
    letter-spacing: 0.3em;
    color: #555555;
    font-size: 0.95em;
}

/* Indice (TOC) */
nav#toc h1 {
    font-size: 1.5em;
    text-align: center;
    margin: 1.5em 0 1.2em 0;
}

nav#toc ol {
    list-style-type: none;
    padding-left: 0;
    margin: 0 auto;
    max-width: 28em;
}

nav#toc li {
    margin: 0.55em 0;
    text-align: left;
    border-bottom: 1px dotted #cccccc;
    padding-bottom: 0.25em;
}

nav#toc a {
    text-decoration: none;
    color: #1a1a1a;
    font-weight: normal;
}
"""


def _xhtml_document(title: str, body_inner: str, epub_type: str = "") -> str:
    ns_epub = ' xmlns:epub="http://www.idpf.org/2007/ops"' if epub_type else ""
    body_attr = f' epub:type="{epub_type}"' if epub_type else ""
    safe_title = html.escape(title, quote=True)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE html>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml"{ns_epub} xml:lang="it" lang="it">\n'
        "<head>\n"
        '  <meta charset="UTF-8"/>\n'
        f"  <title>{safe_title}</title>\n"
        '  <link rel="stylesheet" type="text/css" href="style.css"/>\n'
        "</head>\n"
        f"<body{body_attr}>\n"
        f"{body_inner}\n"
        "</body>\n"
        "</html>\n"
    )


def _render_blocks_xhtml(blocks: Sequence[ParagraphBlock], extra_container_class: str = "") -> str:
    lines: List[str] = []
    if extra_container_class:
        lines.append(f'<div class="{extra_container_class}">')
    is_first = True
    for blk in blocks:
        if blk.kind == "scene_break":
            lines.append('  <hr class="scene-break"/>')
            is_first = True
        else:
            cls_attr = ' class="first-para"' if is_first else ""
            lines.append(f"  <p{cls_attr}>{blk.html_content}</p>")
            is_first = False
    if extra_container_class:
        lines.append("</div>")
    return "\n".join(lines)


def write_epub_file(book: BookDocument, output_path: Path) -> None:
    """
    Scrive un file .epub valido e conforme agli standard EPUB 2 / EPUB 3.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    book_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{book.title}-{book.author}-{book.source_filename}"))
    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Elenco dei file XHTML di contenuto: (id, href, label_in_toc, xhtml_string)
    content_items: List[Tuple[str, str, str, str]] = []

    # 1. Frontespizio (titlepage.xhtml)
    tp_parts = ['<div class="titlepage">']
    if book.author and book.author != "Autore Sconosciuto":
        tp_parts.append(f'  <p class="author">{html.escape(book.author)}</p>')
    tp_parts.append(f'  <h1 class="title">{html.escape(book.title)}</h1>')
    if book.publisher:
        tp_parts.append(f'  <p class="publisher">{html.escape(book.publisher)}</p>')
    if book.copyright_notice:
        tp_parts.append(f'  <p class="copyright">{html.escape(book.copyright_notice)}</p>')
    tp_parts.append("</div>")
    titlepage_xhtml = _xhtml_document(book.title, "\n".join(tp_parts), epub_type="titlepage")
    content_items.append(("titlepage", "titlepage.xhtml", "Frontespizio", titlepage_xhtml))

    # 2. Eventuale Sinossi / Quarta di copertina (frontmatter.xhtml)
    if book.frontmatter_blocks:
        fm_body = (
            '  <h1 class="chapter-title">Presentazione</h1>\n'
            + _render_blocks_xhtml(book.frontmatter_blocks, extra_container_class="frontmatter")
        )
        fm_xhtml = _xhtml_document("Presentazione", fm_body, epub_type="frontmatter")
        content_items.append(("frontmatter", "frontmatter.xhtml", "Presentazione", fm_xhtml))

    # 3. Capitoli (chapter_001.xhtml .. chapter_NNN.xhtml)
    for idx, ch in enumerate(book.chapters, start=1):
        item_id = f"chapter_{idx:03d}"
        href = f"{item_id}.xhtml"
        ch_title_esc = html.escape(ch.title)
        ch_body = f'  <h1 class="chapter-title">{ch_title_esc}</h1>\n' + _render_blocks_xhtml(ch.blocks)
        ch_xhtml = _xhtml_document(ch.title, ch_body, epub_type="chapter")
        content_items.append((item_id, href, ch.title, ch_xhtml))

    # 4. Pagina Indice Navigabile EPUB 3 (nav.xhtml)
    nav_li: List[str] = []
    for item_id, href, label, _ in content_items:
        nav_li.append(f'      <li><a href="{href}">{html.escape(label)}</a></li>')
    nav_body = (
        '  <nav epub:type="toc" id="toc">\n'
        "    <h1>Indice</h1>\n"
        "    <ol>\n"
        + "\n".join(nav_li)
        + "\n    </ol>\n"
        "  </nav>"
    )
    nav_xhtml = _xhtml_document("Indice", nav_body, epub_type="toc")

    # 5. NCX per compatibilità EPUB 2 (toc.ncx)
    nav_points: List[str] = []
    # Inseriamo Frontespizio, Indice e tutti i capitoli
    ncx_entries: List[Tuple[str, str, str]] = [
        ("titlepage", "titlepage.xhtml", "Frontespizio"),
        ("nav", "nav.xhtml", "Indice"),
    ] + [(iid, href, lbl) for iid, href, lbl, _ in content_items if iid != "titlepage"]

    for play_order, (iid, href, lbl) in enumerate(ncx_entries, start=1):
        nav_points.append(
            f'    <navPoint id="navPoint-{play_order}" playOrder="{play_order}">\n'
            f"      <navLabel><text>{html.escape(lbl)}</text></navLabel>\n"
            f'      <content src="{href}"/>\n'
            f"    </navPoint>"
        )

    toc_ncx = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
        "  <head>\n"
        f'    <meta name="dtb:uid" content="urn:uuid:{book_uuid}"/>\n'
        '    <meta name="dtb:depth" content="1"/>\n'
        '    <meta name="dtb:totalPageCount" content="0"/>\n'
        '    <meta name="dtb:maxPageNumber" content="0"/>\n'
        "  </head>\n"
        f"  <docTitle><text>{html.escape(book.title)}</text></docTitle>\n"
        f"  <docAuthor><text>{html.escape(book.author)}</text></docAuthor>\n"
        "  <navMap>\n"
        + "\n".join(nav_points)
        + "\n  </navMap>\n"
        "</ncx>\n"
    )

    # 6. Package OPF (content.opf)
    manifest_lines = [
        '    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
        '    <item id="style" href="style.css" media-type="text/css"/>',
        '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
    ]
    for iid, href, _, _ in content_items:
        manifest_lines.append(
            f'    <item id="{iid}" href="{href}" media-type="application/xhtml+xml"/>'
        )

    # Ordine di lettura (spine): Frontespizio -> Presentazione (se presente) -> Indice -> Capitoli
    spine_ids: List[str] = ["titlepage"]
    if any(iid == "frontmatter" for iid, _, _, _ in content_items):
        spine_ids.append("frontmatter")
    spine_ids.append("nav")
    for iid, _, _, _ in content_items:
        if iid not in {"titlepage", "frontmatter"}:
            spine_ids.append(iid)

    spine_lines = [f'    <itemref idref="{sid}"/>' for sid in spine_ids]

    publisher_meta = (
        f"    <dc:publisher>{html.escape(book.publisher)}</dc:publisher>\n"
        if book.publisher
        else ""
    )
    rights_meta = (
        f"    <dc:rights>{html.escape(book.copyright_notice)}</dc:rights>\n"
        if book.copyright_notice
        else ""
    )

    content_opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="BookId" xml:lang="it">\n'
        '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">\n'
        f'    <dc:identifier id="BookId">urn:uuid:{book_uuid}</dc:identifier>\n'
        f"    <dc:title>{html.escape(book.title)}</dc:title>\n"
        f"    <dc:creator>{html.escape(book.author)}</dc:creator>\n"
        "    <dc:language>it</dc:language>\n"
        f"{publisher_meta}"
        f"{rights_meta}"
        f'    <meta property="dcterms:modified">{now_iso}</meta>\n'
        "  </metadata>\n"
        "  <manifest>\n"
        + "\n".join(manifest_lines)
        + "\n  </manifest>\n"
        '  <spine toc="ncx">\n'
        + "\n".join(spine_lines)
        + "\n  </spine>\n"
        "  <guide>\n"
        '    <reference type="title-page" title="Frontespizio" href="titlepage.xhtml"/>\n'
        '    <reference type="toc" title="Indice" href="nav.xhtml"/>\n'
        "  </guide>\n"
        "</package>\n"
    )

    container_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        "  <rootfiles>\n"
        '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
        "  </rootfiles>\n"
        "</container>\n"
    )

    # Creazione archivio ZIP conforme allo standard OCF EPUB
    with zipfile.ZipFile(output_path, "w") as zf:
        # 'mimetype' DEVE essere il primo file nell'archivio, non compresso (ZIP_STORED)
        zi_mime = zipfile.ZipInfo("mimetype")
        zi_mime.compress_type = zipfile.ZIP_STORED
        zf.writestr(zi_mime, b"application/epub+zip")

        zf.writestr("META-INF/container.xml", container_xml.encode("utf-8"), zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/style.css", EPUB_CSS.encode("utf-8"), zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/content.opf", content_opf.encode("utf-8"), zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/toc.ncx", toc_ncx.encode("utf-8"), zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/nav.xhtml", nav_xhtml.encode("utf-8"), zipfile.ZIP_DEFLATED)

        for _, href, _, xhtml_content in content_items:
            zf.writestr(f"OEBPS/{href}", xhtml_content.encode("utf-8"), zipfile.ZIP_DEFLATED)


# ---------------------------------------------------------------------------
# Elaborazione Batch di una Cartella o Singolo PDF
# ---------------------------------------------------------------------------

def convert_single_pdf(
    pdf_path: Path,
    output_dir: Path,
    log_fn: Optional[Callable[[str], None]] = None,
) -> Path:
    """
    Converte un singolo file PDF in EPUB dentro `output_dir`.
    Restituisce il percorso del file .epub generato.
    """
    def _log(msg: str) -> None:
        if log_fn:
            log_fn(msg)

    _log(f"Lettura e analisi: {pdf_path.name} ...")
    book = parse_pdf_to_book(pdf_path)
    out_epub = output_dir / f"{pdf_path.stem}.epub"
    write_epub_file(book, out_epub)

    total_paras = sum(len(c.blocks) for c in book.chapters) + len(book.frontmatter_blocks)
    _log(
        f"  -> Creato: {out_epub.name} | Titolo: \"{book.title}\" | Autore: {book.author} "
        f"| Capitoli: {len(book.chapters)} | Paragrafi: {total_paras}"
    )
    return out_epub


def process_batch(
    input_dir: Path,
    output_dir: Path,
    log_fn: Optional[Callable[[str], None]] = None,
    progress_fn: Optional[Callable[[int, int], None]] = None,
) -> Tuple[int, int, List[Path]]:
    """
    Converte tutti i file .pdf presenti in `input_dir` salvando i corrispondenti .epub in `output_dir`.
    Restituisce (success_count, error_count, generated_paths).
    """
    def _log(msg: str) -> None:
        if log_fn:
            log_fn(msg)

    if not input_dir.exists():
        raise FileNotFoundError(f"La cartella di Input non esiste: {input_dir}")

    output_dir.mkdir(parents=True, exist_ok=True)
    pdf_files = sorted(
        p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"
    )

    if not pdf_files:
        _log(f"Nessun file PDF trovato nella cartella: {input_dir}")
        return 0, 0, []

    total = len(pdf_files)
    _log(f"Trovati {total} file PDF da convertire in '{input_dir}'.")
    success_count = 0
    error_count = 0
    generated: List[Path] = []

    for idx, pdf_file in enumerate(pdf_files, start=1):
        if progress_fn:
            progress_fn(idx - 1, total)
        try:
            out_path = convert_single_pdf(pdf_file, output_dir, log_fn=_log)
            generated.append(out_path)
            success_count += 1
        except Exception as exc:
            error_count += 1
            _log(f"  [ERRORE] {pdf_file.name}: {exc}")
        if progress_fn:
            progress_fn(idx, total)

    _log(
        f"\nCompletato: {success_count}/{total} EPUB generati con successo"
        + (f" ({error_count} errori)." if error_count else ".")
    )
    return success_count, error_count, generated


# ---------------------------------------------------------------------------
# Interfaccia Grafica (GUI) Nativa Windows 10/11 (Win32 API via ctypes)
# + Fallback Tkinter per Linux/macOS
# ---------------------------------------------------------------------------

def _resolve_default_dirs() -> Tuple[Path, Path]:
    script_dir = Path(__file__).resolve().parent
    in_dir = script_dir / "Input"
    out_dir = script_dir / "Output"
    if not in_dir.exists() and Path.cwd().name.lower() == "input":
        in_dir = Path.cwd()
        out_dir = Path.cwd().parent / "Output"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    return in_dir, out_dir


def launch_win32_native_gui(default_input: Path, default_output: Path) -> int:
    """
    GUI nativa Windows 10/11 a 64-bit costruita con ctypes (user32, gdi32, shell32, comctl32, ole32).
    Non richiede Tkinter né librerie esterne: funziona al 100% nel pacchetto Python Embeddable!
    Configura puntatori a 64-bit (c_void_p/c_ssize_t/HWND/HFONT) per evitare crash e selezioni vuote.
    """
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    kernel32 = ctypes.windll.kernel32
    shell32 = ctypes.windll.shell32
    comctl32 = ctypes.windll.comctl32
    ole32 = ctypes.windll.ole32

    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

    comctl32.InitCommonControls()
    ole32.CoInitialize(None)

    WM_COMMAND = 0x0111
    WM_SETFONT = 0x0030
    WM_DESTROY = 0x0002

    WS_OVERLAPPED = 0x00000000
    WS_CAPTION = 0x00C00000
    WS_SYSMENU = 0x00080000
    WS_MINIMIZEBOX = 0x00020000
    WS_VISIBLE = 0x10000000
    WS_CHILD = 0x40000000
    WS_BORDER = 0x00800000
    WS_TABSTOP = 0x00010000
    WS_VSCROLL = 0x00200000
    ES_AUTOHSCROLL = 0x0080
    ES_MULTILINE = 0x0004
    ES_AUTOVSCROLL = 0x0040
    ES_READONLY = 0x0800
    BS_PUSHBUTTON = 0x0000
    BS_DEFPUSHBUTTON = 0x0001
    PBM_SETRANGE32 = 0x0406
    PBM_SETPOS = 0x0402
    EM_SETSEL = 0x00B1
    EM_REPLACESEL = 0x00C2

    ID_EDIT_IN = 101
    ID_BTN_IN = 102
    ID_EDIT_OUT = 103
    ID_BTN_OUT = 104
    ID_BTN_START = 105
    ID_BTN_RUN = ID_BTN_START
    ID_BTN_OPEN_OUT = 106
    ID_PROGRESS = 107
    ID_LOG = 108
    ID_EDIT_LOG = ID_LOG

    WNDPROCTYPE = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROCTYPE),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
        ]

    class BROWSEINFOW(ctypes.Structure):
        _fields_ = [
            ("hwndOwner", wintypes.HWND),
            ("pidlRoot", ctypes.c_void_p),
            ("pszDisplayName", wintypes.LPWSTR),
            ("lpszTitle", wintypes.LPCWSTR),
            ("ulFlags", wintypes.UINT),
            ("lpfn", ctypes.c_void_p),
            ("lParam", wintypes.LPARAM),
            ("iImage", ctypes.c_int),
        ]

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t

    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE

    gdi32.CreateFontW.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        wintypes.LPCWSTR,
    ]
    gdi32.CreateFontW.restype = wintypes.HFONT

    user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
    user32.LoadIconW.restype = wintypes.HICON
    user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
    user32.LoadCursorW.restype = wintypes.HANDLE
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.RegisterClassW.restype = wintypes.ATOM
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.SetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
    user32.SetWindowTextW.restype = wintypes.BOOL
    user32.EnableWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
    user32.EnableWindow.restype = wintypes.BOOL
    user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
    user32.MessageBoxW.restype = ctypes.c_int
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = ctypes.c_ssize_t

    shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BROWSEINFOW)]
    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole32.CoTaskMemFree.restype = None
    shell32.ShellExecuteW.argtypes = [
        wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int
    ]
    shell32.ShellExecuteW.restype = wintypes.HINSTANCE

    BFFCALLBACK = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.UINT, wintypes.LPARAM, wintypes.LPARAM)
    BFFM_INITIALIZED = 1
    BFFM_SETSELECTIONW = 0x0400 + 103  # WM_USER + 103
    BIF_RETURNONLYFSDIRS = 0x00000001
    BIF_EDITBOX = 0x00000010
    BIF_NEWDIALOGSTYLE = 0x00000040

    controls: Dict[int, wintypes.HWND] = {}
    is_running = False

    def get_control_text(ctrl_id: int) -> str:
        hwnd_c = controls[ctrl_id]
        length = user32.GetWindowTextLengthW(hwnd_c)
        buf = ctypes.create_unicode_buffer(length + 2)
        user32.GetWindowTextW(hwnd_c, buf, length + 1)
        return buf.value.strip()

    def set_control_text(ctrl_id: int, text: str) -> None:
        user32.SetWindowTextW(controls[ctrl_id], text)

    def append_log(msg: str) -> None:
        hwnd_log = controls.get(ID_LOG)
        if not hwnd_log:
            return
        line_buf = ctypes.create_unicode_buffer(msg + "\r\n")
        length = user32.GetWindowTextLengthW(hwnd_log)
        user32.SendMessageW(hwnd_log, EM_SETSEL, length, length)
        user32.SendMessageW(hwnd_log, EM_REPLACESEL, 0, ctypes.addressof(line_buf))

    def browse_folder(hwnd_owner: wintypes.HWND, title: str, initial_dir: str = "") -> Optional[str]:
        display_buf = ctypes.create_unicode_buffer(260)
        init_buf = ctypes.create_unicode_buffer(initial_dir) if initial_dir and Path(initial_dir).is_dir() else None

        @BFFCALLBACK
        def _browse_cb(hwnd_dlg: wintypes.HWND, umsg: int, _lp: int, lp_data: int) -> int:
            if umsg == BFFM_INITIALIZED and lp_data:
                user32.SendMessageW(hwnd_dlg, BFFM_SETSELECTIONW, 1, lp_data)
            return 0

        bi = BROWSEINFOW()
        bi.hwndOwner = hwnd_owner
        bi.pidlRoot = None
        bi.pszDisplayName = ctypes.cast(display_buf, wintypes.LPWSTR)
        bi.lpszTitle = title
        bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_EDITBOX | BIF_NEWDIALOGSTYLE
        bi.lpfn = ctypes.cast(_browse_cb, ctypes.c_void_p).value if init_buf else None
        bi.lParam = ctypes.addressof(init_buf) if init_buf else 0
        pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
        if not pidl:
            return None
        try:
            path_buf = ctypes.create_unicode_buffer(1024)
            ok = shell32.SHGetPathFromIDListW(pidl, path_buf)
            return path_buf.value if ok and path_buf.value else None
        finally:
            ole32.CoTaskMemFree(pidl)

    def start_batch_worker(hwnd_main: wintypes.HWND) -> None:
        nonlocal is_running
        if is_running:
            return
        in_str = get_control_text(ID_EDIT_IN)
        out_str = get_control_text(ID_EDIT_OUT)
        if not in_str or not out_str:
            user32.MessageBoxW(hwnd_main, "Seleziona sia la cartella Input che la cartella Output.", "Attenzione", 0x30)
            return
        in_path = Path(in_str)
        out_path = Path(out_str)
        if not in_path.is_dir():
            user32.MessageBoxW(hwnd_main, f"La cartella Input selezionata non esiste:\n{in_path}", "Errore", 0x10)
            return

        is_running = True
        for cid_lock in (ID_BTN_RUN, ID_BTN_IN, ID_BTN_OUT, ID_EDIT_IN, ID_EDIT_OUT):
            user32.EnableWindow(controls[cid_lock], False)
        set_control_text(ID_LOG, "")
        append_log("Avvio elaborazione batch...")
        append_log(f"Cartella PDF (Input):  {in_path}")
        append_log(f"Cartella EPUB (Output): {out_path}")
        append_log("-" * 68)

        def worker() -> None:
            nonlocal is_running
            try:
                def on_prog(idx: int, total: int) -> None:
                    user32.SendMessageW(controls[ID_PROGRESS], PBM_SETRANGE32, 0, max(1, total))
                    user32.SendMessageW(controls[ID_PROGRESS], PBM_SETPOS, idx, 0)

                def on_log(msg: str) -> None:
                    append_log(msg)

                ok_cnt, err_cnt, results = process_batch(
                    in_path, out_path, log_fn=on_log, progress_fn=on_prog
                )
                if not results:
                    append_log("Nessun file .pdf trovato nella cartella di input.")
                    user32.MessageBoxW(
                        hwnd_main,
                        "Nessun file .pdf trovato nella cartella di input selezionata.",
                        "Nessun file PDF",
                        0x40,
                    )
                else:
                    append_log("-" * 68)
                    append_log(f"Elaborazione completata: {ok_cnt}/{len(results)} file EPUB generati con successo.")
                    if ok_cnt > 0 and err_cnt == 0:
                        user32.MessageBoxW(
                            hwnd_main,
                            f"Conversione completata con successo!\n\n"
                            f"File PDF elaborati: {len(results)}\n"
                            f"File EPUB creati: {ok_cnt}\n\n"
                            f"Cartella Output:\n{out_path}",
                            "Crea EPUB — Completato",
                            0x40,
                        )
                    else:
                        user32.MessageBoxW(
                            hwnd_main,
                            f"Conversione completata con {err_cnt} errori!\n\n"
                            f"File PDF elaborati: {len(results)}\n"
                            f"File EPUB creati: {ok_cnt}\n"
                            f"Errori: {err_cnt}\n\n"
                            f"Cartella Output:\n{out_path}",
                            "Crea EPUB — Avviso",
                            0x30,
                        )
            except Exception as exc:
                append_log(f"ERRORE CRITICO: {exc}")
                user32.MessageBoxW(hwnd_main, f"Errore durante la conversione:\n{exc}", "Errore", 0x10)
            finally:
                is_running = False
                for cid_lock in (ID_BTN_RUN, ID_BTN_IN, ID_BTN_OUT, ID_EDIT_IN, ID_EDIT_OUT):
                    user32.EnableWindow(controls[cid_lock], True)

        threading.Thread(target=worker, daemon=True).start()

    def wnd_proc(hwnd: wintypes.HWND, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_COMMAND:
            ctrl_id = wparam & 0xFFFF
            notify_code = (wparam >> 16) & 0xFFFF
            if ctrl_id == ID_BTN_IN and notify_code == 0:
                chosen = browse_folder(
                    hwnd,
                    "Seleziona la cartella contenente i file PDF (Input)",
                    initial_dir=get_control_text(ID_EDIT_IN),
                )
                if chosen:
                    set_control_text(ID_EDIT_IN, chosen)
                return 0
            if ctrl_id == ID_BTN_OUT and notify_code == 0:
                chosen = browse_folder(
                    hwnd,
                    "Seleziona la cartella in cui salvare i file EPUB (Output)",
                    initial_dir=get_control_text(ID_EDIT_OUT),
                )
                if chosen:
                    set_control_text(ID_EDIT_OUT, chosen)
                return 0
            if ctrl_id in (ID_BTN_RUN, ID_BTN_START) and notify_code == 0:
                start_batch_worker(hwnd)
                return 0
            if ctrl_id == ID_BTN_OPEN_OUT and notify_code == 0:
                out_str = get_control_text(ID_EDIT_OUT)
                if out_str:
                    Path(out_str).mkdir(parents=True, exist_ok=True)
                    shell32.ShellExecuteW(hwnd, "open", out_str, None, None, 1)
                return 0
        elif msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    wnd_proc_cb = WNDPROCTYPE(wnd_proc)
    hinst = kernel32.GetModuleHandleW(None)
    class_name = "CreaEpubNativeWin32Class"

    wc = WNDCLASSW()
    wc.style = 0
    wc.lpfnWndProc = wnd_proc_cb
    wc.cbClsExtra = 0
    wc.cbWndExtra = 0
    wc.hInstance = hinst
    wc.hIcon = user32.LoadIconW(None, ctypes.cast(32512, wintypes.LPCWSTR))
    wc.hCursor = user32.LoadCursorW(None, ctypes.cast(32512, wintypes.LPCWSTR))
    wc.hbrBackground = 16  # COLOR_BTNFACE + 1
    wc.lpszMenuName = None
    wc.lpszClassName = class_name
    user32.RegisterClassW(ctypes.byref(wc))

    hwnd_main = user32.CreateWindowExW(
        0,
        class_name,
        "Crea EPUB — Convertitore Intelligente da PDF a EPUB (Italiano)",
        WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX | WS_VISIBLE,
        140,
        120,
        775,
        550,
        None,
        None,
        hinst,
        None,
    )

    hFont = gdi32.CreateFontW(-15, 0, 0, 0, 400, 0, 0, 0, 0, 0, 0, 5, 0, "Segoe UI")
    hFontBold = gdi32.CreateFontW(-16, 0, 0, 0, 700, 0, 0, 0, 0, 0, 0, 5, 0, "Segoe UI")
    hFontMono = gdi32.CreateFontW(-14, 0, 0, 0, 400, 0, 0, 0, 0, 0, 0, 5, 0, "Consolas")

    def add_ctrl(
        cls: str, text: str, style: int, x: int, y: int, w: int, h: int, cid: int = 0, font: Any = hFont
    ) -> wintypes.HWND:
        hw = user32.CreateWindowExW(
            0, cls, text, WS_CHILD | WS_VISIBLE | style, x, y, w, h, hwnd_main, wintypes.HMENU(cid), hinst, None
        )
        font_wparam = font if isinstance(font, int) else (ctypes.cast(font, ctypes.c_void_p).value or 0)
        user32.SendMessageW(hw, WM_SETFONT, font_wparam, 1)
        if cid:
            controls[cid] = hw
        return hw

    add_ctrl("STATIC", "Crea EPUB — Convertitore Intelligente da PDF a EPUB (Italiano Offline)", 0, 20, 16, 720, 26, 0, hFontBold)
    add_ctrl("STATIC", "Cartella Input (PDF):", 0, 20, 54, 155, 24, 0)
    add_ctrl("EDIT", str(default_input), WS_BORDER | WS_TABSTOP | ES_AUTOHSCROLL, 180, 50, 445, 28, ID_EDIT_IN)
    add_ctrl("BUTTON", "Sfoglia...", WS_TABSTOP | BS_PUSHBUTTON, 635, 50, 105, 28, ID_BTN_IN)

    add_ctrl("STATIC", "Cartella Output (EPUB):", 0, 20, 94, 155, 24, 0)
    add_ctrl("EDIT", str(default_output), WS_BORDER | WS_TABSTOP | ES_AUTOHSCROLL, 180, 90, 445, 28, ID_EDIT_OUT)
    add_ctrl("BUTTON", "Sfoglia...", WS_TABSTOP | BS_PUSHBUTTON, 635, 90, 105, 28, ID_BTN_OUT)

    add_ctrl("BUTTON", "Converti tutti i PDF in EPUB", WS_TABSTOP | BS_DEFPUSHBUTTON, 20, 134, 500, 36, ID_BTN_START, hFontBold)
    add_ctrl("BUTTON", "Apri Cartella Output", WS_TABSTOP | BS_PUSHBUTTON, 535, 134, 205, 36, ID_BTN_OPEN_OUT)

    add_ctrl("msctls_progress32", "", WS_BORDER, 20, 182, 720, 22, ID_PROGRESS)

    add_ctrl(
        "EDIT",
        "",
        WS_BORDER | WS_VSCROLL | ES_MULTILINE | ES_AUTOVSCROLL | ES_READONLY,
        20,
        216,
        720,
        275,
        ID_LOG,
        hFontMono,
    )
    append_log("Pronto. Seleziona le cartelle Input e Output e premi 'Converti tutti i PDF in EPUB'.")

    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))

    return 0


run_win32_native_gui = launch_win32_native_gui


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Crea EPUB — Convertitore intelligente batch da PDF a EPUB in italiano (100% offline)."
    )
    parser.add_argument(
        "-i", "--input",
        help="Percorso della cartella di Input (o di un singolo file PDF). Default: ./Input",
    )
    parser.add_argument(
        "-o", "--output",
        help="Percorso della cartella di Output per i file EPUB. Default: ./Output",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Avvia l'interfaccia grafica (GUI) per selezionare le cartelle di Input e Output.",
    )
    parser.add_argument(
        "--cli",
        action="store_true",
        help="Forza l'esecuzione da riga di comando (batch).",
    )
    args = parser.parse_args(argv)

    default_in, default_out = _resolve_default_dirs()
    in_path = Path(args.input).resolve() if args.input else default_in
    out_path = Path(args.output).resolve() if args.output else default_out

    # Se lanciato su Windows tramite pythonw.exe o con --gui, avvia la GUI nativa Win32
    is_pythonw = sys.executable.lower().endswith("pythonw.exe")
    if (args.gui or is_pythonw) and not args.cli:
        if sys.platform == "win32":
            return run_win32_native_gui(in_path, out_path)
        else:
            print("Avvio conversione batch (GUI nativa attiva su Windows 10/11)...")

    if in_path.is_file() and in_path.suffix.lower() == ".pdf":
        out_path.mkdir(parents=True, exist_ok=True)
        convert_single_pdf(in_path, out_path, log_fn=print)
        return 0

    ok_cnt, err_cnt, _ = process_batch(in_path, out_path, log_fn=print)
    return 0 if err_cnt == 0 and ok_cnt > 0 else (1 if err_cnt > 0 else 0)


if __name__ == "__main__":
    sys.exit(main())
