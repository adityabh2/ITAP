import { useAuth } from "@/contexts/AuthContext";

/** Where leaving the examination goes. A recruitment candidate has one page and no results pages; see app/routes. */
export function useExamHome() {
  const { me } = useAuth();
  const candidate = !!me?.roles.includes("candidate");
  return { candidate, home: candidate ? "/candidate" : "/my/exams", label: candidate ? "Back to your page" : "My assessments" };
}
