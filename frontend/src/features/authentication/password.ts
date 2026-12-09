/** The password rule the server enforces, checked in the browser first so the message appears before a round trip. */
export const PASSWORD_HINT = "At least 10 characters, with an uppercase letter and a digit.";

/** What is wrong with a new password, or null when it is acceptable. */
export function passwordProblem(next: string, current?: string): string | null {
  if (next.length < 10 || next.toLowerCase() === next || !/\d/.test(next)) return "At least 10 characters, including an uppercase letter and a digit";
  if (current !== undefined && next === current) return "The new password must be different";
  return null;
}

/** 0–4: how many of length, uppercase, digit and extra length/symbol the password has (drives the strength bar only). */
export function passwordStrength(p: string): number {
  if (!p) return 0;
  return [p.length >= 10, p.toLowerCase() !== p, /\d/.test(p), p.length >= 14 || /[^A-Za-z0-9]/.test(p)].filter(Boolean).length;
}
