"""Split one extracted chapter into subtopics ("sections") plus the viva-useful items inside them.
Owner: Rushil. Pure Python, no LLM, no network.

Input is what extract.prepare_chapter() returns: cleaned page texts (the real text) and PDF layout lines
(font size and bold per line, only used to find headings). A per-book *profile* says how to split:

  numbered   headings like "5.2.1 Fission" (Science, Economics, Accountancy, most Maths, History)
  font       unnumbered headings found by font size/bold (new NCF Social Science, Geography)
  exercise   no subtopic headings: one unit per "EXERCISE 3.1" block (Maths)
  lesson     language readers: one unit per lesson, or per part when a lesson has titled parts

detect_profile() learns a profile from a few sample chapters of a book; split() applies it to every
chapter of that book and scores the result, so a low score can send the book to review.
"""

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher

from .quality import repair_indic

MODES = ("numbered", "font", "exercise", "lesson")
LITERATURE = {"Hindi", "Sanskrit", "English", "Urdu"}

MIN_CHARS = 400  # smaller sections are merged into their neighbour
MAX_CHARS = 6000  # larger ones are kept but flagged "oversized"
SPLIT_OK = 70.0  # below this split score the chapter shows "coming soon"

_DEVA_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_NUM_HEAD = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){1,3})\.?\s+(\S.{1,100})$")
_NUM_ONLY = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){1,3})\.?\s*$")
_DASH_NUM = re.compile(r"^(\s*\d{1,2}(?:-\d{1,2}){1,3})(?=\s|$)")  # legacy books print 1-3-1
_LETTER = re.compile(r"[A-Za-zऀ-ॿ]")
_NOT_HEAD = re.compile(
    r"^(fig|figure|table|activity|example|exercise|theorem|chart|map|source|box|"
    r"चित्र|सारणी|तालिका|क्रियाकलाप|उदाहरण|प्रश्नावली|प्रमेय|आकृति|मानचित्र|स्रोत)",
    re.IGNORECASE,
)

# Item markers. Each is a line on its own (case-insensitive); the block runs to the next marker,
# heading or the end of the section.
_MARKERS: dict[str, re.Pattern] = {
    "in_text_question": re.compile(
        r"^\s*(q\s*u\s*e\s*s\s*t\s*i\s*o\s*n\s*s?|in-?text questions|प्रश्न|पाठगत प्रश्न|पाठ्यनिहित प्रश्न)\s*[?:]?\s*$",
        re.IGNORECASE,
    ),
    "exercise": re.compile(
        r"^\s*(exercises?(\s*\d+\.\d+)?|अभ्यास|प्रश्न-?\s*अभ्यास|प्रश्नावली\s*\d+\.\d+|"
        r"think about it|thinking about the (text|poem|language)|oral comprehension check|"
        r"figure it out|let us discuss|questions and activities|रचना और अभिव्यक्ति)\s*[:.]?\s*$",
        re.IGNORECASE,
    ),
    "summary": re.compile(
        r"^\s*(what you have learnt|summary|points to ponder|let us recapitulate|key points|"
        r"आपने क्या सीखा|सारांश|याद रखने योग्य बातें)\s*[:.]?\s*$",
        re.IGNORECASE,
    ),
}
_EXERCISE_SET = re.compile(r"^\s*(exercise|प्रश्नावली)\s*(\d+\.\d+)\s*$", re.IGNORECASE)
_INLINE_ITEMS: dict[str, re.Pattern] = {
    "example": re.compile(r"^\s*(example|उदाहरण)\s*\d+\b.*", re.IGNORECASE),
    "theorem": re.compile(r"^\s*(theorem|प्रमेय)\s*\d+(\.\d+)?\b.*", re.IGNORECASE),
}
_DEFINITION = re.compile(
    r"[^.।\n]{12,220}?\b(is called|are called|is known as|are known as|is defined as)\b[^.।\n]{2,160}[.।]"
    r"|[^.।\n]{12,220}?(कहलाता है|कहलाती है|कहलाते हैं|कहते हैं)[।.]",
    re.IGNORECASE,
)
_ITEM_START = re.compile(r"^\s*(\d{1,2}|\(?[ivx]{1,4}\)|\(?[a-h]\))[.)]\s+\S")


