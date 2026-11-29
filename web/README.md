# web/  (owner: Shubhra)

Vite + React screens on the design kit (bible: `design/masterji/`). UI strings in `src/i18n/`. Shubhra is the only one who adds npm packages, so `package.json` and `package-lock.json` have one writer.

`src/voice/` belongs to Aryaman: screens use it only through the `useViva()` hook.

## Mock build (V1 test, branch `shubhra/web-mock`)
A working web app of the full flow with a **scripted brain**: real mic and live transcript (Chrome speech recognition), Masterji's voice from the browser, questions and verdicts pre-written for Class 10 Science, Chapter 5, Life Processes (topics 5.3 to 5.5).

```
cd web && npm install && npm run dev   # then open http://localhost:5173 in Chrome
```

- Flow: onboarding → home → chapter picker → cover → topic-by-topic viva → re-teach + check → report (parent note inside).
- Hinglish and Hindi show Hindi in Devanagari with English terms in English (codemix, as Sarvam returns it); English mode is English.
- Turn rules match the engine: tap or Space to start/finish, 3 s silence after speech, 90 s cap, 6 s nudge, control words (दोबारा / रुको / बाद में) as whole short turns.
- "Try a sample viva" plays recorded answers with no mic. "Check the word" fires if you say "private" during 5.3 (switch on the cover screen).
- Masterji's voice: every fixed line is pre-rendered to `public/audio/` with the macOS Lekha voice (`node scripts/render-voice.ts`, re-run after editing lines). Chrome's built-in speech engine was unreliable (it can wedge until a browser restart), so it is only a guarded fallback for dynamic text like the parent note.
- `src/mock/` is temporary. Screens use only `useViva()` (`src/viva/`), so Aryaman's WebSocket client replaces the mock without touching screens.
