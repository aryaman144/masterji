"""Splitter tests on made-up chapters that copy NCERT layouts (no book text is committed)."""

from server.data import sections as S


def filler(topic: str, n: int = 8) -> str:
    return " ".join(
        f"Sentence {k} explains {topic} in plain words for the reader." for k in range(n)
    )


def line(text: str, p: int = 1, size: float = 10.5, bold: bool = False) -> dict:
    return {"p": p, "size": size, "bold": bold, "text": text}


def numbered_chapter() -> dict:
    p1 = "\n".join(
        [
            "Chemical Reactions",
            filler("the chapter"),
            "1.1 CHEMICAL EQUATIONS",
            filler("equations"),
            "Figure 1.1 A burning ribbon",
            "1.2 TYPES OF REACTIONS",
            "1.2.1 Combination Reaction",
            filler("combination"),
            "double of the amount collected in the other tube.",
        ]
    )
    p2 = "\n".join(
        [
            "1.7 double of the amount collected in the other tube",  # a wrapped sentence, not a heading
            filler("more combination"),
            "1.1 CHEMICAL EQ",  # running header on the next page
            "1.2.2 Decomposition Reaction",
            filler("decomposition"),
            "QUESTIONS",
            "1. Why should a magnesium ribbon be cleaned before burning?",
            "2. Write the balanced equation for the reaction.",
            "1.3 OXIDATION AND REDUCTION",
            filler("oxidation"),
            "What you have learnt",
            "• A complete equation shows reactants and products.",
            "• Equations must be balanced so atoms are conserved.",
            "EXERCISES",
            "1. Which of the statements about the reaction below are incorrect?",
            "2. What happens when dilute acid is added to iron filings?",
        ]
    )
    heads = [
        "1.1 CHEMICAL EQUATIONS",
        "1.2 TYPES OF REACTIONS",
        "1.2.1 Combination Reaction",
        "1.2.2 Decomposition Reaction",
        "1.3 OXIDATION AND REDUCTION",
    ]
    layout = [line("Chemical Reactions", size=30, bold=True)]
    layout += [line(h, p=1 if h < "1.2.2" else 2, size=12, bold=True) for h in heads]
    layout += [line(filler("body"), p=p) for p in (1, 2)]
    return {"pages": [p1, p2], "layout": layout, "chapter_no": 1, "title": "Chemical Reactions"}


def test_numbered_split_finds_the_real_headings():
    ch = numbered_chapter()
    r = S.split(ch, S.detect_profile([ch]))
    assert r.mode == "numbered"
    assert [s.number for s in r.sections] == ["0", "1.1", "1.2", "1.2.1", "1.2.2", "1.3"]
    assert "header" in r.sections[2].flags  # 1.2 has no text of its own
    assert r.sections[1].title == "CHEMICAL EQUATIONS"
    assert r.score >= S.SPLIT_OK


def test_section_text_excludes_end_of_chapter_blocks():
    ch = numbered_chapter()
    last = S.split(ch, S.detect_profile([ch])).sections[-1]
    assert "oxidation" in last.text
    assert "What you have learnt" not in last.text and "EXERCISES" not in last.text


def test_items_are_attached_to_their_sections():
    ch = numbered_chapter()
    r = S.split(ch, S.detect_profile([ch]))
    q = [i for i in r.items if i.kind == "in_text_question"]
    assert [i.section_number for i in q] == ["1.2.2", "1.2.2"]
    assert q[0].text.startswith("1. Why should a magnesium ribbon")
    summary = [i for i in r.items if i.kind == "summary"]
    assert len(summary) == 2 and summary[0].section_number is None  # chapter-level
    assert sum(1 for i in r.items if i.kind == "exercise") == 2


def test_in_text_question_numbered_like_a_section_loses_to_the_heading():
    body = filler("solutions")
    pages = [
        f"1.1 Types of Solutions\n{body}\n1.2 Calculate the molality of 2.5 g of ethanoic acid in 75 g of benzene\n{body}\n1.2 Expressing Concentration of Solutions\n{body}"
    ]
    layout = [
        line("1.1 Types of Solutions", size=13, bold=True),
        line("1.2 Expressing Concentration of Solutions", size=13, bold=True),
        line(body),
    ]
    ch = {"pages": pages, "layout": layout, "chapter_no": 1, "title": "Solutions"}
    r = S.split(ch, {"mode": "numbered", "prefix_rule": "chapter", "max_depth": 3})
    assert [s.title for s in r.sections if s.number == "1.2"] == [
        "Expressing Concentration of Solutions"
    ]


def test_legacy_dash_numbering_and_devanagari_digits():
    body = "यह अनुच्छेद विलयन के बारे में सरल शब्दों में बताता है। " * 12
    pages = [f"1-1 विलयनों के प्रकार\n{body}\n१.२ विलेयता\n{body}"]
    ch = {"pages": pages, "layout": [], "chapter_no": 1, "title": "विलयन"}
    r = S.split(ch, {"mode": "numbered", "prefix_rule": "chapter", "max_depth": 3})
    assert [s.number for s in r.sections] == ["1.1", "1.2"]


