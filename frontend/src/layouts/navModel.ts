/** Sidebar model (design 2026-12-08 §1): one list, no workspace switch, no section headings. Administrators' own
 * pages fold into a single "Me" group at the bottom that is open only while one of those pages is shown. */
type Entry = { to: string; hidden?: boolean };

export type NavModel<E> = { main: E[]; me: E[]; meOpen: boolean };

export function isMyPath(path: string) {
  return path === "/my" || path.startsWith("/my/");
}

export function buildNav<E extends Entry>(main: E[], my: E[], path: string, visible: (e: E) => boolean,
  withMe: boolean): NavModel<E> {
  const keep = (list: E[]) => list.filter((e) => !e.hidden && visible(e));
  const me = withMe ? keep(my) : [];
  return { main: keep(main), me, meOpen: me.length > 0 && isMyPath(path) };
}
