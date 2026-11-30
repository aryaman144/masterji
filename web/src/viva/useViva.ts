// Screens talk to the viva only through this hook. The sample and quick runs drive the scripted
// MockViva (client-only, D69); every real viva uses Aryaman's WebSocket client (web/src/voice/).
import { useEffect, useRef, useState } from "react";
import { MockViva, type EngineOptions, type VivaState } from "../mock/engine";
import { LiveViva, type LiveOptions } from "../voice/liveViva";

export function useViva(opts: EngineOptions | LiveOptions | null) {
  const ref = useRef<MockViva | LiveViva | null>(null);
  const [state, setState] = useState<VivaState | null>(null);

  useEffect(() => {
    if (!opts) return;
    const e = opts.sample || !("chapterId" in opts) ? new MockViva(opts) : new LiveViva(opts);
    ref.current = e;
    const unsub = e.subscribe(setState);
    e.begin();
    return () => {
      unsub();
      e.destroy();
      ref.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opts]);

  return {
    state,
    tapStart: () => ref.current?.tapStart(),
    tapFinish: () => ref.current?.tapFinish(),
    interrupt: () => ref.current?.interrupt(),
    finishNow: () => ref.current?.finishNow(),
    textAnswer: (t: string) => ref.current?.textAnswer(t),
    confirmWord: (yes: boolean) => ref.current?.confirmWord(yes),
  };
}
