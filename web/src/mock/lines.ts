// Masterji's fixed lines (codemix Hindi and English). Pre-rendered to audio by scripts/render-voice.ts.
import type { L } from "../content/lifeProcesses";

export const LINES = {
  greet: (n: string): L => ({ hi: `नमस्ते${n ? " " + n : ""}! Book बंद करो। हम एक एक topic करके चलेंगे।`, en: `Hello${n ? " " + n : ""}! Close your book. We will go topic by topic.` }),
  nudge: { hi: "कोई बात नहीं, जो याद है वही बोलो।", en: "No problem, just say whatever you remember." },
  empty: { hi: "कुछ सुनाई नहीं दिया। Button दबाकर फिर से बोलो।", en: "I didn't hear anything. Tap the button and speak again." },
  more: { hi: "थोड़ा और खुलकर बताओ।", en: "Tell me a little more." },
  allDone: { hi: "अच्छा, आज के topics हो गए।", en: "Good, that's today's topics." },
  revisit: { hi: "एक idea दोबारा देखते हैं।", en: "Let's look at one idea again." },
  perfect: (n: string): L => ({ hi: `शाबाश${n ? " " + n : ""}! सारे ideas तुमने ख़ुद समझाए।`, en: `Well done${n ? " " + n : ""}! You explained every idea yourself.` }),
  fixed: (n: string): L => ({ hi: `बिल्कुल सही${n ? ", " + n : ""}। ये अब पक्का हो गया।`, en: `Exactly right${n ? ", " + n : ""}. That one is fixed now.` }),
  later: { hi: "कोई बात नहीं। ये अगली बार फिर करेंगे।", en: "No problem. We'll do this one again next time." },
};
