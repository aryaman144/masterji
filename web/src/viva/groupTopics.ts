// D72 splits long units into parts "5.3 (1)", "5.3 (2)". The student sees one topic per unit,
// with one row per part, so a 40-part chapter reads as 12 topics (#6). Owner: Aryaman.
import type { Idea, Topic } from "../content/lifeProcesses";
import { topicFromUnit } from "../voice/liveViva";

export interface ServerIdea { idea_id: string; number: string; label: string }

const unitOf = (number: string) => number.split(" (")[0];

export function groupTopics(ideas: ServerIdea[]): { topics: Topic[]; topicOf: number[] } {
  const topics: Topic[] = [];
  const topicOf: number[] = [];
  for (const i of ideas) {
    const last = topics[topics.length - 1];
    if (last && last.id === unitOf(i.number)) {
      const part: Idea = { ...last.ideas[0], id: i.idea_id, label: `${i.label}, part ${last.ideas.length + 1}` };
      last.ideas.push(part);
    } else {
      topics.push(topicFromUnit(i.idea_id, unitOf(i.number), i.label));
    }
    topicOf.push(topics.length - 1);
  }
  return { topics, topicOf };
}
