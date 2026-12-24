/** Small pure helpers for topic lists (My Expertise). A topic's identity ignores case and extra spaces. */
export type Topic = { id: number; name: string; people?: number; suggested?: boolean; level?: number | null };

export const MAX_TOPIC_LENGTH = 60;
export const MAX_TOPICS = 50;

export const tidyTopic = (name: string) => name.replace(/\s+/g, " ").trim();
const key = (name: string) => tidyTopic(name).toLowerCase();

export const hasTopic = (list: string[], name: string) => list.some((n) => key(n) === key(name));

/** Adds the topic, or removes it when it is already there. Empty names are ignored. */
export function toggleTopic(list: string[], name: string): string[] {
  const t = tidyTopic(name);
  if (!t) return list;
  return hasTopic(list, t) ? list.filter((n) => key(n) !== key(t)) : [...list, t];
}

/** Why this text cannot be added as a new topic, or null. */
export function topicProblem(list: string[], name: string): string | null {
  const t = tidyTopic(name);
  if (t.length > MAX_TOPIC_LENGTH) return `A topic can be at most ${MAX_TOPIC_LENGTH} characters`;
  if (!hasTopic(list, t) && list.length >= MAX_TOPICS) return `You can list up to ${MAX_TOPICS} topics`;
  return null;
}

export const sameTopics = (a: string[], b: string[]) =>
  a.length === b.length && [...a].map(key).sort().join("\n") === [...b].map(key).sort().join("\n");

/** How well a person says they know a topic. Their own word: a verified level comes from examinations and a reviewer. */
export const LEVELS = [{ value: 1, label: "Basic" }, { value: 2, label: "Good" }, { value: 3, label: "Strong" }] as const;
export type Levels = Record<string, number | null>;
export const levelLabel = (v?: number | null) => LEVELS.find((l) => l.value === v)?.label ?? null;
export const levelsOf = (topics: Topic[]): Levels => Object.fromEntries(topics.map((t) => [t.name, t.level ?? null]));
/** Only the levels of the topics that are still selected, as the server expects them. */
export const levelsFor = (names: string[], levels: Levels): Levels => Object.fromEntries(names.filter((n) => levels[n] != null).map((n) => [n, levels[n]]));
