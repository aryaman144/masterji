"""Fuzzy matching for spoken input: chapter titles, chapter numbers, subjects and mediums. Ported from data layer v0.

Spoken input arrives as English ("life processes"), romanised Hindi ("jaiv prakram"), Devanagari
("जैव प्रक्रम"), or a number ("chapter 5", "paanchva adhyay", "पाठ 5"). Titles on DIKSHA are in the book's
own script (Devanagari, Kannada, Gujarati ...). We compare everything through one cheap phonetic key:

  1. any Brahmic script -> Devanagari by Unicode block offset (the blocks share the ISCII layout)
  2. Devanagari -> rough Latin (Hindi-style: ज्ञ = gy, final schwa dropped)
  3. a loose key: lowercase, aa->a, ee->i, oo->u, w->v, ph->f, sh->s, aspirate h dropped, final 'a' dropped

Scores are 0..1 and explainable (sequence ratio on keys plus query-token coverage).
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

# ----------------------------------------------------------------------------- script folding
INDIC_BLOCKS = {  # base code point of each 128-char block parallel to Devanagari (0x0900)
    "bengali": 0x0980,
    "gurmukhi": 0x0A00,
    "gujarati": 0x0A80,
    "oriya": 0x0B00,
    "tamil": 0x0B80,
    "telugu": 0x0C00,
    "kannada": 0x0C80,
    "malayalam": 0x0D00,
}


def to_devanagari(text: str) -> str:
    out = []
    for ch in text:
        o = ord(ch)
        if 0x0980 <= o < 0x0D80:
            off = (o - 0x0980) % 0x80
            d = chr(0x0900 + off)
            out.append(d if unicodedata.name(d, "") else "")
        else:
            out.append(ch)
    return "".join(out)


_VOWELS = {
    "अ": "a",
    "आ": "aa",
    "इ": "i",
    "ई": "ee",
    "उ": "u",
    "ऊ": "oo",
    "ऋ": "ri",
    "ए": "e",
    "ऐ": "ai",
    "ओ": "o",
    "औ": "au",
    "ऑ": "o",
    "ऍ": "e",
    "ऎ": "e",
    "ऒ": "o",
    "ॠ": "ri",
    "ऌ": "li",
}
_MATRAS = {
    "ा": "aa",
    "ि": "i",
    "ी": "ee",
    "ु": "u",
    "ू": "oo",
    "ृ": "ri",
    "े": "e",
    "ै": "ai",
    "ो": "o",
    "ौ": "au",
    "ॅ": "e",
    "ॉ": "o",
    "ॆ": "e",
    "ॊ": "o",
    "ॄ": "ri",
    "ॢ": "li",
}
_CONS = {
    "क": "k",
    "ख": "kh",
    "ग": "g",
    "घ": "gh",
    "ङ": "n",
    "च": "ch",
    "छ": "chh",
    "ज": "j",
    "झ": "jh",
    "ञ": "n",
    "ट": "t",
    "ठ": "th",
    "ड": "d",
    "ढ": "dh",
    "ण": "n",
    "त": "t",
    "थ": "th",
    "द": "d",
    "ध": "dh",
    "न": "n",
    "ऩ": "n",
    "प": "p",
    "फ": "ph",
    "ब": "b",
    "भ": "bh",
    "म": "m",
    "य": "y",
    "र": "r",
    "ऱ": "r",
    "ल": "l",
    "ळ": "l",
    "ऴ": "l",
    "व": "v",
    "श": "sh",
    "ष": "sh",
    "स": "s",
    "ह": "h",
    "क़": "q",
    "ख़": "kh",
    "ग़": "g",
    "ज़": "z",
    "ड़": "r",
    "ढ़": "rh",
    "फ़": "f",
    "य़": "y",
}
_NUKTA_FORMS = {"क": "क़", "ख": "ख़", "ग": "ग़", "ज": "ज़", "ड": "ड़", "ढ": "ढ़", "फ": "फ़", "य": "य़"}
VIRAMA, NUKTA = "्", "़"


def romanize(text: str) -> str:
    """Rough Hindi-style romanisation of Devanagari (other Indic scripts folded first). Latin passes through."""
    s = unicodedata.normalize("NFC", to_devanagari(text))
    s = s.replace("ज्ञ", "\x01")  # gy
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if ch == "\x01":
            cons = "gy"
            i += 1
        elif ch in _CONS:
            if i + 1 < n and s[i + 1] == NUKTA:
                ch = _NUKTA_FORMS.get(ch, ch)
                i += 1
            cons = _CONS[ch]
            i += 1
        else:
            if ch in _VOWELS:
                out.append(_VOWELS[ch])
            elif ch in ("ं", "ँ"):
                nxt = s[i + 1] if i + 1 < n else ""
                out.append("m" if nxt in ("प", "फ", "ब", "भ", "म") else "n")
            elif ch == "ः":
                out.append("h")
            elif ch in _MATRAS:
                out.append(_MATRAS[ch])
            elif "०" <= ch <= "९":
                out.append(str(ord(ch) - ord("०")))
            elif ch in ("।", "॥"):
                out.append(".")
            elif ch in (VIRAMA, NUKTA, "‌", "‍") or "ऀ" <= ch <= "ॿ":
                pass
            else:
                out.append(ch)
            i += 1
            continue
        # consonant: what vowel follows?
        out.append(cons)
        nxt = s[i] if i < n else ""
        if nxt == VIRAMA:
            i += 1
        elif nxt in _MATRAS:
            out.append(_MATRAS[nxt])
            i += 1
        else:
            out.append("\x02")  # inherent schwa, resolved below
    r = "".join(out)
    # schwa deletion: drop word-final inherent 'a'; keep it elsewhere
    r = re.sub(r"\x02(?=$|[^a-z\x02])", "", r)
    return r.replace("\x02", "a")


_STOP = {
    "chapter",
    "chap",
    "ch",
    "lesson",
    "unit",
    "paath",
    "path",
    "paat",
    "adhyay",
    "adhyaay",
    "adhyaya",
    "prakaran",
    "the",
    "a",
    "an",
    "of",
    "and",
    "about",
    "on",
    "wala",
    "vala",
    "waala",
    "vaala",
    "wali",
    "vali",
    "wale",
    "vale",
    "ka",
    "ki",
    "ke",
    "ko",
    "mein",
    "me",
    "hai",
    "please",
    "mujhe",
    "padhna",
    "evam",
    "evan",
    "aur",
    "tatha",
    "mattu",
    "ane",
    "part",
    "bhag",
    "number",
    "no",
    "new",
    "jo",
    "that",
    "one",
    "is",
    "abhyas",
}


def key(text: str) -> list[str]:
    """Loose phonetic tokens for comparison."""
    s = romanize(text).lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    toks = []
    for t in s.split():
        if t in _STOP or t.isdigit():
            continue
        t = (
            t.replace("aa", "a")
            .replace("ee", "i")
            .replace("ii", "i")
            .replace("oo", "u")
            .replace("uu", "u")
            .replace("w", "v")
            .replace("ph", "f")
            .replace("z", "j")
            .replace("q", "k")
            .replace("x", "ks")
            .replace("ck", "k")
            .replace("sh", "s")
            .replace("chh", "c")
            .replace("ch", "c")
        )
        t = re.sub(r"c(?![a-z])", "k", t)
        t = re.sub(r"([kgtdbpjc])h", r"\1", t)  # drop aspiration
        t = re.sub(r"(.)\1+", r"\1", t)  # doubled letters
        t = t.replace("y", "i") if len(t) > 3 and t.endswith("y") else t
        if len(t) > 3 and t.endswith("a"):
            t = t[:-1]
        if t and t not in _STOP:
            toks.append(t)
    return toks


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def title_score(query: str, title: str) -> float:
    q, t = key(query), key(title)
    if not q or not t:
        return 0.0
    seq = _ratio(" ".join(q), " ".join(t))
    cov = sum(max(_ratio(a, b) for b in t) for a in q) / len(
        q
    )  # how much of the query is in the title
    back = sum(max(_ratio(b, a) for a in q) for b in t) / len(
        t
    )  # how much of the title is in the query
    return round(max(seq, 0.6 * cov + 0.25 * back + 0.15 * seq), 3)


# ----------------------------------------------------------------------------- chapter numbers
_NUM_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
    "eleventh": 11,
    "twelfth": 12,
    "thirteenth": 13,
    "fourteenth": 14,
    "fifteenth": 15,
    "ek": 1,
    "do": 2,
    "teen": 3,
    "tin": 3,
    "char": 4,
    "chaar": 4,
    "panch": 5,
    "paanch": 5,
    "pach": 5,
    "chhah": 6,
    "chhe": 6,
    "che": 6,
    "chah": 6,
    "saat": 7,
    "sat": 7,
    "aath": 8,
    "ath": 8,
    "nau": 9,
    "das": 10,
    "gyarah": 11,
    "gyaarah": 11,
    "barah": 12,
    "baarah": 12,
    "terah": 13,
    "chaudah": 14,
    "pandrah": 15,
    "solah": 16,
    "satrah": 17,
    "atharah": 18,
    "unnis": 19,
    "bees": 20,
    "bis": 20,
    "pehla": 1,
    "pahla": 1,
    "pehala": 1,
    "pahala": 1,
    "doosra": 2,
    "dusra": 2,
    "doosara": 2,
    "dusara": 2,
    "teesra": 3,
    "tisra": 3,
    "teesara": 3,
    "tisara": 3,
    "chautha": 4,
    "chotha": 4,
    "paanchva": 5,
    "panchva": 5,
    "paanchvan": 5,
    "panchvan": 5,
    "panchvam": 5,
    "chhatha": 6,
    "chhata": 6,
    "chhatva": 6,
    "saatva": 7,
    "satvan": 7,
    "saatvan": 7,
    "aathva": 8,
    "athvan": 8,
    "aathvan": 8,
    "nauva": 9,
    "nauvan": 9,
    "dasva": 10,
    "dasvan": 10,
}
_CUES = r"(chapter|chap|ch|lesson|unit|paath|path|adhyay|adhyaay|adhyaya|prakaran|prakran|number|no|अध्याय|पाठ|प्रकरण|પ્રકરણ|ಅಧ್ಯಾಯ|ಪಾಠ|ಘಟಕ)"


def parse_number(query: str) -> int | None:
    """'chapter 5' / 'पाठ ५' / 'paanchva adhyay' / 'fifth chapter' / '5' -> 5. None when no number is meant."""
    s = to_devanagari(query.strip())
    s = re.sub(r"[०-९]", lambda m: str(ord(m.group()) - ord("०")), s)
    low = s.lower()
    has_cue = re.search(_CUES, low) is not None
    rom = romanize(low).lower()
    words = re.findall(r"[a-z]+|\d+", rom)
    # drop numbers that belong to a class ("class 10", "kaksha 10", "dasvi")
    cleaned: list[str] = []
    skip = False
    for w in words:
        if skip and (w.isdigit() or w in _NUM_WORDS):
            skip = False
            continue
        skip = w in ("class", "kaksha", "kaksa", "std", "standard", "grade")
        cleaned.append(w)
    words = cleaned

    def val(w: str) -> int | None:
        return int(w) if w.isdigit() else _NUM_WORDS.get(w)

    content = [w for w in words if w not in _STOP and not re.fullmatch(_CUES, w)]
    if not any(val(w) for w in words):
        return None
    cue_idx = [i for i, w in enumerate(words) if re.fullmatch(_CUES, w)]
    for ci in cue_idx:  # number right after the cue, then right before it ("teesra chapter")
        for j in (ci + 1, ci + 2, ci - 1):
            if 0 <= j < len(words) and val(words[j]):
                return val(words[j])
    nums = [val(w) for w in words if val(w)]
    if has_cue or len(content) <= 1:
        return nums[0]
    return None


def leading_number(title: str) -> int | None:
    """'5- Life processes' / '1.  પાક ઉત્પાદન' / 'Chapter 6- ...' / 'प्रकरण 3 ...' -> number."""
    s = to_devanagari(title)
    s = re.sub(r"[०-९]", lambda m: str(ord(m.group()) - ord("०")), s)
    m = re.match(
        r"\s*(?:chapter|ch\.?|lesson|unit|पाठ|अध्याय|प्रकरण|प्रकरण-)?\s*[-:]?\s*(\d{1,2})\s*[-.:)\s]",
        s,
        re.IGNORECASE,
    )
    return int(m.group(1)) if m else None


def strip_number(title: str) -> str:
    """'5- Life processes' -> 'Life processes'; '(NEW) अध्याय 3 ...' -> '...'."""
    s = re.sub(
        r"^\s*(?:\(new\)\s*)?(?:chapter|ch\.?|lesson|unit|पाठ|अध्याय|પ્રકરણ)?\s*[-:]?\s*[\d०-९૦-૯೦-೯]{1,2}\s*[-.:)]*\s*",
        "",
        title,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", s).strip() or title.strip()


# ----------------------------------------------------------------------------- subjects and mediums
SUBJECTS: dict[str, tuple] = {
    "social_science": (
        "social science",
        "social studies",
        "sst",
        "samajik vigyan",
        "samajik vigyaan",
        "samaj vigyan",
        "सामाजिक विज्ञान",
        "ಸಮಾಜ ವಿಜ್ಞಾನ",
        "સામાજિક વિજ્ઞાન",
        "exploring society",
        "samajik adhyayan",
    ),
    "science": (
        "science",
        "sci",
        "vigyan",
        "vigyaan",
        "विज्ञान",
        "ವಿಜ್ಞಾನ",
        "વિજ્ઞાન",
        "curiosity",
        "general science",
    ),
    "maths": (
        "maths",
        "math",
        "mathematics",
        "ganit",
        "ganith",
        "ganita",
        "गणित",
        "ಗಣಿತ",
        "ગણિત",
        "riyazi",
        "ganita prakash",
    ),
    "physics": ("physics", "bhautiki", "भौतिकी", "bhautik vigyan", "भौतिक विज्ञान"),
    "chemistry": ("chemistry", "rasayan", "rasayan vigyan", "रसायन", "रसायन विज्ञान"),
    "biology": ("biology", "jeev vigyan", "jiv vigyan", "जीव विज्ञान"),
    "history": ("history", "itihas", "इतिहास"),
    "geography": ("geography", "bhugol", "भूगोल"),
    "political_science": (
        "political science",
        "civics",
        "rajniti vigyan",
        "राजनीति विज्ञान",
        "nagrik shastra",
        "democratic politics",
    ),
    "economics": ("economics", "arthshastra", "अर्थशास्त्र"),
    "evs": (
        "evs",
        "environmental studies",
        "environment studies",
        "paryavaran adhyayan",
        "the world around us",
        "पर्यावरण अध्ययन",
        "parisar adhyayan",
    ),
    "english": ("english", "angrezi", "angreji", "अंग्रेज़ी", "अंग्रेजी"),
    "hindi": ("hindi", "हिंदी", "हिन्दी"),
    "sanskrit": ("sanskrit", "संस्कृत"),
}
SOCIAL_PARTS = {"history", "geography", "political_science", "economics"}

MEDIUMS: dict[str, tuple] = {
    "English": ("english", "angrezi", "angreji", "अंग्रेज़ी", "अंग्रेजी", "english medium"),
    "Hindi": ("hindi", "हिंदी", "हिन्दी", "hindi medium"),
    "Kannada": ("kannada", "ಕನ್ನಡ"),
    "Gujarati": ("gujarati", "ગુજરાતી"),
    "Urdu": ("urdu", "उर्दू"),
    "Marathi": ("marathi", "मराठी"),
    "Tamil": ("tamil", "தமிழ்"),
    "Telugu": ("telugu", "తెలుగు"),
    "Bengali": ("bengali", "bangla", "বাংলা"),
    "Odia": ("odia", "oriya", "ଓଡ଼ିଆ"),
    "Punjabi": ("punjabi", "ਪੰਜਾਬੀ"),
    "Assamese": ("assamese", "অসমীয়া"),
    "Malayalam": ("malayalam", "മലയാളം"),
    "Sanskrit": ("sanskrit", "संस्कृत"),
}


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s.lower())).strip()


def subject_key(text: str) -> str | None:
    """Canonical subject for spoken input or a DIKSHA subject value ('Science Part 1' -> science)."""
    t = _clean(text)
    best, best_len = None, 0
    for k, aliases in SUBJECTS.items():
        for a in aliases:
            a2 = _clean(a)
            if a2 and re.search(rf"(^|\s){re.escape(a2)}(\s|$)", t) and len(a2) > best_len:
                best, best_len = k, len(a2)
    if best:
        return best
    # phonetic fallback for romanised speech ("vigyaan", "ganitt")
    scores = [(max(title_score(text, a) for a in aliases), k) for k, aliases in SUBJECTS.items()]
    s, k = max(scores)
    return k if s >= 0.85 else None


def medium_name(text: str) -> str | None:
    t = _clean(text)
    for name, aliases in MEDIUMS.items():
        if t == name.lower() or any(_clean(a) == t or _clean(a) in t.split() for a in aliases):
            return name
    for name, aliases in MEDIUMS.items():
        if any(_clean(a) in t for a in aliases):
            return name
    return None


def class_number(text: str | int) -> int | None:
    if isinstance(text, int):
        return text if 1 <= text <= 12 else None
    s = to_devanagari(str(text))
    s = re.sub(r"[०-९]", lambda m: str(ord(m.group()) - ord("०")), s)
    m = re.search(r"\d{1,2}", s)
    if m:
        n = int(m.group())
        return n if 1 <= n <= 12 else None
    roman = {
        "i": 1,
        "ii": 2,
        "iii": 3,
        "iv": 4,
        "v": 5,
        "vi": 6,
        "vii": 7,
        "viii": 8,
        "ix": 9,
        "x": 10,
        "xi": 11,
        "xii": 12,
    }
    for w in _clean(s).split():
        if w in roman:
            return roman[w]
    n = parse_number(s + " chapter")
    return n if n and 1 <= n <= 12 else None