@dataclass
class Section:
    number: str
    title: str
    text: str
    parent: str | None = None
    depth: int = 1
    ord: int = 0
    page_from: int = 1
    page_to: int = 1
    flags: list[str] = field(default_factory=list)

    @property
    def chars(self) -> int:
        return len(self.text)


@dataclass
class Item:
    section_number: str | None
    kind: str
    text: str
    ord: int = 0


@dataclass
class SplitResult:
    mode: str
    sections: list[Section]
    items: list[Item]
    score: float
    details: dict

    def as_dict(self) -> dict:
        return {
            "mode": self.mode,
            "score": self.score,
            "details": self.details,
            "sections": [asdict(s) | {"chars": s.chars} for s in self.sections],
            "items": [asdict(i) for i in self.items],
        }


# ----------------------------------------------------------------------------- text with page offsets
class _Doc:
    """The chapter as one list of lines, each remembering its page."""

    def __init__(self, pages: list[str]):
        self.lines: list[str] = []
        self.page_of: list[int] = []
        self.head_span: dict[int, int] = {}  # heading line -> how many lines the heading takes
        self.vocab: Counter | None = None
        for p, text in enumerate(pages, start=1):
            for line in text.split("\n"):
                self.lines.append(_norm_line(line))
                self.page_of.append(p)

    def text(self, a: int, b: int) -> str:
        out = "\n".join(self.lines[a:b])
        return re.sub(r"\n{3,}", "\n\n", out).strip()


def _norm_line(line: str) -> str:
    line = line.translate(_DEVA_DIGITS).replace("\u200c", "").replace("\u200d", "").strip()
    line = re.sub(r"\u094d\s+(?=[\u0915-\u0939])", "\u094d", line)  # "प्रश् नावली" -> "प्रश्नावली"
    return _DASH_NUM.sub(lambda m: m.group(1).replace("-", "."), line)


def _styled(layout: list[dict]) -> tuple[set[str], dict[str, str]]:
    """Key prefixes of lines set in a heading style (bold, or larger than the body), and number -> title
    pairs for books that print a section number apart from its title (Biology 11)."""
    body = _body_size(layout)
    prefixes: set[str] = set()
    pairs: dict[str, str] = {}
    for k, ln in enumerate(layout):
        text = _norm_line(ln["text"])
        if ln["size"] >= body + 0.5 or ln.get("bold"):
            key = _key(text)
            if len(key) >= 4:
                prefixes.add(key[:10])
        m = _NUM_ONLY.match(text)
        if m and k + 1 < len(layout):
            nxt = _norm_line(layout[k + 1]["text"])
            if _LETTER.match(nxt) and len(nxt) <= 90:
                pairs.setdefault(m.group(1), nxt)
    return prefixes, pairs


def _key(s: str) -> str:
    """Comparison key that survives extractor differences: letters and digits only, consonant skeleton
    for Devanagari (PyMuPDF often garbles Hindi vowel signs)."""
    s = s.casefold()
    return "".join(ch for ch in s if ch.isascii() and ch.isalnum() or "क" <= ch <= "ह")


