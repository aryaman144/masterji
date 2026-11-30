"""Legacy Hindi font text -> Unicode Devanagari. Owner: Rushil. Pure Python, no network.

Many NCERT Hindi books (Maths, Chemistry, Kshitij, Sanskrit ...) are set in Walkman-Chanakya-905, a
Kruti Dev style font: the PDF stores Latin letters that only *look* like Devanagari ("Hkwfedk" is
"भूमिका"). PyMuPDF gives us each span's font, so only spans in a legacy font are converted; English,
digits and maths in other fonts stay as they are.

Steps (the usual order for Kruti Dev / Chanakya converters):
1. Glyph pairs that must be split or joined first: word-final "_" is ";", "±" is "Za", and Chanakya
   draws क / फ as "o" / "i" + vowel signs + a hook "Q" ("osQ" = के, "xq.kuiQy" = गुणनफल).
2. Longest-first substitution table, Latin glyph codes -> Unicode.
3. A half letter followed by the ा stroke is the full letter.
4. Move pre-base signs (ि, and the ligatures िं / र्ि) after the consonant cluster they belong to.
5. Move the reph र् (glyph "Z", drawn after its cluster and vowel signs) in front of the cluster.
6. Tidy vowel-sign order (ं typed before its sign; ा + े drawn as two glyphs).
"""

import re

LEGACY_FONT = re.compile(r"chanakya|kruti|walkman|devlys|krutidev", re.IGNORECASE)

# Private-use markers, resolved before convert() returns.
REPH, PRE_IN, REPH_I, SEMI = "", "", "", ""

# Longest keys win (sorted below); order here is for reading only.
_TABLE: dict[str, str] = {
    # independent vowels
    "vkS": "औ", "vks": "ओ", "vkW": "ऑ", "vk": "आ", "v": "अ", "bZ": "ई", "b": "इ", "Å": "ऊ", "m": "उ",
    ",s": "ऐ", ",": "ए", "_": "ऋ",
    # conjuncts and special letters
    "{k": "क्ष", "{": "क्ष्", "=k": "त्र", "=": "त्र्", "Ük": "श्र", "J": "श्र", "K": "ज्ञ",
    "Ùk": "त्त", "Ù": "त्त्", "¼": "द्ध", "}": "द्व", "Ø": "क्र", "Ñ": "कृ", "èk": "ध", "è": "ध्",
    "Î": "क्त", "ô": "क्क", "Þ": "ट्ट", "ß": "ट्ठ", "à": "ड्ड", "á": "ड्ढ", "ê": "ह्य", "Ë": "द्द",
    "Ì": "द्य", "»": "ह्न", "æ": "द्र", "Ê": "ज़", ":": "रू", "#": "रु", "|": "द्य", "â": "हृ",
    "ã": "ह्म", "í": "द्द", "ç": "प्र", "”": "ज़्",
    # consonants: full forms (glyph + ा stroke) before their half forms; Chanakya "/" is a full ध
    "[k": "ख", "[": "ख्", "?k": "घ", "?": "घ्", ".k": "ण", ".": "ण्", "Fk": "थ", "F": "थ्",
    "/": "ध", "Hk": "भ", "H": "भ्", "'k": "श", "'": "श्", '"k': "ष", '"': "ष्",
    "d": "क", "D": "क्", "x": "ग", "X": "ग्", "³": "ङ", "p": "च", "P": "च्", "N": "छ",
    "t": "ज", "T": "ज्", ">": "झ", "¥": "झ्", "´": "ञ", "V": "ट", "B": "ठ", "M": "ड", "<": "ढ",
    "r": "त", "R": "त्", "n": "द", "u": "न", "U": "न्", "i": "प", "I": "प्", "Q": "फ",
    "c": "ब", "C": "ब्", "e": "म", "E": "म्", ";": "य", "j": "र", "y": "ल", "Y": "ल्",
    "o": "व", "O": "व्", "l": "स", "L": "स्", "g": "ह",
    # vowel signs and marks
    "ks": "ो", "kS": "ौ", "k": "ा", "h": "ी", "q": "ु", "w": "ू", "`": "ृ", "s": "े", "S": "ै",
    "a": "ं", "¡": "ँ", "kW": "ॉ", "W": "ॅ", "%": "ः", "~": "्", "+": "़", "z": "्र", "ª": "्र",
    "f": "ि",  # pre-base; moved after its cluster (step 4)
    "¯": PRE_IN,  # िं drawn before its cluster ("¯gnw" = हिंदू)
    "£": REPH_I,  # र्ि: reph + pre-base ि ("vk£dfeMhT+k" = आर्किमिडीज़)
    "Z": REPH,  # resolved in step 5
    # punctuation
    "A": "।", "]": ",", "&": "-", "^": "‘", "*": "’", "Œ": "॰", "\\": "?", "µ": "—",
}  # fmt: skip
_RE_TABLE = re.compile("|".join(re.escape(k) for k in sorted(_TABLE, key=len, reverse=True)))

