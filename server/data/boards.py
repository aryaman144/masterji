"""Board -> source mapping table.

For each board a student can name, which DIKSHA board(s) to search, in which order, and where NCERT books
stand in for the board's own books. Every NCERT mapping carries a status:

  verified        seen directly (official prescription, or DIKSHA trees for that board link NCERT chapter PDFs)
  dikshalinked    DIKSHA trees for this board link NCERT-copyright chapter PDFs for at least one class/subject
                  we checked (evidence noted); other classes/subjects inferred
  unverified      press/search reports only (research/J_book_sources.md) or general knowledge; confirm before relying

The resolver records the status on each chapter it returns, and also flags `uses_ncert_pdf` when the chapter
PDF it picked is NCERT-copyright, which is per-chapter evidence regardless of this table.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ALL = range(1, 13)


@dataclass
class NcertRule:
    classes: range | tuple
    subjects: tuple = ("*",)  # canonical subject keys, or "*"
    status: str = "unverified"
    evidence: str = ""
    first: bool = True  # search NCERT before the board's own DIKSHA books


@dataclass
class Board:
    key: str
    label: str
    diksha: str | None  # DIKSHA board filter value ("NCERT", "State (Karnataka)", ...)
    aliases: tuple
    ncert: list = field(default_factory=list)
    note: str = ""
    diksha_etextbooks: int | None = None  # Live eTextbook items on DIKSHA, 27-28 Nov 2026
    proxy: bool = False  # ICSE: NCERT used as a topic proxy, labelled as NCERT
    out_of_scope: bool = False


BOARDS: list[Board] = [
    Board(
        "ncert",
        "NCERT",
        "NCERT",
        ("ncert", "एनसीईआरटी"),
        diksha_etextbooks=15207,
        note="NCERT's own books. DIKSHA NCERT trees are current (e.g. Class 10 Science tree updated 22 Oct 2026).",
    ),
    Board(
        "cbse",
        "CBSE",
        "CBSE",
        ("cbse", "central board", "सीबीएसई", "c b s e", "kendriya"),
        ncert=[
            NcertRule(
                ALL,
                status="verified",
                evidence="CBSE prescribes NCERT books; DIKSHA's CBSE Class 10 Science tree "
                "(do_312796455245733888120257) links the NCERT chapter PDFs.",
            )
        ],
        diksha_etextbooks=18,
        note="CBSE itself has only 18 eTextbook items; its 413 textbook trees reuse NCERT PDFs.",
    ),
    Board(
        "icse",
        "ICSE / ISC (CISCE)",
        None,
        ("icse", "isc", "cisce", "council"),
        ncert=[
            NcertRule(
                ALL,
                status="proxy",
                evidence="ICSE books are private publishers' (Selina, Frank...). Legal route: CISCE syllabus "
                "as the topic map, matching NCERT chapter as grounding, labelled as NCERT.",
            )
        ],
        proxy=True,
        note="No ICSE books on DIKSHA; do not scrape publisher books.",
    ),
    Board(
        "ib",
        "IB",
        None,
        ("ib", "international baccalaureate"),
        out_of_scope=True,
        note="Out of scope (not our ICP).",
    ),
    Board(
        "nios",
        "NIOS",
        "NIOS",
        ("nios", "open school"),
        diksha_etextbooks=2289,
        note="NIOS copyright policy prohibits redistribution: private reference only.",
    ),
    Board(
        "up",
        "Uttar Pradesh (UPMSP / Basic Shiksha Parishad)",
        "State (Uttar Pradesh)",
        ("up", "u p", "uttar pradesh", "upmsp", "up board", "यूपी", "उत्तर प्रदेश"),
        ncert=[
            NcertRule(
                range(9, 13),
                status="dikshalinked",
                evidence="DIKSHA's UP 'Science Textbook for Class X' (do_31304486085867110415044) links NCERT "
                "jesc1 chapter PDFs (old 16-chapter edition). 9-12 NCERT adoption per press (unverified).",
            ),
            NcertRule(
                (1, 2, 3),
                status="unverified",
                evidence="Phased NCERT adoption for Classes 1-3 (press reports).",
            ),
        ],
        diksha_etextbooks=859,
        note="UP's own DIKSHA items are mostly D.El.Ed/teacher material; Class 6-8 trees are videos only.",
    ),
    Board(
        "mp",
        "Madhya Pradesh (MPBSE)",
        "State (Madhya Pradesh)",
        ("mp", "m p", "madhya pradesh", "mpbse", "मध्य प्रदेश"),
        ncert=[
            NcertRule(
                (5, 8),
                status="unverified",
                evidence="NCERT compulsory for Classes 5 and 8 (press report).",
            ),
            NcertRule(
                range(9, 13),
                status="unverified",
                evidence="MPBSE 9-12 widely reported as NCERT-based; not checked.",
            ),
        ],
        diksha_etextbooks=4726,
    ),
    Board(
        "bihar",
        "Bihar (BSEB / SCERT Bihar)",
        "State (Bihar)",
        ("bihar", "bseb", "बिहार"),
        ncert=[
            NcertRule(
                range(9, 13),
                status="unverified",
                first=False,
                evidence="BSEB 9-12 reported as NCERT-based; DIKSHA has Bihar's own books first.",
            )
        ],
        diksha_etextbooks=3514,
    ),
    Board(
        "karnataka",
        "Karnataka (KSEAB / KTBS)",
        "State (Karnataka)",
        ("karnataka", "kseeb", "kseab", "ktbs", "ಕರ್ನಾಟಕ"),
        ncert=[
            NcertRule(
                range(9, 11),
                ("science", "maths"),
                status="unverified",
                first=False,
                evidence="Karnataka's Class 10 Science chapter list on DIKSHA is NCERT's (translated, "
                "pre-2023 16-chapter edition); used only when Karnataka's own PDFs are missing.",
            )
        ],
        note="Own books. Science/Maths chapter lists for 8-10 mirror NCERT's (translated), observed on DIKSHA.",
        diksha_etextbooks=4470,
    ),
    Board(
        "gujarat",
        "Gujarat (GSEB / GSSTB)",
        "State (Gujarat)",
        ("gujarat", "gseb", "gsstb", "ગુજરાત"),
        ncert=[
            NcertRule(
                range(9, 13),
                ("science", "maths"),
                status="unverified",
                first=False,
                evidence="GSEB reported to follow NCERT for Science/Maths 9-12; own Gujarati books on DIKSHA.",
            )
        ],
        diksha_etextbooks=2231,
    ),
    Board(
        "ap",
        "Andhra Pradesh",
        "State (Andhra Pradesh)",
        ("andhra", "andhra pradesh", "ap board"),
        diksha_etextbooks=5924,
    ),
    Board("assam", "Assam (SEBA)", "State (Assam)", ("assam", "seba"), diksha_etextbooks=3832),
    Board("punjab", "Punjab (PSEB)", "State (Punjab)", ("punjab", "pseb"), diksha_etextbooks=2336),
    Board("goa", "Goa", "State (Goa)", ("goa",), diksha_etextbooks=2137),
    Board(
        "jharkhand",
        "Jharkhand (JAC)",
        "State (Jharkhand)",
        ("jharkhand", "jac"),
        ncert=[NcertRule(range(9, 13), status="unverified", first=False)],
        diksha_etextbooks=925,
    ),
    Board(
        "himachal",
        "Himachal Pradesh (HPBOSE)",
        "State (Himachal Pradesh)",
        ("himachal", "hp board", "hpbose"),
        ncert=[NcertRule(range(9, 13), status="unverified", first=False)],
        diksha_etextbooks=783,
    ),
    Board(
        "haryana",
        "Haryana (HBSE)",
        "State (Haryana)",
        ("haryana", "hbse"),
        ncert=[
            NcertRule(
                ALL,
                status="dikshalinked",
                evidence="DIKSHA's Haryana 'Class 10 Science' (do_31302227634282496016276) links NCERT chapter PDFs.",
            )
        ],
        diksha_etextbooks=57,
    ),
    Board(
        "delhi",
        "Delhi (DoE, CBSE-affiliated)",
        "State (Delhi)",
        ("delhi", "दिल्ली"),
        ncert=[
            NcertRule(
                ALL,
                status="dikshalinked",
                evidence="DIKSHA's Delhi 'Class 10 Science' (do_31304327401913548816088) links NCERT chapter PDFs.",
            )
        ],
        diksha_etextbooks=295,
    ),
    Board(
        "meghalaya",
        "Meghalaya (MBOSE)",
        "State (Meghalaya)",
        ("meghalaya", "mbose"),
        ncert=[
            NcertRule(
                range(1, 11),
                status="unverified",
                evidence="Shift to NCERT for Classes 1-10 (press report).",
            )
        ],
        diksha_etextbooks=110,
    ),
    Board(
        "uttarakhand",
        "Uttarakhand (UBSE)",
        "State (Uttarakhand)",
        ("uttarakhand", "ubse"),
        ncert=[NcertRule(ALL, status="unverified")],
        note="Thin on DIKSHA (68 PDF resources).",
        diksha_etextbooks=0,
    ),
    Board(
        "chandigarh",
        "Chandigarh",
        "State (Chandigarh)",
        ("chandigarh",),
        ncert=[NcertRule(ALL, status="unverified", evidence="CBSE-affiliated UT schools.")],
        diksha_etextbooks=193,
    ),
    Board(
        "jk",
        "Jammu and Kashmir (JKBOSE)",
        "State (Jammu and Kashmir)",
        ("jammu", "kashmir", "jkbose"),
        ncert=[NcertRule(range(9, 13), status="unverified", first=False)],
        diksha_etextbooks=406,
    ),
    Board(
        "tripura",
        "Tripura (TBSE)",
        "State (Tripura)",
        ("tripura", "tbse"),
        ncert=[NcertRule(ALL, status="unverified")],
        diksha_etextbooks=233,
    ),
    Board(
        "chhattisgarh",
        "Chhattisgarh (CGBSE)",
        "State (Chhattisgarh)",
        ("chhattisgarh", "cgbse"),
        diksha_etextbooks=191,
    ),
    Board(
        "rajasthan",
        "Rajasthan (RBSE)",
        "State (Rajasthan)",
        ("rajasthan", "rbse"),
        diksha_etextbooks=537,
    ),
    Board("manipur", "Manipur", "State (Manipur)", ("manipur",), diksha_etextbooks=565),
    Board("nagaland", "Nagaland", "State (Nagaland)", ("nagaland",), diksha_etextbooks=161),
    Board("mizoram", "Mizoram", "State (Mizoram)", ("mizoram",), diksha_etextbooks=84),
    Board(
        "odisha",
        "Odisha (BSE Odisha)",
        "State (Odisha)",
        ("odisha", "orissa"),
        diksha_etextbooks=295,
        note="Thin on DIKSHA; state portal needed.",
    ),
    Board(
        "wb",
        "West Bengal (WBBSE)",
        "State (West Bengal)",
        ("west bengal", "bengal", "wbbse"),
        diksha_etextbooks=324,
        note="Thin on DIKSHA; state portal needed.",
    ),
    Board(
        "telangana",
        "Telangana",
        "State (Telangana)",
        ("telangana",),
        diksha_etextbooks=304,
        note="Thin on DIKSHA; scert.telangana.gov.in.",
    ),
    Board(
        "maharashtra",
        "Maharashtra (Balbharati)",
        "State (Maharashtra)",
        ("maharashtra", "balbharati", "msbshse"),
        diksha_etextbooks=21,
        note="Gap: 21 eTextbooks. Full text at books.ebalbharati.in (free PDFs).",
    ),
    Board(
        "tn",
        "Tamil Nadu (Samacheer)",
        "State (Tamil Nadu)",
        ("tamil nadu", "tn board", "samacheer"),
        diksha_etextbooks=16,
        note="Gap: 16 eTextbooks. textbooksonline.tn.nic.in.",
    ),
    Board(
        "kerala",
        "Kerala (SCERT)",
        "State (Kerala)",
        ("kerala",),
        diksha_etextbooks=0,
        note="Gap: no eTextbooks on DIKSHA. samagra.kite.kerala.gov.in.",
    ),
]

_BY_KEY = {b.key: b for b in BOARDS}


def _norm(s: str) -> str:
    return re.sub(r"[^\w\s]", " ", s.lower()).strip()


def find_board(spoken: str) -> Board | None:
    """'CBSE', 'UP board', 'State (Karnataka)', 'कर्नाटक' ... -> Board."""
    q = _norm(spoken)
    q = re.sub(r"\b(state|board|of|the|बोर्ड)\b", " ", q)
    q = re.sub(r"\s+", " ", q).strip()
    if not q:
        return None
    for b in BOARDS:
        if b.diksha and _norm(b.diksha) == _norm(spoken):
            return b
    for b in BOARDS:
        if q == b.key or q in b.aliases:
            return b
    for b in BOARDS:  # longest alias contained in the query
        for a in sorted(b.aliases, key=len, reverse=True):
            if len(a) > 2 and re.search(rf"(^|\s){re.escape(a)}(\s|$)", q):
                return b
    return None


def ncert_rule(board: Board, cls: int, subject_key: str | None) -> NcertRule | None:
    for r in board.ncert:
        if cls in r.classes and ("*" in r.subjects or (subject_key and subject_key in r.subjects)):
            return r
    return None


def source_plan(board: Board, cls: int, subject_key: str | None) -> list[dict]:
    """Ordered DIKSHA boards to search for this request, each with its mapping status."""
    if board.out_of_scope:
        return []
    plan: list[dict] = []
    if board.key == "ncert":
        return [{"diksha_board": "NCERT", "via": "own", "status": "verified", "evidence": ""}]
    rule = ncert_rule(board, cls, subject_key)
    own = (
        {"diksha_board": board.diksha, "via": "own", "status": "verified", "evidence": ""}
        if board.diksha
        else None
    )
    ncert = (
        {
            "diksha_board": "NCERT",
            "via": "ncert-mapped",
            "status": rule.status,
            "evidence": rule.evidence,
        }
        if rule
        else None
    )
    if ncert and rule.first:
        plan.append(ncert)
        if own and board.key != "cbse":
            plan.append(own)
    else:
        if own:
            plan.append(own)
        if ncert:
            plan.append(ncert)
    return plan