# ----------------------------------------------------------------------------- heading finders
def _numbered_heads(
    doc: _Doc, chapter_no: int | None, prefix_rule: str, max_depth: int, layout: list | None = None
) -> list:
    """(line index, number, title) for numbered headings, in order, deduplicated.

    With layout, a heading must also be set in a heading style: that rejects in-text questions that
    are numbered like sections ("1.4 Calculate the molality ..."), and finds wrapped titles."""
    styled, pairs = _styled(layout) if layout else (set(), {})
    cands = []
    for i, line in enumerate(doc.lines):
        m = _NUM_HEAD.match(line)
        span = 1
        if not m:
            m2 = _NUM_ONLY.match(line)
            if not m2:
                continue
            nxt = doc.lines[i + 1] if i + 1 < len(doc.lines) else ""
            num = m2.group(1)
            if nxt and len(nxt) <= 100 and _LETTER.match(nxt):
                title, span = nxt, 2
            elif num in pairs:  # number printed apart from its title: the title line is the heading
                at = _find_line(doc, _key(pairs[num]), i + 1, limit=300)
                if at is None:
                    continue
                i, title = at, pairs[num]
            else:
                continue
        else:
            num, title = m.group(1), m.group(2).strip()
            nxt = doc.lines[i + 1] if i + 1 < len(doc.lines) else ""
            wraps = (
                nxt
                and len(nxt) <= 50
                and not re.match(r"[\d(]", nxt)
                and title[-1] not in ".?।:"
                and not _NOT_HEAD.match(nxt)
                and not title.endswith(nxt)
            )
            if wraps and styled and _key(nxt)[:10] in styled:
                title, span = f"{title} {nxt}", 2
        if not _LETTER.match(title) or _NOT_HEAD.match(title) or num.count(".") + 1 > max_depth:
            continue
        if title[0].isascii() and not title[0].isupper():  # a wrapped sentence, not a heading
            continue
        if sum(ch.isdigit() for ch in title) > len(title) / 3:  # a table row, not a heading
            continue
        cands.append((i, num, title, span))
    if styled:
        ok = [c for c in cands if _key(f"{c[1]}{c[2]}")[:10] in styled or _key(c[2])[:10] in styled]
        if len(ok) >= 0.3 * len(cands):  # else the layout text differs too much to compare (Hindi)
            cands = ok
    for i, _, _, span in cands:
        if span > 1:
            doc.head_span[i] = span
    cands = [c[:3] for c in cands]
    if not cands:
        return []
    if prefix_rule == "chapter" and chapter_no is not None:
        cands = [c for c in cands if c[1].split(".")[0] == str(chapter_no)]
    else:  # keep the dominant first component (History numbers its themes locally)
        top = Counter(c[1].split(".")[0] for c in cands).most_common(1)[0][0]
        cands = [c for c in cands if c[1].split(".")[0] == top] if prefix_rule == "same" else cands
    # A contents box lists every heading within a few lines; drop such runs.
    keep, run = [], []
    for c in cands + [(10**9, "", "")]:
        if run and c[0] - run[-1][0] <= 1:  # contents boxes list headings line after line
            run.append(c)
            continue
        if len(run) < 3:
            keep.extend(run)
        run = [c]
    # A number can appear several times: a margin outline, an in-text question numbered like a section
    # ("1.4 Calculate ..."), running headers. Keep its best copy: in heading style, no numbers in the
    # title, then the longest title (running headers are truncated copies).
    best: dict[str, tuple] = {}
    for c in keep:
        has_digits = bool(re.search(r"\d", c[2]))
        rank = (_key(f"{c[1]}{c[2]}")[:10] in styled, not has_digits, len(c[2]), -c[0])
        if c[1] not in best or rank > best[c[1]][0]:
            best[c[1]] = (rank, c)
    keep = sorted((v[1] for v in best.values()), key=lambda c: c[0])
    # Each heading must plausibly follow the last one, so a stray "1.7 ..." can't block 1.2.3, 1.3 ...
    out, seen, last = [], set(), None
    for i, num, title in keep:
        t = tuple(int(x) for x in num.split("."))
        if num in seen or not _follows(last, t):
            continue
        seen.add(num)
        last = t
        if doc.head_span.get(i, 1) == 1 and title.replace(" ", "").isupper():
            title = _with_fragments(doc, i, title)
        out.append((i, num, _fullest_title(num, title, layout or [])))
    return out


def _squash(s: str) -> str:
    return re.sub(r"[^0-9A-Za-z\u0900-\u097F]", "", s).upper()


def _fullest_title(num: str, title: str, layout: list[dict]) -> str:
    """Older pdftotext (poppler 21, the VM's) cuts letter-spaced capital headings ("5.1 WHA" for
    "5.1 WHAT ARE LIFE PROCESSES?"). PyMuPDF's layout lines keep the full copy: use the longest
    layout title for this number that extends the one we have."""
    best, key = title, _squash(title)
    for ln in layout:
        m = _NUM_HEAD.match(_norm_line(ln["text"]))
        if not m or m.group(1) != num:
            continue
        cand = m.group(2).strip()
        if _squash(cand).startswith(key) and len(_squash(cand)) > len(_squash(best)):
            best = cand
    return best


