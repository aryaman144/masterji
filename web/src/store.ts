// Device-local profiles and progress (no login in V1). Wrapped in try/catch for private windows.
import type { TalkLanguage } from "./mock/speech";

export interface Profile {
  id: string;
  name: string;
  klass: string;
  board: string;
  medium: string;
  talk: TalkLanguage;
}

export interface Progress {
  chapterId: string;
  nextTopic: string;
  gaps: string[]; // idea labels still to practise
  days: number;
  lastDate: string;
}

export interface Store {
  consent: boolean;
  profiles: Profile[];
  activeId: string | null;
  progress: Record<string, Progress>; // by profile id
  muted: boolean;
  confirmEnabled: boolean;
}

const KEY = "masterji.v1";
const EMPTY: Store = { consent: false, profiles: [], activeId: null, progress: {}, muted: false, confirmEnabled: true };

export function load(): Store {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? { ...EMPTY, ...JSON.parse(raw) } : EMPTY;
  } catch {
    return EMPTY;
  }
}

export function save(s: Store) {
  try {
    localStorage.setItem(KEY, JSON.stringify(s));
  } catch {
    /* ignore */
  }
}

export function resetAll() {
  try {
    localStorage.removeItem(KEY);
  } catch {
    /* ignore */
  }
}
