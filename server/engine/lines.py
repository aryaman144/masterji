"""Fixed examiner lines. Task 8 pre-renders these to audio; until then they go through TTS."""

LINES = {
    "hi": {
        "greeting": "Namaste! Main Masterji hoon. Aaj hum {title} par baat karenge. Taiyaar ho?",
        "explain": "Achha, ab apne shabdon mein {title} samjhao. Jab ho jaye, button dabana.",
        "wait": "Theek hai, aaram se. Jab taiyaar ho, button dabana.",
        "nudge": "Koi baat nahi, jo yaad hai wahi bolo.",
        "all_covered": "Bahut badhiya! Tumne saare main points cover kar liye.",
        "closing": "Shabaash! Aaj ka report taiyaar hai.",
    },
    "en": {
        "greeting": "Hello! I am Masterji. Today we will talk about {title}. Ready?",
        "explain": "Now explain {title} in your own words. Tap the button when you are done.",
        "wait": "Sure, take your time. Tap the button when you are ready.",
        "nudge": "No problem, just say whatever you remember.",
        "all_covered": "Excellent! You covered all the main points.",
        "closing": "Well done! Your report is ready.",
    },
}