def _body_vocab(doc: "_Doc") -> Counter:
    """Words from running text only (they contain lowercase letters). Fragments of letter-spaced
    capital headings ("COORDINA", "TION") never appear there, so they can't pass as words."""
    if doc.vocab is None:
        doc.vocab = Counter(
            w.lower()
            for ln in doc.lines
            for w in re.findall(r"[A-Za-z]{2,}", ln)
            if not w.isupper()
        )
    return doc.vocab


def _extends(w: str, vocab: Counter) -> bool:
    w = w.lower()
    return len(w) >= 5 and any(v.startswith(w) for v in vocab)


def _rejoin_pieces(toks: list[str], vocab: Counter) -> list[str]:
    """Join neighbouring pieces into a word the chapter uses, unless both are words already."""
    toks = list(toks)
    changed = True
    while changed:
        changed = False
        for k in range(len(toks) - 1):
            a, b = toks[k], toks[k + 1]
            if not (a.isalpha() and b.isalpha()):
                continue
            both_words = a.lower() in vocab and b.lower() in vocab
            if not both_words and ((a + b).lower() in vocab or _extends(a + b, vocab)):
                toks[k : k + 2] = [a + b]
                changed = True
                break
    return toks


def _rejoin(title: str, vocab: Counter) -> str:
    """Repair capital headings that letter-spacing broke apart:
    join pieces into a word the chapter uses ("CHEMIC AL" -> "CHEMICAL", "PL ANTS" -> "PLANTS"), then
    complete a cut-off word with the chapter's most common word that starts with it ("EQUA" -> "EQUATIONS")."""
    if not title.replace(" ", "").isupper():
        return title
    toks = _rejoin_pieces(title.split(" "), vocab)
    for k, tok in enumerate(toks):
        if tok.isalpha() and len(tok) >= 3 and tok.lower() not in vocab:
            cands = [
                (n, v) for v, n in vocab.items() if v.startswith(tok.lower()) and v != tok.lower()
            ]
            if cands:
                toks[k] = max(cands)[1].upper()
    return " ".join(toks)


def _with_fragments(doc: "_Doc", i: int, title: str) -> str:
    """Older pdftotext moves the rest of a letter-spaced heading onto the next short capital lines
    ("1.1 CHEMIC" / "EQUATIONS" / "CHEMICAL"): continue the cut word, extend cut words, and append
    whole words from them."""
    vocab = _body_vocab(doc)
    toks, used = title.split(" "), 0
    for j in range(i + 1, min(i + 4, len(doc.lines))):
        ln = doc.lines[j]
        if not (ln and len(ln) <= 30 and re.fullmatch(r"[A-Z][A-Z \-’']*", ln)):
            break
        used = j - i
        frag = _rejoin_pieces(ln.split(), vocab)  # "TION IN PL ANTS" -> TION IN PLANTS
        if frag and toks[-1].isalpha():  # the cut word continues: COORDINA + TION
            joined = toks[-1] + frag[0]
            if joined.lower() in vocab or _extends(joined, vocab):
                toks[-1], frag = joined, frag[1:]
        for fw in frag:
            hit = next(
                (k for k, t in enumerate(toks) if fw.startswith(t) and len(fw) > len(t)), None
            )
            if hit is not None:
                toks[hit] = fw
            elif fw.lower() in vocab and fw not in toks:
                toks.append(fw)
    if used:
        doc.head_span[i] = max(doc.head_span.get(i, 1), used + 1)
    return " ".join(toks)


def _follows(last: tuple | None, t: tuple) -> bool:
    """t is a child, next sibling or an ancestor's next sibling of last (one missed heading allowed)."""
    if last is None:
        return len(t) == 1 or t[1] <= 2
    if t[:-1] == last and t[-1] <= 2:  # first child
        return True
    for d in range(len(last), 0, -1):  # next sibling at this or a shallower depth
        if len(t) == d and t[: d - 1] == last[: d - 1] and 0 < t[d - 1] - last[d - 1] <= 2:
            return True
    return len(t) >= 2 and t[0] != last[0] and t[1] <= 2  # a new theme (History numbers locally)


def _body_size(layout: list[dict]) -> float:
    by = Counter()
    for ln in layout:
        by[ln["size"]] += len(ln["text"])
    return by.most_common(1)[0][0] if by else 0.0


