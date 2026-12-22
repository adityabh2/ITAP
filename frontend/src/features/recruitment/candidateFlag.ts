/** Remembered in this tab, so a candidate whose session ends returns to the candidate sign-in, not the employees'. */
const KEY = "itap.candidate";
export const rememberCandidate = () => { try { sessionStorage.setItem(KEY, "1"); } catch { /* storage unavailable */ } };
export const forgetCandidate = () => { try { sessionStorage.removeItem(KEY); } catch { /* storage unavailable */ } };
export const wasCandidate = () => { try { return sessionStorage.getItem(KEY) === "1"; } catch { return false; } };
