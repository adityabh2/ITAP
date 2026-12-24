/**
 * Employee Enrollment. Employee code and work e-mail are checked against HR's records, a code proves the e-mail, then the person
 * says what they do and which skills they have, and HR decides. Nothing of it needs an account, and nobody is signed in here.
 * The ticket of a started enrollment stays in this tab, so a refresh goes on where it stopped.
 */
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, FileUp, Plus, Search, Send } from "lucide-react";
import { Link } from "react-router-dom";
import { Button, ErrorBox, Field, Input, Loading, Select } from "@/components/ui";
import { FlowSteps } from "@/components/shared/FlowSteps";
import { Logo } from "@/components/shared/Logo";
import { SkillRows } from "@/features/expertise/SkillRows";
import { detailsFor, detailsOf, hasTopic, levelsFor, levelsOf, skillLine, tidyTopic, toggleTopic, topicProblem, type Details, type Levels, type Topic } from "@/features/expertise/topics";
import { api, ApiError, get, post } from "@/services/api-client";
import { BadgeCard } from "./BadgeCard";
import { MISSING, offer, roleProblem, startProblem, STEPS, type EnrollProfile, type Role } from "./enrollModel";

type Options = { allow_self_registration: boolean; require_registration_code: boolean };
type Started = { state: "verify" | "profile" | "waiting"; ticket?: string; email?: string; minutes?: number; status?: string };
const KEY = "itap.enrollment";
const saved = (): string | null => { try { return sessionStorage.getItem(KEY); } catch { return null; } };
const keep = (t: string | null) => { try { if (t) sessionStorage.setItem(KEY, t); else sessionStorage.removeItem(KEY); } catch { /* storage unavailable: a refresh starts again */ } };
const ended = (e: unknown) => e instanceof ApiError && e.code === "enrollment_ended";