def _font_candidates(layout: list[dict]) -> list[dict]:
    """Short, larger-or-bold lines that aren't page furniture."""
    body = _body_size(layout)
    pages_of = Counter()
    seen_on: dict[str, set] = {}
    for ln in layout:
        seen_on.setdefault(_key(ln["text"]), set()).add(ln["p"])
    out = []
    for ln in layout:
        text = _norm_line(ln["text"])
        if not (3 <= len(text) <= 90) or not _LETTER.search(text):
            continue
        if not (ln["size"] >= body + 1 or (ln.get("bold") and ln["size"] >= body)):
            continue
        k = _key(text)
        if (
            len(seen_on.get(k, ())) >= 3
            or _NOT_HEAD.match(text)
            or any(rx.match(text) for rx in _MARKERS.values())
        ):
            continue  # running headers, figure labels, box labels
        pages_of[(ln["size"], bool(ln.get("bold")))] += 1
        out.append(ln)
    return out


def _font_styles(layout: list[dict], max_levels: int = 2) -> list[list]:
    """Heading styles [size, bold], biggest first: styles with a plausible number of headings."""
    cands = _font_candidates(layout)
    by_style = Counter((ln["size"], bool(ln.get("bold"))) for ln in cands)
    pages: dict = {}
    for ln in cands:
        pages.setdefault((ln["size"], bool(ln.get("bold"))), set()).add(ln["p"])
    first = min((ln["p"] for ln in layout), default=1)
    # 2-40 headings per chapter, and not only on the opening page (that's the chapter title)
    styles = [s for s, n in by_style.items() if 2 <= n <= 40 and pages[s] != {first}]
    styles.sort(key=lambda s: (-s[0], not s[1]))
    return [list(s) for s in styles[:max_levels]]


def _font_heads(doc: _Doc, layout: list[dict], styles: list[list]) -> list:
    """(line index, number, title) for font headings, matched back into the text lines."""
    want = {tuple(s): lvl for lvl, s in enumerate(styles, start=1)}
    heads, prev = [], None
    for ln in _font_candidates(layout):
        lvl = want.get((ln["size"], bool(ln.get("bold"))))
        if not lvl:
            prev = None
            continue
        if prev and prev["lvl"] == lvl and prev["p"] == ln["p"]:  # wrapped heading: join the lines
            prev["text"] += " " + ln["text"].strip()
            continue
        prev = {"lvl": lvl, "p": ln["p"], "text": ln["text"].strip()}
        heads.append(prev)
    out, pos, counters = [], 0, [0, 0, 0]
    for h in heads:
        k = _key(h["text"])
        if len(k) < 3:
            continue
        idx = _find_line(doc, k, pos)
        if idx is None:
            continue
        lvl = 1 if counters[0] == 0 else h["lvl"]  # no "0.1" when a subheading comes first
        counters[lvl - 1] += 1
        for j in range(lvl, len(counters)):
            counters[j] = 0
        num = ".".join(str(c) for c in counters[:lvl])
        out.append((idx, num, _clean_title(h["text"])))
        pos = idx + 1
    return out


def _clean_title(text: str) -> str:
    """Layout text skips the extractor's repairs: apply the safe ones (doubled signs, joiners)."""
    return repair_indic(_norm_line(text), use_lexicon=False)[0]


def _find_line(doc: _Doc, key: str, start: int, limit: int | None = None) -> int | None:
    """First text line at or after `start` that matches a heading key (exact prefix or close match)."""
    stop = len(doc.lines) if limit is None else min(len(doc.lines), start + limit)
    for i in range(start, stop):
        k = _key(doc.lines[i])
        if not k:
            continue
        if k.startswith(key) or key.startswith(k) and len(k) >= 0.6 * len(key):
            return i
        if abs(len(k) - len(key)) <= 6 and SequenceMatcher(None, k, key).ratio() >= 0.8:
            return i
    return None


def _exercise_heads(doc: _Doc) -> list:
    """Units that end at each "EXERCISE n.m" block: heading index = start of the unit."""
    sets = [(i, m.group(2)) for i, ln in enumerate(doc.lines) if (m := _EXERCISE_SET.match(ln))]
    out, start = [], 0
    for n, (i, num) in enumerate(sets, start=1):
        title = next(
            (ln for ln in reversed(doc.lines[start:i]) if _LETTER.match(ln) and len(ln) <= 80), ""
        )
        out.append((start, str(n), f"Exercise {num}" + (f": {title}" if title else "")))
        start = i
    return out


