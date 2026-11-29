"""Which boards use whose books: BoardSource rows (contracts.lane_b.BoardSource). Ported from data layer v0.

Board names are DIKSHA's own board values ("State (Uttar Pradesh)"), plus "CBSE" and "ICSE", so a
BoardSource.board always matches CatalogueChapter.board. To list chapters for a student's board:
  1. rows = BoardSource rows for (board, class)
  2. chapters whose source_board is in {row.source_board}; NCERT books are source_board "NCERT".

verified=True only where seen directly: CBSE's prescription of NCERT books (also seen in DIKSHA's CBSE
trees, which link NCERT chapter PDFs), and each board's own books as listed on DIKSHA. Everything from
press reports (research/J_book_sources.md) or general knowledge is verified=False, with the evidence in `note`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from contracts.lane_b import BoardSource

ALL = list(range(1, 13))


@dataclass(frozen=True)
class NcertRule:
    board: str
    classes: tuple[int, ...]
    verified: bool
    note: str


NCERT_RULES: list[NcertRule] = [
    NcertRule(
        "CBSE",
        tuple(ALL),
        True,
        "CBSE prescribes NCERT books. DIKSHA's CBSE Class 10 Science tree (do_312796455245733888120257) "
        "links the NCERT chapter PDFs (seen 27 Nov 2026).",
    ),
    NcertRule(
        "ICSE",
        tuple(ALL),
        False,
        "Topic proxy only: ICSE/ISC books are private publishers' (Selina, Frank ...). Use the CISCE syllabus "
        "as the topic map and the matching NCERT chapter as grounding, labelled as NCERT.",
    ),
    NcertRule(
        "State (Uttar Pradesh)",
        (1, 2, 3),
        False,
        "Phased NCERT adoption for Classes 1-3 (press reports, J_book_sources.md; Class 4 from 2026-27).",
    ),
    NcertRule(
        "State (Uttar Pradesh)",
        (9, 10, 11, 12),
        False,
        "NCERT-based sets for 9-12 (press reports). DIKSHA's UP 'Science Textbook for Class X' "
        "(do_31304486085867110415044) links NCERT jesc1 chapter PDFs (seen 27 Nov).",
    ),
    NcertRule(
        "State (Madhya Pradesh)",
        (5, 8),
        False,
        "NCERT compulsory for Classes 5 and 8 (press report, J_book_sources.md).",
    ),
    NcertRule(
        "State (Madhya Pradesh)",
        (9, 10, 11, 12),
        False,
        "MPBSE 9-12 widely reported as NCERT-based (general knowledge; not checked).",
    ),
    NcertRule(
        "State (Meghalaya)",
        tuple(range(1, 11)),
        False,
        "Shift to NCERT textbooks for Classes 1-10 (press report, J_book_sources.md).",
    ),
    NcertRule(
        "State (Haryana)",
        tuple(ALL),
        False,
        "DIKSHA's Haryana 'Class 10 Science' (do_31302227634282496016276) links NCERT chapter PDFs "
        "(seen 27 Nov); other classes inferred.",
    ),
    NcertRule(
        "State (Delhi)",
        tuple(ALL),
        False,
        "Delhi DoE schools are CBSE-affiliated; DIKSHA's Delhi 'Class 10 Science' (do_31304327401913548816088) "
        "links NCERT chapter PDFs (seen 27 Nov).",
    ),
    NcertRule(
        "State (Bihar)",
        (9, 10, 11, 12),
        False,
        "BSEB 9-12 reported as NCERT-based (general knowledge, not in J_book_sources); Bihar's own DIKSHA "
        "books come first.",
    ),
    NcertRule(
        "State (Jharkhand)",
        (9, 10, 11, 12),
        False,
        "JAC 9-12 reported as NCERT-based (general knowledge).",
    ),
    NcertRule(
        "State (Himachal Pradesh)",
        (9, 10, 11, 12),
        False,
        "HPBOSE 9-12 reported as NCERT-based (general knowledge).",
    ),
    NcertRule(
        "State (Uttarakhand)",
        tuple(ALL),
        False,
        "UBSE reported as NCERT-based (general knowledge); thin on DIKSHA.",
    ),
    NcertRule(
        "State (Chandigarh)", tuple(ALL), False, "CBSE-affiliated UT schools (general knowledge)."
    ),
    NcertRule(
        "State (Jammu and Kashmir)",
        (9, 10, 11, 12),
        False,
        "JKBOSE 9-12 reported as NCERT-based (general knowledge).",
    ),
    NcertRule(
        "State (Tripura)", tuple(ALL), False, "TBSE reported as NCERT-based (general knowledge)."
    ),
    NcertRule(
        "State (Gujarat)",
        (9, 10, 11, 12),
        False,
        "Science and Maths only: GSEB reported to follow NCERT for these (general knowledge); own Gujarati "
        "books on DIKSHA come first.",
    ),
    NcertRule(
        "State (Karnataka)",
        (9, 10),
        False,
        "Science and Maths only, as a fallback: Karnataka's Class 10 Science chapter list on DIKSHA mirrors "
        "NCERT's (translated, pre-2023 edition); Karnataka's own books come first.",
    ),
]

# Spoken names -> canonical board (used by the chapter picker's voice step).
ALIASES: dict[str, tuple[str, ...]] = {
    "CBSE": ("cbse", "central board", "सीबीएसई", "c b s e", "kendriya", "ncert", "एनसीईआरटी"),
    "ICSE": ("icse", "isc", "cisce", "council"),
    "NIOS": ("nios", "open school"),
    "State (Uttar Pradesh)": (
        "up",
        "u p",
        "uttar pradesh",
        "upmsp",
        "up board",
        "यूपी",
        "उत्तर प्रदेश",
    ),
    "State (Madhya Pradesh)": ("mp", "m p", "madhya pradesh", "mpbse", "मध्य प्रदेश"),
    "State (Bihar)": ("bihar", "bseb", "बिहार"),
    "State (Karnataka)": ("karnataka", "kseeb", "kseab", "ktbs", "ಕರ್ನಾಟಕ"),
    "State (Gujarat)": ("gujarat", "gseb", "gsstb", "ગુજરાત"),
    "State (Andhra Pradesh)": ("andhra", "andhra pradesh", "ap board"),
    "State (Assam)": ("assam", "seba"),
    "State (Punjab)": ("punjab", "pseb"),
    "State (Goa)": ("goa",),
    "State (Jharkhand)": ("jharkhand", "jac"),
    "State (Himachal Pradesh)": ("himachal", "hp board", "hpbose"),
    "State (Haryana)": ("haryana", "hbse"),
    "State (Delhi)": ("delhi", "दिल्ली"),
    "State (Meghalaya)": ("meghalaya", "mbose"),
    "State (Uttarakhand)": ("uttarakhand", "ubse"),
    "State (Chandigarh)": ("chandigarh",),
    "State (Jammu and Kashmir)": ("jammu", "kashmir", "jkbose"),
    "State (Tripura)": ("tripura", "tbse"),
    "State (Chhattisgarh)": ("chhattisgarh", "cgbse"),
    "State (Rajasthan)": ("rajasthan", "rbse"),
    "State (Manipur)": ("manipur",),
    "State (Nagaland)": ("nagaland",),
    "State (Mizoram)": ("mizoram",),
    "State (Odisha)": ("odisha", "orissa"),
    "State (West Bengal)": ("west bengal", "bengal", "wbbse"),
    "State (Telangana)": ("telangana",),
    "State (Maharashtra)": ("maharashtra", "balbharati", "msbshse"),
    "State (Tamil Nadu)": ("tamil nadu", "tn board", "samacheer"),
    "State (Kerala)": ("kerala",),
}

# Boards DIKSHA covers thinly or not at all (28 Nov counts of Live eTextbook items); these need state portals.
STATE_PORTAL_GAPS = {
    "State (Kerala)": "No eTextbooks on DIKSHA; samagra.kite.kerala.gov.in.",
    "State (Tamil Nadu)": "16 eTextbook items; textbooksonline.tn.nic.in.",
    "State (Maharashtra)": "21 eTextbook items; free PDFs at books.ebalbharati.in.",
    "State (West Bengal)": "324 items, thin; wbbse.wb.gov.in.",
    "State (Telangana)": "304 items, thin; scert.telangana.gov.in.",
}

DIKSHA_NCERT = "NCERT"  # DIKSHA's board value for NCERT's own uploads
NCERT_BOARD = "CBSE"  # NCERT books are catalogued under CBSE, source_board "NCERT"


def canonical_board(diksha_board: str | None) -> str:
    """DIKSHA board value -> catalogue board. NCERT's own uploads are catalogued under CBSE."""
    b = (diksha_board or "").strip()
    if not b:
        return "Unknown"
    if b.upper() == DIKSHA_NCERT:
        return NCERT_BOARD
    if b.upper() in ("CBSE", "NIOS"):
        return b.upper()
    return b


