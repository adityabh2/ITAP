import { Link } from "react-router-dom";
import { useAuth } from "@/contexts/AuthContext";

/** How many skills are required, leading to the page where they are chosen. None is said in words, not as a zero. */
export function SkillCount({ kind, id, n }: { kind: "department" | "designation"; id: number; n: number }) {
  const { can } = useAuth();
  const text = n ? String(n) : can("skills.manage") ? "Add skills" : "None";
  if (!can("skills.manage", `${kind}s.manage`)) return <>{text}</>;
  return <Link to={`/admin/learning/${kind}-skills?id=${id}`} className="font-medium text-accent-700 hover:underline">{text}</Link>;
}
