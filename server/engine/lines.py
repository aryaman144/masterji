"""Fixed examiner lines. Task 8 pre-renders these to audio (D21); until then they go through TTS.
Hindi is written in Devanagari with NCERT Hindi terms (D34, D42); placeholders are filled by
the machine: {title} chapter, {number} and {section} the section, {opener} its question."""

LINES = {
    "hi": {
        "greeting": "नमस्ते! मैं मास्टरजी हूँ। आज हम {title} के हर खंड पर एक एक करके बात करेंगे। तैयार हो?",
        "section": "खंड {number}, {section}। {opener}",
        "next_shown": "बहुत अच्छे! अब अगला खंड।",
        "next_open": "कोई बात नहीं, आगे बढ़ते हैं। अब अगला खंड।",
        "wait": "ठीक है, आराम से। जब तैयार हो, बटन दबाना।",
        "nudge": "कोई बात नहीं, जो याद है वही बोलो।",
        "reteach": "चलो, एक खंड फिर से देखते हैं: {section}।",
        "all_covered": "बहुत बढ़िया! तुमने हर खंड अच्छे से समझाया।",
        "closing": "शाबाश! आज की रिपोर्ट तैयार है।",
    },
    "en": {
        "greeting": "Hello! I am Masterji. Today we will go through {title} one section at a time. Ready?",
        "section": "Section {number}, {section}. {opener}",
        "next_shown": "Very good! On to the next section.",
        "next_open": "No problem, let us move on. On to the next section.",
        "wait": "Sure, take your time. Tap the button when you are ready.",
        "nudge": "No problem, just say whatever you remember.",
        "reteach": "Let us look at one section again: {section}.",
        "all_covered": "Excellent! You explained every section well.",
        "closing": "Well done! Your report is ready.",
    },
}
