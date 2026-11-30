// Scripted content for the mock brain: NCERT Class 10 Science, Chapter 5, Life Processes.
// Spoken lines come in two forms: `hi` is codemix (Hindi in Devanagari, English science terms in
// English, like Sarvam's codemix output) for Hinglish and Hindi; `en` is plain English.
// Keywords cover English, Roman Hindi and Devanagari, including Devanagari spellings of English terms
// (Hindi speech recognition writes "oxygen" as "ऑक्सीजन").

export interface L {
  hi: string;
  en: string;
}

export interface Idea {
  id: string;
  label: string; // interface text (English)
  weight: 1 | 2 | 3;
  keywords: string[];
  followup: L; // changed-situation question targeting this idea
}

export interface Topic {
  id: string; // index number, e.g. "5.3"
  title: string;
  opening: L;
  starterCue: L;
  ideas: Idea[];
  closing: L;
  reteach: { text: L; highlights: string[]; check: L; checkKeywords: string[] };
}

export interface Chapter {
  id: string;
  number: number;
  title: string;
  titleHi: string;
  subject: string;
  topics: Topic[];
}

export const LIFE_PROCESSES: Chapter = {
  id: "ncert:jesc105",
  number: 5,
  title: "Life Processes",
  titleHi: "जैव प्रक्रम",
  subject: "Science",
  topics: [
    {
      id: "5.1",
      title: "What are Life Processes?",
      opening: { hi: "Life processes क्या होते हैं? एक ज़िंदा चीज़ को ज़िंदा रहने के लिए क्या क्या करना पड़ता है?", en: "What are life processes? What does a living thing have to keep doing to stay alive?" },
      starterCue: { hi: "सोचो, सोते वक़्त भी शरीर क्या क्या करता रहता है? वहाँ से शुरू करो।", en: "Think about what your body keeps doing even while you sleep. Start there." },
      ideas: [
        { id: "lp-def", label: "Maintenance jobs", weight: 3, keywords: ["maintain", "maintenance", "repair", "zinda", "alive", "जीवित", "ज़िंदा", "जिंदा", "मेंटेन"], followup: { hi: "अगर हम कुछ भी न करें, बस लेट जाएँ, तो भी शरीर कौन से काम करता रहता है?", en: "Even if we just lie still, which jobs does the body keep doing?" } },
        { id: "lp-list", label: "Nutrition, respiration, transport, excretion", weight: 2, keywords: ["nutrition", "respiration", "transport", "excretion", "पोषण", "श्वसन", "न्यूट्रिशन", "रेस्पिरेशन"], followup: { hi: "इनमें से चार main life processes के नाम बताओ।", en: "Name the four main life processes." } },
        { id: "lp-energy", label: "Energy from outside", weight: 2, keywords: ["energy", "food", "khana", "ऊर्जा", "भोजन", "खाना", "एनर्जी"], followup: { hi: "ये सारे काम करने के लिए energy कहाँ से आती है?", en: "Where does the energy for all this work come from?" } },
      ],
      closing: { hi: "अच्छा। अब nutrition पर चलते हैं।", en: "Good. Now nutrition." },
      reteach: { text: { hi: "Life processes वो काम हैं जो शरीर ज़िंदा रहने के लिए हर वक़्त करता है: nutrition, respiration, transportation और excretion। इनके लिए energy चाहिए, जो बाहर से लिए गए खाने से आती है।", en: "Life processes are the jobs a living body does all the time to stay alive: nutrition, respiration, transportation and excretion. They need energy, which comes from food taken from outside." }, highlights: ["nutrition", "respiration", "transportation", "excretion", "energy"], check: { hi: "सोते वक़्त भी कौन से life processes चलते रहते हैं?", en: "Which life processes keep running even while you sleep?" }, checkKeywords: ["respiration", "breath", "saans", "heart", "blood", "श्वसन", "साँस", "सांस", "दिल", "खून"] },
    },
    {
      id: "5.2",
      title: "Nutrition",
      opening: { hi: "पौधे और हम, दोनों अपना खाना अलग अलग तरीक़े से लेते हैं। ये फ़र्क़ समझाओ।", en: "Plants and we get our food in different ways. Explain the difference." },
      starterCue: { hi: "Autotrophic और heterotrophic, इन दो शब्दों से शुरू करो।", en: "Start with two words: autotrophic and heterotrophic." },
      ideas: [
        { id: "nu-auto", label: "Autotrophs make their own food", weight: 3, keywords: ["autotroph", "own food", "apna khana", "स्वपोषी", "अपना खाना", "ऑटोट्रॉफ"], followup: { hi: "जो जीव अपना खाना ख़ुद बनाते हैं उन्हें क्या कहते हैं, और इसके लिए उन्हें क्या चाहिए?", en: "What do we call organisms that make their own food, and what do they need for it?" } },
        { id: "nu-hetero", label: "Heterotrophs depend on others", weight: 2, keywords: ["heterotroph", "depend", "विषमपोषी", "निर्भर", "हेटरोट्रॉफ"], followup: { hi: "हम जैसे जीव खाने के लिए किस पर निर्भर हैं?", en: "What do organisms like us depend on for food?" } },
        { id: "nu-enzyme", label: "Digestion breaks food down", weight: 2, keywords: ["digest", "enzyme", "pachan", "पाचन", "एंजाइम", "डाइजेस्ट"], followup: { hi: "खाना खून तक पहुँचने से पहले उसे क्या होना पड़ता है?", en: "What has to happen to food before it can reach the blood?" } },
      ],
      closing: { hi: "ठीक है। अगला topic।", en: "Alright. Next topic." },
      reteach: { text: { hi: "Autotrophs, जैसे हरे पौधे, sunlight की मदद से अपना खाना ख़ुद बनाते हैं। Heterotrophs, जैसे हम, दूसरे जीवों पर निर्भर हैं, और हमारा digestive system enzymes से खाने को छोटे molecules में तोड़ता है।", en: "Autotrophs like green plants make their own food using sunlight. Heterotrophs like us depend on other organisms, and our digestive system breaks food into small molecules using enzymes." }, highlights: ["Autotrophs", "Heterotrophs", "enzymes"], check: { hi: "Mushroom अपना खाना ख़ुद बनाता है या नहीं? क्यों?", en: "Does a mushroom make its own food? Why?" }, checkKeywords: ["nahi", "no", "नहीं", "heterotroph", "dead", "decay", "सड़"] },
    },
    {
      id: "5.3",
      title: "Respiration",
      opening: { hi: "खाने से हमारे शरीर को energy कैसे मिलती है?", en: "How does our body get energy from food?" },
      starterCue: { hi: "Glucose से शुरू करो। Glucose का क्या होता है?", en: "Start with glucose. What happens to glucose?" },
      ideas: [
        { id: "re-glucose", label: "Glucose broken down for energy", weight: 3, keywords: ["glucose", "ग्लूकोज", "ग्लूकोज़", "break", "toot", "तोड़", "टूट", "energy", "ऊर्जा", "एनर्जी"], followup: { hi: "खाने का कौन सा हिस्सा तोड़कर energy निकलती है?", en: "Which part of the food is broken down to release energy?" } },
        { id: "re-aerobic", label: "Aerobic: oxygen, CO2 and water", weight: 3, keywords: ["oxygen", "ऑक्सीजन", "ऑक्सिजन", "aerobic", "carbon dioxide", "कार्बन डाइऑक्साइड", "co2", "water", "पानी", "mitochondria", "माइटोकॉन्ड्रिया"], followup: { hi: "अगर oxygen पूरी मिले, तो glucose आख़िर में किन चीज़ों में बदलता है?", en: "If there is enough oxygen, what does glucose finally turn into?" } },
        { id: "re-anaerobic", label: "Without oxygen: lactic acid or ethanol", weight: 2, keywords: ["lactic", "लैक्टिक", "anaerobic", "without oxygen", "बिना ऑक्सीजन", "ethanol", "इथेनॉल", "alcohol", "अल्कोहल", "yeast", "यीस्ट", "cramp", "क्रैम्प"], followup: { hi: "दौड़ते वक़्त muscles को oxygen कम मिले तो क्या होगा? Cramp क्यों आता है?", en: "What happens when muscles get less oxygen while running? Why do cramps come?" } },
        { id: "re-pyruvate", label: "Pyruvate forms first in the cytoplasm", weight: 1, keywords: ["pyruvate", "पायरूवेट", "पाइरूवेट", "पायरुवेट", "cytoplasm", "साइटोप्लाज्म", "साइटोप्लाज़्म"], followup: { hi: "Glucose का पहला टूटा हुआ रूप क्या होता है, और वो कहाँ बनता है?", en: "What does glucose first break into, and where?" } },
        { id: "re-atp", label: "ATP stores the energy", weight: 1, keywords: ["atp", "एटीपी", "energy currency"], followup: { hi: "जो energy निकलती है, cell उसे store कैसे करता है?", en: "How does the cell store the energy that is released?" } },
      ],
      closing: { hi: "बहुत बढ़िया। अब transportation।", en: "Very good. Now transportation." },
      reteach: { text: { hi: "जब muscles को पूरी oxygen नहीं मिलती, तो glucose बिना oxygen के टूटता है। इसे anaerobic respiration कहते हैं। Pyruvate, lactic acid में बदल जाता है, और इसके जमा होने से muscle cramps आते हैं। Yeast में यही process ethanol और carbon dioxide बनाता है।", en: "When muscles don't get enough oxygen, glucose is broken down without oxygen. This is anaerobic respiration. Pyruvate turns into lactic acid, and its build-up causes muscle cramps. In yeast, the same process makes ethanol and carbon dioxide." }, highlights: ["बिना oxygen", "without oxygen", "anaerobic respiration", "lactic acid", "muscle cramps", "ethanol"], check: { hi: "Yeast में oxygen न हो तो glucose से क्या बनता है?", en: "In yeast, without oxygen, what does glucose turn into?" }, checkKeywords: ["ethanol", "इथेनॉल", "alcohol", "अल्कोहल", "carbon dioxide", "कार्बन डाइऑक्साइड", "co2"] },
    },
    {
      id: "5.4",
      title: "Transportation",
      opening: { hi: "शरीर में oxygen और खाना हर cell तक कैसे पहुँचता है?", en: "How do oxygen and food reach every cell in the body?" },
      starterCue: { hi: "खून और दिल से शुरू करो। दिल क्या करता है?", en: "Start with blood and the heart. What does the heart do?" },
      ideas: [
        { id: "tr-heart", label: "The heart pumps blood", weight: 3, keywords: ["heart", "दिल", "हृदय", "हार्ट", "pump", "पंप"], followup: { hi: "खून को पूरे शरीर में कौन धकेलता है?", en: "What pushes blood around the whole body?" } },
        { id: "tr-blood", label: "Blood carries oxygen, food and waste", weight: 2, keywords: ["blood", "खून", "रक्त", "ब्लड", "haemoglobin", "hemoglobin", "हीमोग्लोबिन", "rbc", "red blood"], followup: { hi: "खून oxygen को किस चीज़ की मदद से ले जाता है?", en: "What helps blood carry oxygen?" } },
        { id: "tr-vessels", label: "Arteries out, veins back", weight: 2, keywords: ["artery", "arteries", "vein", "veins", "धमनी", "शिरा", "आर्टरी", "वेन", "capillar", "केशिका"], followup: { hi: "दिल से खून ले जाने वाली और वापस लाने वाली नसें क्या कहलाती हैं?", en: "What are the vessels that carry blood away from and back to the heart called?" } },
        { id: "tr-double", label: "Four chambers keep blood separate", weight: 2, keywords: ["four chamber", "4 chamber", "चार chamber", "चार चैंबर", "चार कक्ष", "double circulation", "oxygenated", "deoxygenated", "mix", "मिल"], followup: { hi: "हमारे दिल में चार chambers क्यों होते हैं? अगर oxygen वाला और बिना oxygen वाला खून मिल जाए तो क्या होगा?", en: "Why does our heart have four chambers? What if oxygen-rich and oxygen-poor blood mixed?" } },
        { id: "tr-plants", label: "Plants: xylem water, phloem food", weight: 3, keywords: ["xylem", "phloem", "जाइलम", "ज़ाइलम", "फ्लोएम", "transpiration", "वाष्पोत्सर्जन"], followup: { hi: "पेड़ में पानी जड़ से पत्तों तक कैसे जाता है, और खाना पत्तों से बाक़ी हिस्सों तक?", en: "In a tree, how does water go from roots to leaves, and food from leaves to the rest?" } },
      ],
      closing: { hi: "अच्छा। आख़िरी topic: excretion।", en: "Good. Last topic: excretion." },
      reteach: { text: { hi: "पौधों में दो transport tissues होते हैं। Xylem जड़ से पानी और minerals ऊपर ले जाता है, जिसे पत्तों का transpiration खींचता है। Phloem पत्तों में बना खाना पौधे के हर हिस्से तक पहुँचाता है।", en: "Plants have two transport tissues. Xylem carries water and minerals up from the roots, pulled by transpiration from the leaves. Phloem carries food made in the leaves to every other part of the plant." }, highlights: ["Xylem", "transpiration", "Phloem"], check: { hi: "अगर किसी पौधे का phloem काट दिया जाए तो क्या असर होगा?", en: "What happens if a plant's phloem is cut?" }, checkKeywords: ["food", "खाना", "भोजन", "नहीं पहुँच", "नहीं पहुंच", "root", "जड़", "starve"] },
    },
    {
      id: "5.5",
      title: "Excretion",
      opening: { hi: "शरीर अपने अंदर बने harmful waste को बाहर कैसे निकालता है?", en: "How does the body get rid of the harmful waste made inside it?" },
      starterCue: { hi: "Kidney से शुरू करो। Kidney क्या करती है?", en: "Start with the kidney. What does it do?" },
      ideas: [
        { id: "ex-waste", label: "Nitrogenous waste like urea", weight: 3, keywords: ["urea", "यूरिया", "nitrogen", "नाइट्रोजन", "waste", "वेस्ट", "harmful", "toxic", "ज़हरीला"], followup: { hi: "शरीर में कौन सा harmful waste बनता है जो निकालना ज़रूरी है?", en: "Which harmful waste does the body make that must be removed?" } },
        { id: "ex-kidney", label: "Kidneys filter the blood", weight: 3, keywords: ["kidney", "किडनी", "वृक्क", "गुर्दा", "filter", "फ़िल्टर", "फिल्टर", "nephron", "नेफ्रॉन", "छान"], followup: { hi: "खून को साफ़ कौन करता है, और उसकी छोटी filtering units क्या कहलाती हैं?", en: "What cleans the blood, and what are its tiny filtering units called?" } },
        { id: "ex-path", label: "Urine: ureter, bladder, urethra", weight: 1, keywords: ["urine", "मूत्र", "यूरिन", "bladder", "ब्लैडर", "मूत्राशय", "ureter", "urethra", "पेशाब"], followup: { hi: "Kidney से निकलने के बाद urine कहाँ जाता है?", en: "Where does urine go after leaving the kidney?" } },
        { id: "ex-dialysis", label: "Dialysis if kidneys fail", weight: 1, keywords: ["dialysis", "डायलिसिस", "artificial kidney"], followup: { hi: "अगर किसी की kidney काम करना बंद कर दे तो क्या किया जाता है?", en: "What is done if someone's kidneys stop working?" } },
        { id: "ex-plants", label: "Plants shed waste in leaves, gums, resins", weight: 2, keywords: ["leaves", "पत्ते", "पत्तों", "resin", "रेज़िन", "gum", "गोंद", "bark", "छाल"], followup: { hi: "पौधों के पास kidney नहीं होती। वो अपना waste कैसे निकालते हैं?", en: "Plants have no kidneys. How do they get rid of waste?" } },
      ],
      closing: { hi: "बहुत अच्छा। आज के topics हो गए।", en: "Very good. That's today's topics." },
      reteach: { text: { hi: "हमारा शरीर urea जैसा nitrogenous waste बनाता है। Kidneys इसे खून से छानकर निकालती हैं, लाखों छोटी units से जिन्हें nephrons कहते हैं, और ये urine बनकर ureters, bladder और urethra से बाहर निकलता है।", en: "Our body makes nitrogenous waste like urea. The kidneys filter it out of the blood through millions of tiny units called nephrons, and it leaves the body as urine through the ureters, bladder and urethra." }, highlights: ["urea", "Kidneys", "kidneys", "nephrons", "urine"], check: { hi: "Nephron का काम एक line में बताओ।", en: "Tell me what a nephron does in one line." }, checkKeywords: ["filter", "फ़िल्टर", "फिल्टर", "छान", "urea", "यूरिया", "blood", "खून", "waste"] },
    },
  ],
};

