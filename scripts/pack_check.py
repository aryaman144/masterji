"""Task 9 Step 7: load every ready chapter in the content DB in both talk languages.

  uv run python scripts/pack_check.py            # var/content.sqlite (or MASTERJI_CONTENT_DB)

Pass bar: every ready chapter loads in both languages and no fallback opener is over 200
characters. Anything else found is a data issue for Rushil, not patched in the engine.
"""

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from server.data import store
from server.engine.machine import MAX_QUESTION_CHARS
from server.engine.pack import load_pack


def main() -> int:
    ready = [c for c in store.list_catalogue() if c["availability"] == store.READY]
    ready += [
        c
        for c in store._rows("SELECT * FROM data_chapters WHERE availability = 'ready'")
        if c["chapter_id"] not in {r["chapter_id"] for r in ready}
    ]
    print(f"ready chapters: {len(ready)} ({store.SETTINGS.content_db})")
    failed, long_openers, book_q, sizes, parts = [], [], 0, [], Counter()
    for c in ready:
        for lang in ("hi", "en"):
            pack = load_pack(c["chapter_id"], lang)
            if pack is None:
                failed.append((c["chapter_id"], lang))
                continue
            if lang == "en":
                sizes.append(len(pack.sections))
                parts.update("split" if "(" in s.number else "whole" for s in pack.sections)
                book_q += sum(
                    not s.opener.startswith("Explain ") and ", part " not in s.opener
                    for s in pack.sections
                )
            long_openers += [
                (s.id, lang) for s in pack.sections if len(s.opener) > MAX_QUESTION_CHARS
            ]
    sizes.sort()
    print(f"failed to load: {len(failed)} {failed[:10]}")
    print(f"openers over {MAX_QUESTION_CHARS} chars: {len(long_openers)} {long_openers[:10]}")
    print(f"sections per chapter: min {sizes[0]}, median {sizes[len(sizes) // 2]}, max {sizes[-1]}")
    print(f"sections: {dict(parts)}; English-talk openers from the book: {book_q}")
    ok = not failed and not long_openers
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