export default function Enroll() {
  const opts = useQuery({ queryKey: ["registration-options"], queryFn: () => get<Options>("/auth/registration-options") });
  const [step, setStep] = useState(0);
  const [reached, setReached] = useState(0);
  const [ticket, setTicket] = useState<string | null>(null);
  const [first, setFirst] = useState({ code: "", email: "", org: "" });
  const [profile, setProfile] = useState<EnrollProfile | null>(null);
  const [role, setRole] = useState<Role>({ full_name: "", department: "", designation: "", new_designation: "" });
  const [skills, setSkills] = useState<string[]>([]);
  const [levels, setLevels] = useState<Levels>({});
  const [details, setDetails] = useState<Details>({});
  const [sent, setSent] = useState<"pending" | "active" | "waiting" | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [resuming, setResuming] = useState(() => !!saved());
  const go = (n: number) => { setStep(n); setReached((r) => Math.max(r, n)); };

  const load = async (t: string) => {
    const p = await post<EnrollProfile>("/auth/enroll/profile", { ticket: t });
    keep(t); setTicket(t); setProfile(p);
    setFirst((f) => ({ ...f, code: p.employee_code, email: p.email }));
    setRole((r) => ({ full_name: p.known.full_name ?? r.full_name, department: p.known.department_id ? String(p.known.department_id) : r.department, designation: p.known.designation_id ? String(p.known.designation_id) : r.designation, new_designation: r.new_designation }));
    setSkills((s) => (s.length ? s : p.topics.map((x) => x.name)));
    setLevels((l) => ({ ...levelsOf(p.topics as Topic[]), ...l })); setDetails((d) => ({ ...detailsOf(p.topics as Topic[]), ...d }));
    go(2);
  };
  const restart = (why?: string) => { keep(null); setTicket(null); setProfile(null); setReached(0); setStep(0); setNotice(why ?? null); };
  const once = useRef(false);
  useEffect(() => {
    const t = saved();
    if (!t || once.current) return;
    once.current = true;
    load(t).catch(() => keep(null)).finally(() => setResuming(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const begin = useMutation({
    mutationFn: (exception: boolean) => post<Started>("/auth/enroll/start", { employee_code: first.code.trim(), email: first.email.trim(), registration_code: first.org.trim() || null, exception }),
    onSuccess: async (r) => {
      setNotice(null);
      if (r.state === "waiting") return setSent("waiting");
      keep(r.ticket!); setTicket(r.ticket!);
      if (r.state === "verify") return go(1);
      await load(r.ticket!);
    },
  });
  const finish = useMutation({
    mutationFn: () => post<{ status: "pending" | "active" }>("/auth/enroll/finish", {
      ticket, full_name: role.full_name.trim(), department_id: role.department ? Number(role.department) : null,
      designation_id: role.designation && role.designation !== MISSING ? Number(role.designation) : null, new_designation: role.designation === MISSING ? role.new_designation.trim() : null,
      topics: skills, levels: levelsFor(skills, levels), details: detailsFor(skills, details),
    }),
    onSuccess: (r) => { keep(null); setSent(r.status); },
    onError: (e) => { if (ended(e)) restart("That took longer than two hours, so please start again."); },
  });

  const named = (list: { id: number; name: string }[] | undefined, id: string) => list?.find((x) => String(x.id) === id)?.name;
  const badge = <BadgeCard name={role.full_name} code={first.code} department={named(profile?.departments, role.department)} designation={role.designation === MISSING ? role.new_designation : named(profile?.designations, role.designation)}
    skills={skills} verified={profile?.email_verified} flipped={!!sent} active={sent === "active"} />;

  if (opts.isLoading || resuming) return <Frame><Loading /></Frame>;
  if (opts.error) return <Frame><ErrorBox error={opts.error} onRetry={() => opts.refetch()} /></Frame>;
  if (!opts.data?.allow_self_registration) return <Frame><h1>Enrollment is closed</h1><p className="mt-2 text-sm text-slate-600">HR adds employees here directly. Ask your HR team for an invitation e-mail.</p></Frame>;
  if (sent) {
    return (
      <Frame side={badge}>
        <div role="status">
          <h1>{sent === "active" ? "Your account is active" : sent === "waiting" ? "HR already has your enrollment" : "Sent to HR"}</h1>
          <p className="mt-3 text-[15px] leading-relaxed text-slate-600">{sent === "active"
            ? <>Your sign-in details are on their way to <b className="font-medium text-slate-900">{first.email.trim()}</b>.</>
            : <>Once it is approved, your sign-in details go to <b className="font-medium text-slate-900">{first.email.trim()}</b>. If HR needs something else, they write to the same address.</>}</p>
          {sent !== "active" && <ol className="mt-6 flex flex-wrap items-center gap-2 text-sm">{["Submitted", "Under review", "Approved", "Active"].map((s, i) => <li key={s} className={`rounded-full border px-3 py-1 ${i === 0 ? "border-transparent bg-accent-600 font-medium text-white" : "border-slate-200 text-slate-600"}`}>{s}</li>)}</ol>}
          <Button asChild size="lg" className="mt-8"><Link to="/login">Go to sign in</Link></Button>
        </div>
      </Frame>
    );
  }
  return (
    <Frame side={badge} steps={<FlowSteps steps={STEPS} current={step} reached={profile ? Math.max(reached, 2) : reached} onStep={(i) => { if (i >= 2 && profile) setStep(i); else if (i < step && !profile) setStep(i); }} />}>
      <div key={step} className="flow-body">
        {step === 0 && <StepCode f={first} setF={(v) => { setFirst(v); begin.reset(); }} needsOrg={opts.data.require_registration_code} notice={notice} begin={begin} />}
        {step === 1 && ticket && <StepVerify ticket={ticket} email={first.email.trim()} onDone={() => load(ticket)} onRestart={restart} />}
        {step === 2 && profile && <StepRole p={profile} role={role} setRole={setRole} onNext={() => go(3)} />}
        {step === 3 && profile && <StepSkills p={profile} ticket={ticket!} skills={skills} setSkills={setSkills} levels={levels} setLevels={setLevels} details={details} setDetails={setDetails} onBack={() => setStep(2)} onNext={() => go(4)} />}
        {step === 4 && profile && (
          <div>
            <h1>Is this right?</h1>
            <dl className="mt-6 divide-y divide-slate-100 rounded-control border border-slate-200 text-sm">
              <Line label="Name" onEdit={() => setStep(2)}>{role.full_name}</Line>
              <Line label="Work e-mail">{profile.email}{profile.email_verified ? "" : " (HR will confirm it)"}</Line>
              <Line label="Employee code">{profile.employee_code}{profile.on_roster ? "" : " (HR will confirm it)"}</Line>
              <Line label="Role" onEdit={() => setStep(2)}>{[role.designation === MISSING ? `${role.new_designation} (new, HR decides)` : named(profile.designations, role.designation), named(profile.departments, role.department)].filter(Boolean).join(", ") || "Not set"}</Line>
              <Line label="Skills" onEdit={() => setStep(3)}><ul className="space-y-0.5">{skills.map((s) => { const l = skillLine({ level: levels[s], years: details[s]?.years }); return <li key={s}>{s}{l && <span className="text-slate-500"> · {l}</span>}</li>; })}</ul></Line>
            </dl>
            <div className="mt-4"><ErrorBox error={finish.error && !ended(finish.error) ? finish.error : null} /></div>
            <Buttons onBack={() => setStep(3)}><Button size="lg" loading={finish.isPending} onClick={() => finish.mutate()}><Send className="h-4 w-4" aria-hidden /> Send to HR</Button></Buttons>
          </div>
        )}
      </div>
    </Frame>
  );
}

function Frame({ children, side, steps }: { children: ReactNode; side?: ReactNode; steps?: ReactNode }) {
  return (
    <div className="enroll min-h-screen">
      <header className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-5 sm:px-8"><Logo tone="light" animated />
        <Link to="/login" className="text-sm font-medium text-slate-600 hover:text-slate-900">Back to sign in</Link></header>
      <main className="mx-auto grid max-w-6xl gap-10 px-5 pb-16 sm:px-8 lg:grid-cols-[minmax(0,1fr)_300px] lg:gap-16">
        <div className="min-w-0 max-w-2xl">{steps && <div className="mb-8 mt-2">{steps}</div>}{children}</div>
        {side && <div className="hidden lg:block"><div className="sticky top-10">{side}</div></div>}
      </main>
    </div>
  );
}

function Line({ label, children, onEdit }: { label: string; children: ReactNode; onEdit?: () => void }) {
  return <div className="flex items-start gap-4 px-4 py-3"><dt className="w-28 shrink-0 text-slate-500">{label}</dt><dd className="min-w-0 flex-1 break-words font-medium text-slate-900">{children}</dd>
    {onEdit && <dd><button type="button" className="text-sm font-medium text-accent-700 hover:underline" onClick={onEdit} aria-label={`Change ${label.toLowerCase()}`}>Change</button></dd>}</div>;
}
const Buttons = ({ onBack, children }: { onBack?: () => void; children: ReactNode }) => (
  <div className="mt-8 flex items-center justify-between gap-3">{onBack ? <Button type="button" variant="ghost" onClick={onBack}><ArrowLeft className="h-4 w-4" aria-hidden /> Back</Button> : <span />}{children}</div>
);

function StepCode({ f, setF, needsOrg, notice, begin }: { f: { code: string; email: string; org: string }; setF: (f: { code: string; email: string; org: string }) => void; needsOrg: boolean; notice: string | null;
  begin: { mutate: (exception: boolean) => void; isPending: boolean; error: unknown; variables?: boolean } }) {
  const [tried, setTried] = useState(false);
  const p = tried ? startProblem(f, needsOrg) : {};
  const code = begin.error instanceof ApiError ? begin.error.code : undefined;
  const submit = (e: FormEvent) => { e.preventDefault(); setTried(true); if (!Object.keys(startProblem(f, needsOrg)).length) begin.mutate(false); };
  return (
    <form onSubmit={submit} noValidate>
      <h1>Employee Enrollment</h1>
      <p className="mt-2 text-[15px] text-slate-600">Your employee code is in your joining letter. We check it with HR's records.</p>
      {notice && <p role="status" className="mt-4 rounded-control border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">{notice}</p>}
      <div className="mt-7 max-w-md space-y-5">
        <Field label="Employee code" error={p.code}><Input autoFocus autoCapitalize="characters" spellCheck={false} maxLength={64} value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} /></Field>
        <Field label="Work e-mail" error={p.email}><Input type="email" autoComplete="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        {needsOrg && <Field label="Organisation code" hint="Your HR team has it." error={p.org}><Input value={f.org} onChange={(e) => setF({ ...f, org: e.target.value })} /></Field>}
        <ErrorBox error={begin.error} />
        {code === "not_on_record" && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-slate-200 px-4 py-3">
            <p className="text-sm text-slate-700">Sure they are right? HR can check it for you.</p>
            <Button type="button" variant="secondary" size="sm" loading={begin.isPending && begin.variables} onClick={() => begin.mutate(true)}>Ask HR to check</Button>
          </div>
        )}
        {code === "has_account" && <Button asChild variant="secondary"><Link to="/login">Go to sign in</Link></Button>}
      </div>
      <Buttons><Button type="submit" size="lg" loading={begin.isPending && !begin.variables}>Continue <ArrowRight className="h-4 w-4" aria-hidden /></Button></Buttons>
    </form>
  );
}

function StepVerify({ ticket, email, onDone, onRestart }: { ticket: string; email: string; onDone: () => Promise<void>; onRestart: (why?: string) => void }) {
  const [code, setCode] = useState("");
  const [wait, setWait] = useState(30);
  useEffect(() => { if (wait <= 0) return; const t = setTimeout(() => setWait(wait - 1), 1000); return () => clearTimeout(t); }, [wait]);
  const fail = (e: unknown) => { if (ended(e)) onRestart("That enrollment has ended. Please start again."); };
  const check = useMutation({ mutationFn: async (c: string) => { await post("/auth/enroll/verify", { ticket, code: c }); await onDone(); }, onError: (e) => { setCode(""); fail(e); } });
  const again = useMutation({ mutationFn: () => post("/auth/enroll/resend", { ticket }), onSuccess: () => { setWait(60); check.reset(); }, onError: fail });
  const type = (v: string) => { const d = v.replace(/\D/g, "").slice(0, 6); setCode(d); if (d.length === 6 && !check.isPending) check.mutate(d); };
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (code.length === 6) check.mutate(code); }}>
      <h1>Check your e-mail</h1>
      <p className="mt-2 text-[15px] text-slate-600">We sent six digits to <b className="font-medium text-slate-900">{email}</b>. They work for 10 minutes.</p>
      <div className="mt-7 max-w-md space-y-4">
        <label className="otp" data-busy={check.isPending || undefined}>
          <span className="sr-only">Six-digit code</span>
          <input autoFocus inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => type(e.target.value)} disabled={check.isPending} />
          {Array.from({ length: 6 }, (_, i) => <span key={i} aria-hidden className="otp-box" data-on={i === code.length || undefined} data-full={!!code[i] || undefined}>{code[i] ?? ""}</span>)}
        </label>
        <ErrorBox error={check.error ?? again.error} />
        <p className="text-sm text-slate-600">{again.isSuccess && wait > 0 ? "A new code is on its way. " : "Nothing arrived? "}
          <button type="button" className="font-medium text-accent-700 hover:underline disabled:text-slate-500 disabled:no-underline" disabled={wait > 0 || again.isPending} onClick={() => again.mutate()}>{wait > 0 ? `Send again in ${wait} s` : "Send a new code"}</button></p>
      </div>
      <Buttons onBack={() => onRestart()}><Button type="submit" size="lg" loading={check.isPending} disabled={code.length < 6}>Continue <ArrowRight className="h-4 w-4" aria-hidden /></Button></Buttons>
    </form>
  );
}

