"""Explainable 0-100 quality score for extracted chapter text, plus conservative Indic repairs.

Ported from data layer v0 (quality.py) and extended. Every number in the score is reported, so a
"coming soon" label can always be explained.

Why it exists: NCERT Hindi PDFs (InDesign, Kokila CID fonts) extract with broken clusters, and many broken
strings are still well-formed Unicode. Seen on jhsc105 (Class 10 Hindi Science ch 5), 28 Nov 2026:
  PyMuPDF get_text   half-forms lose the halant (क्या -> कया, अन्य -> अनय), त्त loses a त (कुत्ते -> कुत्े),
                     matras doubled (में -> मेें, ऊर्जा -> ऊर्जाा)
  pdftotext          stray spaces before signs (कै से) that the repairs below remove
pdftext.py (our ActualText-aware decoder) avoids both; this score is how we know.

Devanagari (and other Brahmic scripts, folded onto the Devanagari layout):
  structure_ok   share of words with no defect. Defects: a dependent vowel sign / halant / nukta at word start,
                 two vowel signs in a row, halant then a sign, a word that is not a valid akshara sequence
                 (syllable regex), and a halant right before a space (a conjunct split by a space).
  vocabulary     Hindi only: share of words in a list of ~170 very common Hindi words. Clean NCERT prose is
                 ~0.45-0.52; VOCAB_REF = 0.30.
  conjunct       Hindi only: hits on common words WITH a conjunct (क्या, अन्य, द्वारा ...) per hit on common words
                 without one (है, में, के ...). Lost half-forms show up here first. Clean text ~0.074; CONJ_REF = 0.06.
  bad chars      U+FFFD, control characters, private-use glyphs and "(cid:N)" per 1,000 characters.

  score = 100 * structure_ok * min(1, vocab / VOCAB_REF) * sqrt(min(1, conjunct / CONJ_REF)) - 2 * bad_per_1k

Latin script (English):
  dictionary_like  share of words (2+ letters) that are common English words or have an English word shape
                   (a vowel, no letter tripled, normal casing, no 6-consonant runs, length <= 20)
  vocabulary       share of words in a list of ~150 common English words; clean prose ~0.35-0.45; EN_VOCAB_REF 0.20
  letter_spacing   share of single-letter tokens ("T h e" extraction); above 10% it costs points

  score = 100 * dictionary_like * min(1, vocab / EN_VOCAB_REF) * (1 - max(0, single_letter_share - 0.10))
          - 2 * bad_per_1k

Other scripts (Urdu/Arabic and anything unknown): share of tokens without bad characters, minus the bad-char
penalty; the report says the language checks were not applied.

Text under 200 characters scores 0 (empty or scanned page). Verdict: >= 95 good, >= 85 usable, else poor.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

VOCAB_REF = 0.30
CONJ_REF = 0.06
EN_VOCAB_REF = 0.20
MIN_CHARS = 200

BLOCKS = {
    "devanagari": 0x0900,
    "bengali": 0x0980,
    "gurmukhi": 0x0A00,
    "gujarati": 0x0A80,
    "oriya": 0x0B00,
    "tamil": 0x0B80,
    "telugu": 0x0C00,
    "kannada": 0x0C80,
    "malayalam": 0x0D00,
}


def _cls(offsets: list[tuple[int, int]]) -> str:
    parts = []
    for base in BLOCKS.values():
        for a, b in offsets:
            parts.append(f"\\u{base + a:04X}-\\u{base + b:04X}" if a != b else f"\\u{base + a:04X}")
    return "[" + "".join(parts) + "]"


# Offsets within a block (Devanagari values shown)
SIGN = _cls(
    [(0x00, 0x03), (0x3A, 0x3C), (0x3E, 0x4F), (0x55, 0x57), (0x62, 0x63)]
)  # dependent signs
MATRA = _cls([(0x3A, 0x3B), (0x3E, 0x4C), (0x4E, 0x4F), (0x55, 0x57), (0x62, 0x63)])
MOD = _cls([(0x00, 0x03)])  # candrabindu/anusvara/visarga
CONS = _cls([(0x15, 0x39), (0x58, 0x5F), (0x78, 0x7F)])
VOWEL = _cls([(0x04, 0x14), (0x60, 0x61), (0x72, 0x77)])
INDIC = _cls(
    [(0x00, 0x63), (0x66, 0x6F), (0x71, 0x7F)]
)  # letters/signs/digits; not danda (0x64-65) or 0x70
VIRAMA = _cls([(0x4D, 0x4D)])
NUKTA = _cls([(0x3C, 0x3C)])
UMATRA = _cls([(0x41, 0x42)])  # u, uu (below-base; the ones that drift)
ZW = "‌‍"

# Devanagari-folded classes for the structural checks
_C, _N, _H = r"[क-हक़-य़ॸ-ॿ]", "़", "्"
_M = r"[ऺऻा-ौॎॏॕ-ॗॢॣ]"
_D = r"[ऀ-ः]"
_V = r"[ऄ-औॠॡॲ-ॷ]"
_AKSHARA = rf"(?:{_C}{_N}?{_H})*{_C}{_N}?(?:{_H}|{_M}{_D}?{_D}?|{_D}{_D}?)?"
_WORD_OK = re.compile(rf"^(?:{_AKSHARA}|{_V}{_D}?{_D}?|ऽ|ॐ|[०-९])+$")
_CHECKS = {
    "sign_at_word_start": re.compile(rf"^(?:{_M}|{_D}|{_H}|{_N})"),
    "two_vowel_signs": re.compile(rf"{_M}{_M}"),
    "virama_then_sign": re.compile(rf"{_H}(?:{_M}|{_D}|{_H})"),
    "modifier_then_vowel_sign": re.compile(rf"{_D}{_M}"),
    "nukta_misplaced": re.compile(rf"(?:^|[^क-ह]){_N}"),
    "vowel_sign_after_vowel": re.compile(rf"{_V}{_M}"),
}

FREQ_HI = {
    "है",
    "हैं",
    "में",
    "की",
    "के",
    "का",
    "को",
    "से",
    "और",
    "कि",
    "यह",
    "वह",
    "ये",
    "वे",
    "भी",
    "तो",
    "पर",
    "एक",
    "इस",
    "उस",
    "इन",
    "उन",
    "था",
    "थी",
    "थे",
    "होता",
    "होती",
    "होते",
    "हो",
    "होगा",
    "होगी",
    "जाता",
    "जाती",
    "जाते",
    "जा",
    "किया",
    "किए",
    "गई",
    "गया",
    "गए",
    "करते",
    "करता",
    "करती",
    "करें",
    "करना",
    "कर",
    "कहते",
    "सकते",
    "सकता",
    "सकती",
    "लिए",
    "द्वारा",
    "तथा",
    "एवं",
    "अथवा",
    "या",
    "नहीं",
    "क्या",
    "कैसे",
    "क्यों",
    "कब",
    "कहाँ",
    "जब",
    "तब",
    "यदि",
    "अगर",
    "लेकिन",
    "परंतु",
    "किंतु",
    "क्योंकि",
    "इसलिए",
    "अतः",
    "जो",
    "जिस",
    "जिसे",
    "जिन",
    "जिनमें",
    "जिससे",
    "उसके",
    "उनके",
    "इसके",
    "इनके",
    "इसकी",
    "उसकी",
    "उनकी",
    "हमारे",
    "हमारी",
    "हम",
    "आप",
    "अपने",
    "अपनी",
    "अपना",
    "सभी",
    "कुछ",
    "कई",
    "अधिक",
    "बहुत",
    "सबसे",
    "अन्य",
    "प्रकार",
    "रूप",
    "समय",
    "साथ",
    "बाद",
    "पहले",
    "बीच",
    "ओर",
    "तरह",
    "बारे",
    "आदि",
    "उदाहरण",
    "चित्र",
    "क्रियाकलाप",
    "प्रश्न",
    "अध्याय",
    "भाग",
    "कीजिए",
    "दीजिए",
    "लिखिए",
    "बताइए",
    "देखिए",
    "समझ",
    "प्राप्त",
    "उपयोग",
    "कारण",
    "कार्य",
    "प्रक्रिया",
    "स्थिति",
    "विभिन्न",
    "महत्वपूर्ण",
    "आवश्यक",
    "सामान्य",
    "संख्या",
    "दो",
    "तीन",
    "चार",
    "पाँच",
    "वाले",
    "वाली",
    "वाला",
    "दिया",
    "दिखाई",
    "देते",
    "देता",
    "देती",
    "लेते",
    "लेता",
    "होने",
    "करने",
    "रहे",
    "रहा",
    "रही",
    "होना",
    "अब",
    "फिर",
    "केवल",
    "ही",
    "न",
    "जैसे",
    "इसे",
    "उसे",
    "उन्हें",
    "इन्हें",
    "हमें",
    "किसी",
    "जिसमें",
    "इसमें",
    "उसमें",
    "इनमें",
    "उनमें",
    "प्रत्येक",
    "दूसरे",
    "दूसरी",
    "पूर्व",
    "अर्थात",
    "जहाँ",
    "वहाँ",
    "यहाँ",
    "सकें",
    "चाहिए",
    "कहा",
    "जाने",
    "लगता",
    "लगती",
    "ऐसे",
    "ऐसी",
    "ऐसा",
    "कम",
    "सही",
}
FREQ_CONJ = {w for w in FREQ_HI if "्" in w}  # क्या अन्य द्वारा क्योंकि प्रकार ...
FREQ_SIMPLE = FREQ_HI - FREQ_CONJ

FREQ_EN = {
    "the",
    "of",
    "and",
    "to",
    "a",
    "in",
    "is",
    "it",
    "that",
    "for",
    "as",
    "on",
    "with",
    "by",
    "are",
    "this",
    "be",
    "from",
    "or",
    "an",
    "which",
    "at",
    "was",
    "were",
    "can",
    "have",
    "has",
    "not",
    "these",
    "their",
    "they",
    "its",
    "we",
    "you",
    "your",
    "our",
    "all",
    "also",
    "more",
    "one",
    "two",
    "when",
    "what",
    "how",
    "why",
    "where",
    "there",
    "than",
    "then",
    "so",
    "if",
    "but",
    "some",
    "other",
    "such",
    "into",
    "about",
    "each",
    "many",
    "most",
    "only",
    "may",
    "will",
    "would",
    "should",
    "could",
    "do",
    "does",
    "did",
    "been",
    "being",
    "use",
    "used",
    "using",
    "called",
    "known",
    "shown",
    "given",
    "found",
    "same",
    "different",
    "water",
    "body",
    "plants",
    "plant",
    "food",
    "energy",
    "figure",
    "activity",
    "chapter",
    "example",
    "process",
    "form",
    "part",
    "like",
    "between",
    "through",
    "during",
    "make",
    "made",
    "very",
    "much",
    "any",
    "both",
    "because",
    "new",
    "first",
    "second",
    "up",
    "out",
    "over",
    "under",
    "them",
    "he",
    "she",
    "his",
    "her",
    "who",
    "whom",
    "while",
    "here",
    "now",
    "see",
    "fig",
    "let",
    "us",
}

_TOKEN = re.compile(rf"(?:{INDIC}|[{ZW}])+")
_LATIN_WORD = re.compile(r"[A-Za-z]+(?:['’-][A-Za-z]+)*")
_EN_SHAPE_BAD = re.compile(r"([A-Za-z])\1\1|[bcdfghjklmnpqrstvwxz]{6,}", re.IGNORECASE)
_VOWEL_EN = re.compile(r"[aeiouy]", re.IGNORECASE)


def fold(text: str) -> str:
    out = []
    for ch in text:
        o = ord(ch)
        if 0x0980 <= o < 0x0D80:
            out.append(chr(0x0900 + (o - 0x0980) % 0x80))
        else:
            out.append(ch)
    return "".join(out)


def script_counts(text: str) -> Counter:
    c: Counter = Counter()
    for ch in text:
        o = ord(ch)
        if 0x0900 <= o < 0x0D80:
            c[next(k for k, b in BLOCKS.items() if b <= o < b + 0x80)] += 1
        elif 0x0600 <= o < 0x0700 or 0xFB50 <= o < 0xFF00:
            c["arabic"] += 1
        elif ch.isascii() and ch.isalpha():
            c["latin"] += 1
    return c


def dominant_script(text: str) -> str:
    c = script_counts(text)
    return c.most_common(1)[0][0] if c else "none"


def bad_chars(text: str) -> dict:
    fffd = text.count("�")
    ctrl = sum(1 for ch in text if unicodedata.category(ch) == "Cc" and ch not in "\n\t\r\f")
    pua = sum(1 for ch in text if 0xE000 <= ord(ch) <= 0xF8FF)
    cid = len(re.findall(r"\(cid:\d+\)", text))
    n = max(len(text), 1)
    return {
        "fffd": fffd,
        "control": ctrl,
        "pua": pua,
        "cid": cid,
        "per_1k": round(1000 * (fffd + ctrl + pua + cid) / n, 3),
    }


def _strip_zw(t: str) -> str:
    return t.replace("‌", "").replace("‍", "")


def indic_tokens(text: str) -> list[str]:
    return [t for t in (_strip_zw(m.group()) for m in _TOKEN.finditer(text)) if t]


def verdict_for(score: float) -> str:
    return "good" if score >= 95 else "usable" if score >= 85 else "poor"


def _score_indic(text: str, script: str, hint: str | None, res: dict) -> float:
    toks = [fold(t) for t in indic_tokens(text)]
    n = len(toks)
    cat: Counter = Counter()
    bad_examples: list[str] = []
    bad = 0
    for t in toks:
        hits = [k for k, rx in _CHECKS.items() if rx.search(t)]
        if not hits and not _WORD_OK.match(t):
            hits = ["not_valid_syllables"]
        if hits:
            bad += 1
            cat.update(hits)
            if len(bad_examples) < 12:
                bad_examples.append(t)
    halant_space = len(re.findall(rf"{VIRAMA}[ \t\n]+(?={INDIC})", text))
    if halant_space:
        cat["halant_before_space"] += halant_space
        bad += halant_space
    structure_ok = max(0.0, 1 - bad / n) if n else 0.0
    res.update(
        words=n,
        bad_words=bad,
        structure_ok=round(structure_ok, 4),
        checks=dict(cat),
        bad_examples=bad_examples,
    )
    hindi = script == "devanagari" and hint in (None, "hi")
    vf = 1.0
    if hindi and n:
        cov = sum(1 for t in toks if t in FREQ_HI) / n
        simple = sum(1 for t in toks if t in FREQ_SIMPLE)
        conj = sum(1 for t in toks if t in FREQ_CONJ)
        ratio = conj / simple if simple else 0.0
        res["vocab_coverage"] = round(cov, 4)
        res["conjunct_word_ratio"] = round(ratio, 4)
        vf = min(1.0, cov / VOCAB_REF) * min(1.0, ratio / CONJ_REF) ** 0.5
        res["checks_applied"] = "structure + Hindi vocabulary + conjunct ratio"
    else:
        res["checks_applied"] = (
            f"structure only (no vocabulary list for {script}/{hint or 'unknown'})"
        )
    res["language_factor"] = round(vf, 4)
    return 100 * structure_ok * vf


def _score_latin(text: str, res: dict) -> float:
    words = _LATIN_WORD.findall(text)
    multi = [w for w in words if len(w) >= 2]
    singles = [w for w in words if len(w) == 1 and w not in ("a", "A", "I")]
    n = len(multi)
    if not n:
        res.update(words=0, dictionary_like=0.0, checks_applied="latin word shapes")
        return 0.0

    def ok(w: str) -> bool:
        lw = w.lower()
        if lw in FREQ_EN:
            return True
        if len(w) > 20 or _EN_SHAPE_BAD.search(w) or not _VOWEL_EN.search(w):
            return w.isupper() and len(w) <= 6  # acronyms: DNA, ATP, CBSE
        core = w.replace("'", "").replace("’", "").replace("-", "")
        return core.islower() or core.isupper() or (core[0].isupper() and core[1:].islower())

    bad_list = [w for w in multi if not ok(w)]
    dict_like = 1 - len(bad_list) / n
    cov = sum(1 for w in multi if w.lower() in FREQ_EN) / n
    single_share = len(singles) / max(len(words), 1)
    vf = min(1.0, cov / EN_VOCAB_REF)
    spacing = 1 - max(0.0, single_share - 0.10)
    res.update(
        words=n,
        dictionary_like=round(dict_like, 4),
        vocab_coverage=round(cov, 4),
        single_letter_share=round(single_share, 4),
        bad_examples=bad_list[:12],
        language_factor=round(vf * spacing, 4),
        checks_applied="English word shapes + common-word coverage",
    )
    return 100 * dict_like * vf * spacing


def _score_other(text: str, script: str, res: dict) -> float:
    toks = re.findall(r"\S+", text)
    n = len(toks)
    if not n:
        return 0.0
    garbage = sum(
        1 for w in toks if "�" in w or "(cid:" in w or any(0xE000 <= ord(c) <= 0xF8FF for c in w)
    )
    res.update(
        words=n,
        garbage_words=garbage,
        structure_ok=round(1 - garbage / n, 4),
        checks_applied=f"bad characters only (no checks for {script})",
    )
    return 100 * (1 - garbage / n)


def score_text(text: str, language_hint: str | None = None) -> dict:
    """Quality report for one text. language_hint 'hi' turns on the Hindi vocabulary checks; 'en' the English ones."""
    script = dominant_script(text)
    bc = bad_chars(text)
    res: dict = {"script": script, "chars": len(text), "bad_chars": bc}
    if len(text.strip()) < MIN_CHARS:
        res.update(score=0.0, verdict="empty-or-scanned", checks_applied="too little text")
        return res
    if script in BLOCKS:
        base = _score_indic(text, script, language_hint, res)
    elif script == "latin":
        base = _score_latin(text, res)
    else:
        base = _score_other(text, script, res)
    score = max(0.0, min(100.0, base - 2 * bc["per_1k"]))
    res["score"] = round(score, 1)
    res["verdict"] = verdict_for(score)
    return res


def explain(report: dict) -> str:
    """One line a teammate can read: why this chapter scored what it did."""
    parts = [f"{report.get('score')} ({report.get('verdict')}), script={report.get('script')}"]
    for k in (
        "structure_ok",
        "dictionary_like",
        "vocab_coverage",
        "conjunct_word_ratio",
        "single_letter_share",
    ):
        if k in report:
            parts.append(f"{k}={report[k]}")
    if report.get("bad_chars", {}).get("per_1k"):
        parts.append(f"bad_chars_per_1k={report['bad_chars']['per_1k']}")
    if report.get("checks"):
        top = sorted(report["checks"].items(), key=lambda kv: -kv[1])[:3]
        parts.append("defects=" + ",".join(f"{k}:{v}" for k, v in top))
    return "; ".join(parts)


# ----------------------------------------------------------------------------- repairs
_RX_ZW_VIRAMA = re.compile(rf"({VIRAMA})[{ZW}]+")
_RX_ZW_OTHER = re.compile(rf"(?<={INDIC})[{ZW}]+|[{ZW}]+(?={INDIC})")
_RX_SPACE_SIGN = re.compile(rf"(?<={INDIC})(?:[ \t]+\n?|[ \t]*\n)[ \t]*(?={SIGN})")
_RX_DUP_MATRA = re.compile(rf"({MATRA})\1+")  # मेें -> में, ऊर्जाा -> ऊर्जा
_RX_U_AFTER_VOWEL = re.compile(rf"({CONS}{NUKTA}?)({VOWEL}|{MATRA})({UMATRA})")
_CLUSTER = rf"(?:{CONS}{NUKTA}?{VIRAMA})*{CONS}{NUKTA}?"
_RX_U_BEFORE_MATRA = re.compile(rf"({CONS}{NUKTA}?)({MOD}?)({_CLUSTER})({UMATRA})({MATRA})")
_RX_MOD_UMATRA = re.compile(rf"({MOD})({UMATRA})")  # मँुह -> मुँह
_RX_MOD_BEFORE_MATRA = re.compile(
    rf"({CONS}{NUKTA}?|{VOWEL}|{MATRA})({_CLUSTER})({MOD})({MATRA})"
)  # खडंित -> खंडित
_RX_MOD_IN_CLUSTER = re.compile(rf"({CONS}{NUKTA}?)({MOD})({VIRAMA})")  # सशं्लेषण -> संश्लेषण
_VOWEL_COMPOSE = {  # legacy two-part spellings -> single code points (encoding variants, not breakage)
    "अॉ": "ऑ",
    "अो": "ओ",
    "अौ": "औ",
    "अा": "आ",
    "एे": "ऐ",
    "अॅ": "ॲ",
    "आे": "ओ",
    "आै": "औ",
    "ांे": "ों",
    "ांै": "ौं",
    "ाें": "ों",
    "ाैं": "ौं",
    "ाे": "ो",
    "ाै": "ौ",
}


def repair_indic(text: str, use_lexicon: bool = True) -> tuple[str, dict]:
    """Simple, conservative repairs for the known extraction faults. Returns (text, counts)."""
    counts: Counter = Counter()

    def sub(rx, repl, s, key):
        new, n = rx.subn(repl, s)
        counts[key] += n
        return new

    s = unicodedata.normalize("NFC", text)
    s = sub(_RX_ZW_VIRAMA, r"\1", s, "zwj_after_virama_removed")
    s = sub(_RX_ZW_OTHER, "", s, "zwj_removed")
    s = sub(_RX_SPACE_SIGN, "", s, "space_before_sign_removed")
    for a, b in _VOWEL_COMPOSE.items():
        counts["vowel_composed"] += s.count(a)
        s = s.replace(a, b)
    s = sub(_RX_DUP_MATRA, r"\1", s, "duplicate_vowel_sign_removed")
    for _ in range(3):
        s2 = _RX_U_AFTER_VOWEL.sub(r"\1\3\2", s)
        if s2 == s:
            break
        counts["u_matra_moved_back"] += sum(1 for _ in _RX_U_AFTER_VOWEL.finditer(s))
        s = s2
    s = sub(_RX_MOD_UMATRA, r"\2\1", s, "modifier_umatra_swapped")
    s = sub(_RX_U_BEFORE_MATRA, r"\1\4\2\3\5", s, "u_matra_moved_before_cluster")
    s = sub(_RX_MOD_BEFORE_MATRA, r"\1\3\2\4", s, "modifier_moved_before_cluster")
    s = sub(_RX_MOD_IN_CLUSTER, r"\2\1\3", s, "modifier_moved_out_of_cluster")
    if use_lexicon and dominant_script(s) == "devanagari":
        s, c2 = _lexicon_pass(s)
        counts.update(c2)
    return s, {k: v for k, v in counts.items() if v}


_CONS_D = {chr(c) for c in range(0x0915, 0x093A)} | {chr(c) for c in range(0x0958, 0x0960)}
_TOKSPLIT = re.compile(r"([ऀ-ॿ]+)")


def _lexicon_pass(s: str) -> tuple[str, Counter]:
    """Join split words and move a drifted u-matra back, only when the result is a known word.

    Known = the common-word list, or a word that occurs at least twice in this same document.
    """
    counts: Counter = Counter()
    words = re.findall(r"[ऀ-ॿ]+", s)
    freq = Counter(words)
    lex = set(FREQ_HI) | {w for w, c in freq.items() if c >= 2 and _WORD_OK.match(w)}

    def u_shift(w: str) -> list[str]:
        out = []
        for j in range(2, len(w)):
            if w[j] in "ुू" and w[j - 1] in _CONS_D and w[j - 2] in _CONS_D:
                out.append(w[: j - 1] + w[j] + w[j - 1] + w[j + 1 :])
        return out

    parts = _TOKSPLIT.split(s)  # odd indexes are Devanagari runs
    i = 1
    while i < len(parts):
        w = parts[i]
        if not w:
            i += 2
            continue
        nxt = parts[i + 2] if i + 2 < len(parts) else None
        gap = parts[i + 1] if i + 1 < len(parts) else ""
        joinable = bool(nxt) and gap in (" ", "\n")
        if w not in FREQ_HI:
            done = False
            for cand in u_shift(w):
                if joinable and cand + nxt in lex:
                    parts[i], parts[i + 1], parts[i + 2] = cand + nxt, "", ""
                    counts["u_matra_shift_joined"] += 1
                    done = True
                    break
                if cand in lex and freq.get(cand, 0) >= freq.get(w, 0):
                    parts[i] = cand
                    counts["u_matra_shift"] += 1
                    done = True
                    break
            if not done and joinable and (w + nxt) in lex and w[-1] in "ेैोौ" and nxt not in ("।",):
                parts[i], parts[i + 1], parts[i + 2] = w + nxt, "", ""
                counts["split_word_joined"] += 1
        i += 2
    return "".join(parts), counts
