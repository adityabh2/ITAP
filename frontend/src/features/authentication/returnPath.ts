/** Where to go after signing in: a page of this application, never another site ("//host" and "/\\host" leave it). */
export function returnPath(from: unknown): string {
  return typeof from === "string" && /^\/(?![/\\])/.test(from) && !/[\\\u0000-\u001f]/.test(from) ? from : "/";
}