function StepRole({ p, role, setRole, onNext }: { p: EnrollProfile; role: Role; setRole: (r: Role) => void; onNext: () => void }) {
  const [tried, setTried] = useState(false);
  const er = tried ? roleProblem(role, p) : {};
  const byHr = p.known.department_id || p.known.designation_id || (p.known.full_name && p.on_roster);
  return (
    <form noValidate onSubmit={(e) => { e.preventDefault(); setTried(true); if (!Object.keys(roleProblem(role, p)).length) onNext(); }}>
      <h1>What do you do here?</h1>
      {byHr ? <p className="mt-2 text-[15px] text-slate-600">HR already filled in part of this. Those fields are locked.</p> : null}
      {!p.on_roster && <p className="mt-4 rounded-control border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">Your code is not in HR's records yet, so HR will check it before letting you in.</p>}
      <div className="mt-7 max-w-md space-y-5">
        <Field label="Full name" error={er.full_name}><Input autoComplete="name" value={role.full_name} disabled={!!p.known.full_name && p.on_roster} onChange={(e) => setRole({ ...role, full_name: e.target.value })} /></Field>
        {p.departments.length > 0 && <Field label="Department" error={er.department}><Select value={role.department} disabled={!!p.known.department_id} onChange={(e) => setRole({ ...role, department: e.target.value })}>
          <option value="">Choose your department</option>{p.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</Select></Field>}
        <Field label="Designation" error={role.designation === MISSING ? undefined : er.designation}><Select value={role.designation} disabled={!!p.known.designation_id} onChange={(e) => setRole({ ...role, designation: e.target.value })}>
          <option value="">Choose your designation</option>{p.designations.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}<option value={MISSING}>Mine is not in this list</option></Select></Field>
        {role.designation === MISSING && <div className="flow-body"><Field label="Your designation" hint="HR decides whether to add it." error={er.designation}><Input autoFocus maxLength={150} value={role.new_designation} onChange={(e) => setRole({ ...role, new_designation: e.target.value })} /></Field></div>}
      </div>
      <Buttons><Button type="submit" size="lg">Continue <ArrowRight className="h-4 w-4" aria-hidden /></Button></Buttons>
    </form>
  );
}

function StepSkills({ p, ticket, skills, setSkills, levels, setLevels, details, setDetails, onBack, onNext }: {
  p: EnrollProfile; ticket: string; skills: string[]; setSkills: (s: string[]) => void; levels: Levels; setLevels: (l: Levels) => void; details: Details; setDetails: (d: Details) => void; onBack: () => void; onNext: () => void;
}) {
  const [text, setText] = useState("");
  const [tried, setTried] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const read = useMutation({ mutationFn: (f: File) => { const form = new FormData(); form.append("ticket", ticket); form.append("file", f); return api<{ skills: { name: string }[] }>("/auth/enroll/resume", { form }); } });
  const typed = tidyTopic(text);
  const problem = typed ? topicProblem(skills, typed) : null;
  const shown = offer(p.skills, skills, text);
  const exact = p.skills.find((s) => s.toLowerCase() === typed.toLowerCase());
  const add = (n: string) => { if (!topicProblem(skills, n) && !hasTopic(skills, n)) setSkills([...skills, n]); };
  const enter = () => { if (!typed || problem) return; add(exact ?? typed); setText(""); };
  const fromResume = (read.data?.skills ?? []).map((s) => s.name).filter((n) => !hasTopic(skills, n));
  return (
    <div>
      <h1>Which skills do you work with?</h1>
      <p className="mt-2 text-[15px] text-slate-600">Your examinations are built from these. You can change them later.</p>
      <div className="mt-6 space-y-5">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-slate-400" aria-hidden />
          <Input autoFocus className="min-h-[46px] pl-9" placeholder="Search, or type a skill and press Enter" maxLength={60} aria-label="Search skills" value={text}
            onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); enter(); } }} />
        </div>
        {problem && <p role="alert" className="text-sm text-red-600">{problem}</p>}
        <div className="flex flex-wrap gap-1.5">
          {shown.map((n) => <button key={n} type="button" onClick={() => { add(n); if (typed) setText(""); }} className="skill-pick"><Plus aria-hidden className="h-3 w-3" />{n}</button>)}
          {typed && !exact && !problem && !hasTopic(skills, typed) && <button type="button" onClick={enter} className="skill-pick skill-new"><Plus aria-hidden className="h-3 w-3" />Suggest “{typed}”</button>}
        </div>
        {p.resume && (
          <div className="flex flex-wrap items-center gap-3 rounded-control border border-dashed border-slate-300 px-4 py-3">
            <p className="min-w-0 flex-1 text-sm text-slate-600">Have a resume? TALVO can pick the skills out of it. The file is not kept.</p>
            <input ref={file} type="file" accept=".pdf,.docx" className="sr-only" aria-label="Resume" tabIndex={-1} onChange={(e) => { const f = e.target.files?.[0]; if (f) read.mutate(f); e.target.value = ""; }} />
            <Button type="button" size="sm" variant="secondary" loading={read.isPending} onClick={() => file.current?.click()}><FileUp className="h-4 w-4" aria-hidden /> Read my resume</Button>
            {read.isSuccess && (fromResume.length ? <div className="flex w-full flex-wrap gap-1.5">{fromResume.map((n) => <button key={n} type="button" className="skill-pick" onClick={() => add(n)}><Plus aria-hidden className="h-3 w-3" />{n}</button>)}</div>
              : <p role="status" className="w-full text-sm text-slate-600">{read.data.skills.length ? "You already added everything it mentions." : "It mentions no skill from the list."}</p>)}
            {read.error && <div className="w-full"><ErrorBox error={read.error} /></div>}
          </div>
        )}
        {skills.length > 0 && <SkillRows selected={skills} levels={levels} onLevels={setLevels} details={details} onDetails={setDetails} onRemove={(n) => setSkills(toggleTopic(skills, n))} />}
        {tried && !skills.length && <p role="alert" className="text-sm font-medium text-red-600">Add at least one skill</p>}
      </div>
      <Buttons onBack={onBack}><Button size="lg" onClick={() => { setTried(true); if (skills.length) onNext(); }}>Continue <ArrowRight className="h-4 w-4" aria-hidden /></Button></Buttons>
    </div>
  );
}
