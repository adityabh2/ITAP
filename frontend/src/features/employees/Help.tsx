/** Help & Support for employees: how TALVO examinations work, and who to contact. Static guidance, no fake channels. */
import { Link } from "react-router-dom";
import { Camera, ClipboardCheck, Clock, LifeBuoy, Save, ShieldCheck, Trophy, UserRound } from "lucide-react";
import { Card, CardHeader, PageHeader } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";

const TOPICS = [
  { icon: ClipboardCheck, title: "Taking an examination", points: [
    "Open My Examinations. An examination can be started only while it is open; the Start button appears then.",
    "Every employee receives a different set of questions, in a different order.",
    "You can move between questions freely unless the examination says otherwise.",
  ] },
  { icon: Clock, title: "Time and deadlines", points: [
    "The countdown is kept by the server, not by your computer's clock.",
    "When time runs out the examination is submitted automatically with the answers saved so far. There is no extra time.",
    "Nothing can be changed after submission.",
  ] },
  { icon: Save, title: "Saving and reconnecting", points: [
    "Each answer is saved as you choose it; the screen shows when it is saved.",
    "If the page reloads or the network drops, sign in again and continue: your answers and the remaining time are kept.",
    "The clock keeps running while you are away.",
  ] },
  { icon: Camera, title: "Normal and proctored examinations", points: [
    "A normal examination never asks for your camera or microphone.",
    "A proctored examination shows a privacy notice and asks for your consent, then checks your camera and microphone before it starts.",
    "Leaving the examination tab is recorded. A flag is a prompt for a person to review, never proof of wrongdoing.",
  ] },
  { icon: Trophy, title: "Results and performance", points: [
    "Objective questions are marked automatically. Your result appears under My Results once it is published.",
    "My Performance shows your scores week by week and month by month.",
    "Examinations you have not taken are not counted as zero in your average.",
  ] },
  { icon: ShieldCheck, title: "Your privacy", points: [
    "You see only your own results, answers and records.",
    "Only authorised reviewers can see proctoring evidence, and each viewing is logged.",
  ] },
];

export default function Help() {
  const { me } = useAuth();
  const manager = (me as any)?.manager as string | undefined;
  return (
    <div>
      <PageHeader title="Help & Support" description="How examinations work in TALVO, and who to ask when something goes wrong." />
      <div className="grid gap-4 md:grid-cols-2">
        {TOPICS.map((t, i) => (
          <Card key={t.title} hover className="animate-rise" style={{ animationDelay: `${i * 40}ms` }}>
            <CardHeader title={t.title} icon={<t.icon className="h-4 w-4" />} />
            <ul className="space-y-2 px-5 pb-5 text-sm leading-relaxed text-slate-600">
              {t.points.map((p) => <li key={p} className="flex gap-2"><span aria-hidden className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-accent-500" />{p}</li>)}
            </ul>
          </Card>
        ))}
      </div>
      <Card className="mt-4">
        <CardHeader title="Need more help?" icon={<LifeBuoy className="h-4 w-4" />} />
        <div className="space-y-2 px-5 pb-5 text-sm text-slate-600">
          <p className="flex items-start gap-2"><UserRound aria-hidden className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
            <span>For a problem with an examination, a result or your account, contact {manager ? <>your manager, <strong className="font-semibold text-slate-900">{manager}</strong>,</> : "your manager"} or your TALVO administrator. They can check the examination record and, where the rules allow, reopen an attempt.</span></p>
          <p>If a question looks wrong, use the <em>Flag</em> button beside that question on your result page so it reaches the question reviewers.</p>
          <p>You can change your details and password in <Link to="/my/profile" className="font-medium text-accent-700 hover:underline">Profile</Link>.</p>
        </div>
      </Card>
    </div>
  );
}