# ----------------------------------------------------------------------------- profile detection
def detect_profile(samples: list[dict], subject: str = "") -> dict:
    """Learn how a book is laid out from 2-3 of its prepared chapters (see split() for the input)."""
    stats = {"numbered": [], "chapter_prefix": [], "exercise_sets": [], "font": []}
    styles: Counter = Counter()
    depth = 1
    for ch in samples:
        doc = _Doc(ch["pages"])
        no = ch.get("chapter_no")
        heads = _numbered_heads(doc, no, "any", 3, ch.get("layout"))
        on_chapter = [h for h in heads if h[1].split(".")[0] == str(no)]
        stats["numbered"].append(len(heads))
        stats["chapter_prefix"].append(len(on_chapter))
        depth = max([depth] + [h[1].count(".") + 1 for h in heads])
        stats["exercise_sets"].append(sum(1 for ln in doc.lines if _EXERCISE_SET.match(ln)))
        st = _font_styles(ch.get("layout") or [])
        styles.update(tuple(s) for s in st)
        stats["font"].append(len(_font_heads(doc, ch.get("layout") or [], st)) if st else 0)
    n = max(len(samples), 1)
    avg = {k: sum(v) / n for k, v in stats.items()}
    profile = {
        "mode": "lesson",
        "prefix_rule": "chapter",
        "max_depth": min(depth, 3),
        "font_styles": [],
    }
    if avg["numbered"] >= 2:
        profile["mode"] = "numbered"
        profile["prefix_rule"] = (
            "chapter" if avg["chapter_prefix"] >= 0.8 * avg["numbered"] else "any"
        )
    elif avg["exercise_sets"] >= 1:
        profile["mode"] = "exercise"
    elif subject not in LITERATURE and avg["font"] >= 2:
        profile["mode"] = "font"
    profile["font_styles"] = [list(s) for s, _ in styles.most_common(2)]
    profile["evidence"] = {k: round(v, 1) for k, v in avg.items()}
    return profile


# ----------------------------------------------------------------------------- split
def split(chapter: dict, profile: dict) -> SplitResult:
    """chapter: {"pages": [...], "layout": [...], "chapter_no": int, "title": str}."""
    doc = _Doc(chapter["pages"])
    mode = profile.get("mode", "lesson")
    layout = chapter.get("layout") or []
    if mode == "numbered":
        heads = _numbered_heads(
            doc,
            chapter.get("chapter_no"),
            profile.get("prefix_rule", "chapter"),
            profile.get("max_depth", 3),
            layout,
        )
    elif mode == "font":
        heads = _font_heads(doc, layout, _font_styles(layout))  # styles vary chapter to chapter
    elif mode == "exercise":
        heads = _exercise_heads(doc)
    else:
        styles = _font_styles(layout, max_levels=1)
        heads = _font_heads(doc, layout, styles) if styles else []
        if not 2 <= len(heads) <= 6:  # titled parts of one lesson ("A Baker from Goa", "Coorg")
            heads = []
    vocab = _body_vocab(doc)
    heads = [(i, num, _rejoin(title, vocab)) for i, num, title in heads]
    mode_used = mode
    if len(heads) < 2 and mode in (
        "numbered",
        "exercise",
    ):  # e.g. an intro chapter with one heading
        styles = _font_styles(layout)
        font = _font_heads(doc, layout, styles) if styles else []
        if len(font) >= 2:
            heads, mode_used = font, "font"
    whole = not heads
    if whole:
        heads = [(0, "1", chapter.get("title") or "Chapter")]
        # a whole poem or story is a fine unit for a language reader; elsewhere it's a failed split
        mode_used = "lesson" if chapter.get("subject") in LITERATURE else "whole"
    end = _chapter_end(doc, heads[-1][0], mode_used)
    skip = not whole and mode_used in (
        "numbered",
        "font",
        "lesson",
    )  # heads point at a heading line
    sections = _build_sections(doc, heads, end, chapter.get("title") or "", skip)
    sections = _merge_small(sections)
    items = _items(doc, sections, heads, end)
    score, details = _score(doc, sections, heads, mode_used)
    details["mode_requested"] = mode
    return SplitResult(mode=mode_used, sections=sections, items=items, score=score, details=details)