export const SUBJECTS = ["Science", "Mathematics", "Social Science", "English", "Hindi", "Sanskrit"];

// Subject cards (Class 10 NCERT books). Only Science runs in the mock.
export const SUBJECT_META: { name: string; hi: string; books: string; color: string; ink: string; glyph: string }[] = [
  { name: "Science", hi: "विज्ञान", books: "Science", color: "#034F46", ink: "#FFFFEB", glyph: "leaf" },
  { name: "Mathematics", hi: "गणित", books: "Mathematics", color: "#FF6C4C", ink: "#1A1A1A", glyph: "pi" },
  { name: "Social Science", hi: "सामाजिक विज्ञान", books: "Contemporary India · Democratic Politics · Economics · History", color: "#B07CD8", ink: "#1A1A1A", glyph: "globe" },
  { name: "English", hi: "अंग्रेज़ी", books: "First Flight · Footprints without Feet", color: "#1A1A1A", ink: "#FFFFEB", glyph: "quote" },
  { name: "Hindi", hi: "हिंदी", books: "क्षितिज · कृतिका · स्पर्श · संचयन", color: "#FFA946", ink: "#1A1A1A", glyph: "अ" },
  { name: "Sanskrit", hi: "संस्कृत", books: "शेमुषी", color: "#D9433B", ink: "#FFFFEB", glyph: "स" },
];