def test_font_mode_for_unnumbered_headings():
    a, b, c = filler("maps"), filler("time zones"), filler("latitudes")
    pages = [
        f"Locating Places on the Earth\n{a}\nA Map and Its Components\n{b}",
        f"Understanding Time Zones\n{c}",
    ]
    layout = [
        line("Locating Places on the Earth", p=1, size=22, bold=True),
        line("A Map and Its Components", p=1, size=15, bold=True),
        line("Understanding Time Zones", p=2, size=15, bold=True),
        line(a, p=1, size=11),
        line(b, p=1, size=11),
        line(c, p=2, size=11),
    ]
    ch = {"pages": pages, "layout": layout, "chapter_no": 2, "title": "Places"}
    prof = S.detect_profile([ch], "Social Science")
    assert prof["mode"] == "font"
    r = S.split(ch, prof)
    assert [s.title for s in r.sections] == [
        "Places",  # text before the first heading becomes section "0"
        "A Map and Its Components",
        "Understanding Time Zones",
    ]
    assert [s.number for s in r.sections] == ["0", "1", "2"]


def test_exercise_mode_without_headings():
    pages = [
        "\n".join(
            [
                filler("fractions"),
                "EXERCISE 3.1",
                "1. Add the fractions.",
                filler("decimals"),
                "EXERCISE 3.2",
                "1. Round the decimals.",
            ]
        )
    ]
    ch = {"pages": pages, "layout": [], "chapter_no": 3, "title": "Numbers"}
    prof = S.detect_profile([ch], "Mathematics")
    assert prof["mode"] == "exercise"
    r = S.split(ch, prof)
    assert [s.title.split(":")[0] for s in r.sections] == ["Exercise 3.1", "Exercise 3.2"]


def test_literature_lesson_stays_whole():
    pages = [filler("the letter to God", 12) + "\nThink about it\n1. Who wrote the letter?"]
    ch = {
        "pages": pages,
        "layout": [],
        "chapter_no": 1,
        "title": "A Letter to God",
        "subject": "English",
    }
    prof = S.detect_profile([ch], "English")
    r = S.split(ch, prof)
    assert r.mode == "lesson" and len(r.sections) == 1
    assert r.sections[0].text.startswith("Sentence 0")
    assert any(i.kind == "exercise" for i in r.items)
    assert r.score >= S.SPLIT_OK


def test_tiny_sections_merge_and_big_ones_are_flagged():
    big, tiny = filler("a long topic", 120), "Too short."
    pages = [
        "\n".join(
            ["2.1 Long Topic", big, "2.2 Short Topic", tiny, "2.3 Next Topic", filler("next")]
        )
    ]
    ch = {"pages": pages, "layout": [], "chapter_no": 2, "title": "Topics"}
    r = S.split(ch, {"mode": "numbered", "prefix_rule": "chapter", "max_depth": 3})
    assert [s.number for s in r.sections] == ["2.1", "2.3"]
    assert "oversized" in r.sections[0].flags and "merged" in r.sections[0].flags


def test_follows():
    assert S._follows(None, (5, 1))
    assert S._follows((5, 1), (5, 1, 1))
    assert S._follows((5, 1, 2), (5, 2))
    assert S._follows((5, 2), (5, 4))  # one missed heading allowed
    assert not S._follows((5, 2), (5, 7))
    assert S._follows((1, 3), (2, 1))  # History starts a new theme


def test_zero_numbered_heading_does_not_crash_the_score():
    body = filler("an intro numbered zero", 10)
    pages = [f"4.0 Overview\n{body}\n4.1 First Topic\n{body}"]
    ch = {"pages": pages, "layout": [], "chapter_no": 4, "title": "Zero"}
    r = S.split(ch, {"mode": "numbered", "prefix_rule": "chapter", "max_depth": 3})
    assert 0 <= r.score <= 100


def test_letter_spaced_headings_from_old_pdftotext_are_repaired():
    """poppler 21 (the VM's) cuts letter-spaced capital headings and scatters the rest."""
    body = (
        "Chemical equations show reactants and products. A balanced chemical equation has "
        "equal atoms on both sides, and equations are written with symbols. " * 6
    )
    plants = "Coordination in plants happens without a nervous system; plants respond slowly. " * 8
    pages = [f"1.1 CHEMIC\nEQUATIONS\nCHEMICAL\n{body}\n1.2 COORDINA\nTION IN PL ANTS\n{plants}"]
    layout = [
        line("1.1 CHEMIC", size=14),
        line("1.1 CHEMICAL EQUA", size=14),
        line("1.2 COORDINA", size=14),
        line(body),
    ]
    ch = {"pages": pages, "layout": layout, "chapter_no": 1, "title": "Reactions"}
    r = S.split(ch, {"mode": "numbered", "prefix_rule": "chapter", "max_depth": 3})
    assert [s.title for s in r.sections] == ["CHEMICAL EQUATIONS", "COORDINATION IN PLANTS"]
    assert r.sections[0].text.startswith("Chemical equations")  # fragments left out of the text