_END_BLOCK = re.compile(r"^\s*(exercises|अभ्यास)\s*$", re.IGNORECASE)


def _chapter_end(doc: _Doc, last_head: int, mode: str) -> int:
    """Where body text ends: the first summary or end-of-chapter EXERCISES block after the last heading.
    Lessons keep everything: their question boxes sit between the parts."""
    if mode in ("lesson", "whole"):
        return len(doc.lines)
    for i in range(last_head + 1, len(doc.lines)):
        if _MARKERS["summary"].match(doc.lines[i]) or _END_BLOCK.match(doc.lines[i]):
            return i
    return len(doc.lines)


def _build_sections(doc: _Doc, heads: list, end: int, title: str, skip: bool) -> list[Section]:
    out: list[Section] = []
    first = heads[0][0]
    intro = doc.text(0, first)
    if len(intro) >= MIN_CHARS:
        out.append(
            Section(
                "0",
                title or "Introduction",
                intro,
                page_from=1,
                page_to=doc.page_of[max(first - 1, 0)],
            )
        )
    for n, (i, num, head_title) in enumerate(heads):
        j = heads[n + 1][0] if n + 1 < len(heads) else end
        j = max(j, i + 1)
        start = i + doc.head_span.get(i, 2 if _NUM_ONLY.match(doc.lines[i]) else 1) if skip else i
        body = doc.text(start, j)
        depth = num.count(".") + 1
        parent = num.rsplit(".", 1)[0] if depth > 1 else None
        last_line = min(max(j - 1, i), len(doc.page_of) - 1)
        out.append(
            Section(
                num,
                head_title.strip(),
                body,
                parent=parent,
                depth=depth,
                page_from=doc.page_of[i],
                page_to=doc.page_of[last_line],
            )
        )
    known = {s.number for s in out}
    for s in out:
        if s.parent and s.parent not in known:
            s.parent = None
    for k, s in enumerate(out):
        s.ord = k
    return out


def _merge_small(sections: list[Section]) -> list[Section]:
    """Tiny sections join the next section at the same or deeper level; empty parents stay as headers."""
    out: list[Section] = []
    for k, s in enumerate(sections):
        nxt = sections[k + 1] if k + 1 < len(sections) else None
        if s.chars < MIN_CHARS and nxt and nxt.parent == s.number:
            s.flags.append("header")  # e.g. "5.4 वहन" with its text all in 5.4.1, 5.4.2
            out.append(s)
            continue
        if s.chars < MIN_CHARS and out and "header" not in out[-1].flags:
            prev = out[-1]
            prev.text = f"{prev.text}\n\n{s.title}\n{s.text}".strip()
            prev.page_to = s.page_to
            prev.flags.append("merged")
            continue
        out.append(s)
    for k, s in enumerate(out):
        s.ord = k
        if s.chars > MAX_CHARS:
            s.flags.append("oversized")
    return out


def _owner(sections: list[Section], heads: list, line: int) -> str | None:
    owner = None
    for i, num, _ in heads:
        if i <= line:
            owner = num
    known = {s.number for s in sections}
    while owner and owner not in known:
        owner = owner.rsplit(".", 1)[0] if "." in owner else None
    return owner


def _items(doc: _Doc, sections: list[Section], heads: list, end: int) -> list[Item]:
    items: list[Item] = []
    head_lines = {i for i, _, _ in heads}
    i = 0
    while i < len(doc.lines):
        ln = doc.lines[i]
        kind = next((k for k, rx in _MARKERS.items() if rx.match(ln)), None)
        if kind:
            owner = None if i >= end and kind != "in_text_question" else _owner(sections, heads, i)
            j = i + 1
            while (
                j < len(doc.lines)
                and j not in head_lines
                and not any(rx.match(doc.lines[j]) for rx in _MARKERS.values())
            ):
                j += 1
            for text in _numbered_entries(doc.lines[i + 1 : j], bullets=(kind == "summary")):
                items.append(Item(owner, kind, text))
            i = j
            continue
        for k2, rx in _INLINE_ITEMS.items():
            if rx.match(ln):
                block = " ".join(x for x in doc.lines[i : i + 6] if x)[:500]
                items.append(Item(_owner(sections, heads, i), k2, block))
        i += 1
    for s in sections:
        for m in _DEFINITION.finditer(s.text.replace("\n", " ")):
            items.append(Item(s.number, "definition", m.group(0).strip()))
    for k, it in enumerate(items):
        it.ord = k
    return items