// Catalogue rows shown in the picker. Only Life Processes runs in the mock; others show their state.
export const SCIENCE_CHAPTERS = [
  { number: 1, title: "Chemical Reactions and Equations", topics: 4, state: "ready" },
  { number: 2, title: "Acids, Bases and Salts", topics: 4, state: "ready" },
  { number: 3, title: "Metals and Non-metals", topics: 6, state: "ready" },
  { number: 4, title: "Carbon and its Compounds", topics: 7, state: "ready" },
  { number: 5, title: "Life Processes", topics: 5, state: "ready" },
  { number: 6, title: "Control and Coordination", topics: 4, state: "preparing" },
  { number: 7, title: "How do Organisms Reproduce?", topics: 4, state: "ready" },
  { number: 8, title: "Heredity", topics: 3, state: "ready" },
  { number: 9, title: "Light: Reflection and Refraction", topics: 4, state: "ready" },
  { number: 10, title: "The Human Eye and the Colourful World", topics: 7, state: "ready" },
  { number: 11, title: "Electricity", topics: 7, state: "ready" },
  { number: 12, title: "Magnetic Effects of Electric Current", topics: 5, state: "preparing" },
  { number: 13, title: "Our Environment", topics: 3, state: "ready" },
] as const;

// Recorded student answers for sample mode (codemix, like the real transcript), by topic and turn.
export const SAMPLE_ANSWERS: Record<string, string[]> = {
  "5.3": [
    "Glucose oxygen के साथ टूटता है और energy मिलती है, और पहले pyruvate बनता है cytoplasm में।",
    "फिर muscles में lactic acid बनता है, इसलिए cramp आता है।",
    "आख़िर में carbon dioxide और पानी बनता है mitochondria में।",
  ],
  "5.4": [
    "दिल खून को pump करता है और खून oxygen को haemoglobin से ले जाता है।",
    "पता नहीं।",
    "दिल में चार chambers होते हैं ताकि oxygen वाला खून मिल न जाए।",
  ],
  "5.5": [
    "Kidney खून को filter करती है और urea को urine के through निकालती है।",
    "पौधे waste को पत्तों में store करते हैं जो गिर जाते हैं।",
  ],
  "check:5.3": ["Ethanol और carbon dioxide बनता है।"],
  "check:5.4": ["फिर खाना जड़ तक नहीं पहुँचेगा।"],
  "check:5.5": ["Nephron खून को filter करता है और urea निकालता है।"],
};
