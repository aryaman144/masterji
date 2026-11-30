// Pre-renders every fixed Masterji line to audio with macOS `say` (voice: Lekha, hi-IN, female).
// Run: node scripts/render-voice.ts   (Node 23.6+ strips types natively; macOS only)
// Output: public/audio/<hash>.m4a and public/audio/manifest.json { text: file }.
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { LIFE_PROCESSES } from "../src/content/lifeProcesses.ts";
import { LINES } from "../src/mock/lines.ts";

const firstSentence = (t: string) => ((t.match(/^.*?[.।](\s|$)/) || [t])[0]).trim();

const OUT = join(import.meta.dirname, "..", "public", "audio");
mkdirSync(OUT, { recursive: true });

const texts = new Set<string>();
const add = (l: { hi: string; en: string }) => {
  texts.add(l.hi);
  texts.add(l.en);
};
for (const t of LIFE_PROCESSES.topics) {
  add(t.opening);
  add(t.starterCue);
  add(t.closing);
  add(t.reteach.text);
  texts.add(firstSentence(t.reteach.text.hi));
  texts.add(firstSentence(t.reteach.text.en));
  add(t.reteach.check);
  t.ideas.forEach((i) => add(i.followup));
}
for (const v of Object.values(LINES)) add(typeof v === "function" ? v("") : v);

const manifest: Record<string, string> = {};
let made = 0;
for (const text of texts) {
  const file = createHash("sha1").update(text).digest("hex").slice(0, 12) + ".m4a";
  manifest[text] = file;
  const out = join(OUT, file);
  if (existsSync(out)) continue;
  const aiff = out.replace(/\.m4a$/, ".aiff");
  execFileSync("say", ["-v", "Lekha", "-r", "175", "-o", aiff, text]);
  execFileSync("afconvert", ["-f", "m4af", "-d", "aac", aiff, out]);
  rmSync(aiff);
  made++;
}
writeFileSync(join(OUT, "manifest.json"), JSON.stringify(manifest, null, 0));
console.log(`lines: ${texts.size}, newly rendered: ${made}`);