_SIGNS = "ािीुूृेैोौंँःॉ़"
_SPLIT_KA = re.compile(r"o([sSqwa¡`]*)Q")
_SPLIT_PHA = re.compile(r"i([sSqwa¡`]*)Q")
_FINAL_SEMI = re.compile(r"_(?=\s|$)")

_CONS = "कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह"
_CLUSTER = rf"(?:[{_CONS}]़?्)*[{_CONS}]़?"
_PRE_I = re.compile(rf"ि({_CLUSTER})")
_PRE_IN = re.compile(rf"{PRE_IN}({_CLUSTER})")
_REPH_I = re.compile(rf"{REPH_I}({_CLUSTER})")
_REPH = re.compile(rf"({_CLUSTER})([{_SIGNS}]*){REPH}")
_NASAL_FIRST = re.compile(r"([ंँ])([ािीुूृेैोौ])")
_NASAL_ON_HALF = re.compile(rf"([{_CONS}]़?्)([ंँ])")
_HALF_BEFORE_SIGN = re.compile(r"्([िीुूृेैोौ])")
_U_BEFORE_RA = re.compile(r"([ुू])्र")


def convert(text: str) -> str:
    """One span of legacy-font text -> Unicode Devanagari."""
    s = _FINAL_SEMI.sub(SEMI, text).replace("±", "Za")
    s = _SPLIT_KA.sub(r"d\1", s)
    s = _SPLIT_PHA.sub(r"Q\1", s)
    s = _RE_TABLE.sub(lambda m: _TABLE[m.group(0)], s)
    s = s.replace("़्ा", "़").replace("़्ा", "़").replace("्ा", "")
    s = _PRE_IN.sub(r"\1िं", s)
    s = _REPH_I.sub(r"र्\1ि", s)
    s = _PRE_I.sub(r"\1ि", s)
    s = _REPH.sub(r"र्\1\2", s)
    s = re.sub(r"([ेै])ं\1", r"\1ं", s)  # a doubled े around ं
    s = _NASAL_FIRST.sub(r"\2\1", s)  # ं typed before its vowel sign
    s = _NASAL_ON_HALF.sub(r"\2\1", s)  # ं drawn over a half letter belongs before it
    s = _HALF_BEFORE_SIGN.sub(r"\1", s)  # a half letter carrying a vowel sign is a full one
    s = _U_BEFORE_RA.sub(r"्र\1", s)  # ु/ू typed before the र-phala
    s = s.replace("ाे", "ो").replace("ाै", "ौ")
    for marker, out in ((REPH, "र्"), (PRE_IN, "िं"), (REPH_I, "र्ि"), (SEMI, ";")):
        s = s.replace(marker, out)
    return s


def is_legacy_font(font_name: str) -> bool:
    return bool(LEGACY_FONT.search(font_name or ""))
