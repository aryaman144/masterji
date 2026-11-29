from server.llm.quote import quote_in_turn


def test_latin_quote_ignores_case_spacing_and_punctuation():
    turn = "Photosynthesis mein  Chlorophyll, sunlight absorb karta hai."
    assert quote_in_turn("chlorophyll sunlight absorb karta", turn)


def test_devanagari_quote_passes():
    turn = "श्वसन में कोशिकाओं के अंदर ग्लूकोज टूटता है और ऊर्जा निकलती है।"
    assert quote_in_turn("ग्लूकोज टूटता है और ऊर्जा निकलती है", turn)


def test_quote_not_in_turn_rejected():
    assert not quote_in_turn("oxygen is released", "glucose banta hai")


def test_empty_quote_rejected():
    assert not quote_in_turn("", "kuch bhi")
    assert not quote_in_turn(" ... ", "kuch bhi")
