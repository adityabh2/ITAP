/** My Expertise as a page of its own: what the person says they work with, kept apart from what their role asks for
 * and from what examinations have shown. */
import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { Card, PageHeader } from "@/components/ui";
import { MyExpertiseCard } from "./Expertise";

export default function MyExpertise() {
  return (
    <div className="space-y-5">
      <PageHeader title="My Expertise" description="What you work with. Examinations use these skills together with the ones your department and designation require." />
      <MyExpertiseCard />
      <Card className="flex flex-wrap items-center gap-3 p-5 text-sm text-slate-600">
        <span className="min-w-0 flex-1">This list is your own statement. What your role requires, and what your results have shown, is on a separate page.</span>
        <Link to="/my/insights/skills" className="inline-flex items-center gap-1 font-semibold text-accent-700 hover:underline">Required and assessed skills <ArrowRight className="h-4 w-4" /></Link>
      </Card>
    </div>
  );
}