def ncert_sources() -> list[BoardSource]:
    return [
        BoardSource(
            board=r.board,
            classes=list(r.classes),
            source_board="NCERT",
            verified=r.verified,
            note=r.note,
        )
        for r in NCERT_RULES
    ]


def own_sources(
    classes_by_board: dict[str, set[int]], counts: dict[str, int] | None = None
) -> list[BoardSource]:
    """One row per board that has its own (non-NCERT) books in the catalogue: verified, since we listed them."""
    out = []
    for board, classes in sorted(classes_by_board.items()):
        if not classes or board in ("Unknown",):
            continue
        n = (counts or {}).get(board)
        note = (
            "Own books listed on DIKSHA (Live eTextbook chapter PDFs"
            + (f", {n:,} rows" if n else "")
            + ")."
        )
        if board == "NIOS":
            note += " NIOS copyright prohibits redistribution: private reference only."
        if board in STATE_PORTAL_GAPS:
            note += " Gap: " + STATE_PORTAL_GAPS[board]
        out.append(
            BoardSource(
                board=board, classes=sorted(classes), source_board=board, verified=True, note=note
            )
        )
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s.lower())).strip()


def find_board(spoken: str) -> str | None:
    """'CBSE', 'UP board', 'State (Karnataka)', 'कर्नाटक' ... -> canonical board name."""
    raw = _norm(spoken)
    for b in ALIASES:
        if _norm(b) == raw:
            return b
    q = re.sub(r"\b(state|board|of|the|बोर्ड)\b", " ", raw)
    q = re.sub(r"\s+", " ", q).strip()
    if not q:
        return None
    for b, al in ALIASES.items():
        if q in al:
            return b
    for b, al in ALIASES.items():  # longest alias contained in the query
        for a in sorted(al, key=len, reverse=True):
            if len(a) > 2 and re.search(rf"(^|\s){re.escape(a)}(\s|$)", q):
                return b
    return None