def _numbered_entries(lines: list[str], bullets: bool = False) -> list[str]:
    """Split a block into its questions ("1. ...", "(a) ...") or, for summaries, its bullet lines."""
    out: list[str] = []
    for ln in lines:
        if not ln:
            continue
        starts = _ITEM_START.match(ln) or (bullets and re.match(r"^\s*[•·●▪\-–]\s*\S", ln))
        if starts or not out:
            out.append(re.sub(r"^\s*[•·●▪\-–]\s*", "", ln))
        else:
            out[-1] = f"{out[-1]} {ln}"
    return [t.strip() for t in out if len(t.strip()) >= 8][:60]


def _score(doc: _Doc, sections: list[Section], heads: list, mode: str) -> tuple[float, dict]:
    body = sum(len(ln) for ln in doc.lines) or 1
    covered = sum(s.chars for s in sections)
    coverage = min(1.0, covered / body)
    if mode == "numbered":
        groups: dict[str, set[int]] = {}
        for _, n, _ in heads:
            parts = n.split(".")
            if len(parts) >= 2:
                groups.setdefault(parts[0], set()).add(int(parts[1]))
        ratios = [min(1.0, len(g - {0}) / max(g)) for g in groups.values() if g and max(g) > 0]
        continuity = sum(ratios) / len(ratios) if ratios else 0.0
    elif mode in ("font", "exercise", "lesson"):
        continuity = 1.0 if len(heads) >= 2 else 0.6
    else:  # whole chapter as one unit
        continuity = 0.6
    real = [s for s in sections if "header" not in s.flags]
    total = sum(s.chars for s in real) or 1
    size_ok = sum(s.chars for s in real if MIN_CHARS <= s.chars <= MAX_CHARS) / total
    if mode == "lesson":
        size_ok = 1.0
    score = round(100 * (0.4 * coverage + 0.4 * continuity + 0.2 * size_ok), 1)
    return score, {
        "coverage": round(coverage, 3),
        "continuity": round(continuity, 3),
        "size_ok": round(size_ok, 3),
        "headings": len(heads),
        "sections": len(sections),
        "oversized": sum(1 for s in sections if "oversized" in s.flags),
    }


# ----------------------------------------------------------------------------- chapter title
_TITLE_SKIP = re.compile(
    r"^(chapter|unit|theme|section|before you read|reprint|अध्याय|पाठ|इकाई|एकक|काव्य\s*खंड|गद्य\s*खंड)"
    r"(\s*[\dIVX]+)?\b|^[\dIVXivx\W]+$",
    re.IGNORECASE,
)


def chapter_title(layout: list[dict], fallback: str = "") -> str:
    """The chapter's title: the biggest text on its first pages, minus labels like "Chapter 3"."""
    if not layout:
        return fallback
    first_page = min(ln["p"] for ln in layout)
    cands = []
    for ln in layout:
        text = _norm_line(ln["text"])
        if ln["p"] > first_page + 1 or not 3 <= len(text) <= 80:
            continue
        if _TITLE_SKIP.match(text) or not re.search(r"[A-Za-zऀ-ॿ]{3}", text):
            continue
        cands.append((ln, text))
    if not cands:
        return fallback
    big = max(ln["size"] for ln, _ in cands)
    page = min(ln["p"] for ln, _ in cands if ln["size"] >= big - 0.5)
    parts: list[str] = []
    for ln, text in cands:
        if ln["p"] == page and ln["size"] >= big - 0.5:
            text = re.sub(
                r"\s*(अध्याय|chapter)\s*\d+\s*$", "", _clean_title(text), flags=re.IGNORECASE
            )
            if text and not any(text.lower() in p.lower() for p in parts):
                parts = [p for p in parts if p.lower() not in text.lower()] + [text]
    return " ".join(parts)[:120] or fallback
