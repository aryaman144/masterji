// Rushil's /api/data routes for onboarding and the picker. Owner: Shubhra (Aryaman drafted).
// No content DB on the server (laptop, keyless gate) -> empty lists -> the built-in demo chapter.
import { LIFE_PROCESSES, type Chapter } from "../content/lifeProcesses";
import { topicFromUnit } from "../voice/liveViva";

export interface Facets { boards: string[]; options: { class: number; medium: string; subject: string; chapters: number; ready: number }[] }
export interface CatalogueRow {
  chapter_id: string; chapter_no: number; chapter_title: string; book_title: string;
  class: number; medium: string; subject: string; sections: number;
  availability: "ready" | "coming_soon"; reason: string;
  fallback?: boolean; // Q7: NCERT rows shown because this board has no books yet
}

async function json<T>(url: string, fallback: T): Promise<T> {
  try {
    const r = await fetch(url);
    return r.ok ? ((await r.json()) as T) : fallback;
  } catch {
    return fallback;
  }
}

export const getFacets = () => json<Facets>("/api/data/facets", { boards: [], options: [] });

export async function getCatalogue(q: { board: string; classLevel: number; medium: string; subject: string }): Promise<CatalogueRow[]> {
  const p = new URLSearchParams({ board: q.board, class_level: String(q.classLevel), medium: q.medium, subject: q.subject });
  const rows = await json<CatalogueRow[]>(`/api/data/catalogue?${p}`, []);
  if (rows.length) return rows;
  // Empty because this board/class has no books yet, or because the server has no content DB at all.
  // Only the second case falls back to the demo chapter.
  if ((await getFacets()).options.length) return [];
  return [{ // D71: the demo chapter is always startable when the server has no content DB
    chapter_id: LIFE_PROCESSES.id, chapter_no: LIFE_PROCESSES.number, chapter_title: LIFE_PROCESSES.title,
    book_title: "Science", class: 10, medium: "English", subject: "Science", sections: LIFE_PROCESSES.topics.length,
    availability: "ready", reason: "",
  }];
}

export async function getChapter(id: string): Promise<Chapter | null> {
  const c = await json<any>(`/api/data/chapters/${encodeURIComponent(id)}`, null);
  if (!c) return id === LIFE_PROCESSES.id ? LIFE_PROCESSES : null; // D71 demo fallback
  const code = String(c.chapter_id).split(":").pop();
  return {
    id: c.chapter_id, number: c.chapter_no, title: c.chapter_title, titleHi: c.chapter_title,
    subject: c.subject,
    topics: (c.units as { number: string; title: string }[]).map((u) => topicFromUnit(`${code}-${u.number}`, u.number, u.title)),
  };
}
