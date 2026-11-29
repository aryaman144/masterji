// Screens talk to the viva only through this hook. Today it drives the scripted MockViva;
// the real build swaps in Aryaman's WebSocket client (web/src/voice/) behind the same shape.
import { useEffect, useRef, useState } from "react";
import { MockViva, type EngineOptions, type VivaState } from "../mock/engine";

export function useViva(opts: EngineOptions | null) {
  const ref = useRef<MockViva | null>(null);
  const [state, setState] = useState<VivaState | null>(null);

  useEffect(() => {
    if (!opts) return;
    const e = new MockViva(opts);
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
    textAnswer: (t: string) => ref.current?.textAnswer(t),
    confirmWord: (yes: boolean) => ref.current?.confirmWord(yes),
  };
}
