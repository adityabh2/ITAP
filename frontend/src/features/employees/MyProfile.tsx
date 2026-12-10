import { useState, type FormEvent } from "react";
import { Button, Card, CardHeader, Field, Input, KeyValue, Loading, PageHeader } from "@/components/ui";
import { auth, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { fmtDate } from "@/utils";
import { MyExpertiseCard } from "@/features/expertise/Expertise";

export default function MyProfile() {
  const { me } = useAuth();
  if (!me) return <Loading />;
  return (
    <div>
      <PageHeader title="My profile" description="Your employment details are maintained by HR. Contact your administrator if anything is incorrect." />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Profile" />
          <div className="p-5">
            <KeyValue items={[
              ["Employee ID", me.profile?.employee_code],
              ["Name", me.user.full_name],
              ["E-mail", me.user.email],
              ["Department", me.department],
              ["Designation", me.designation],
              ["Manager", me.manager],
              ["Joining date", me.profile?.joining_date ? fmtDate(me.profile.joining_date) : null],
              ["Organization", me.organization?.name],
            ]} />
          </div>
        </Card>
        <ChangePassword />
        <MyExpertiseCard className="lg:col-span-2" />
      </div>
    </div>
  );
}

function ChangePassword() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const change = useAction((b: any) => post<{ access_token: string }>("/auth/change-password", b), {
    success: "Password changed. Other sessions have been signed out.",
    onSuccess: (r) => {
      // The old token is invalidated server-side; keep this session signed in with the new one.
      auth.set(r.access_token);
      setCurrent(""); setNext(""); setConfirm("");
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const er: Record<string, string> = {};
    if (!current) er.current = "Enter your current password";
    if (next.length < 10 || next.toLowerCase() === next || !/\d/.test(next)) er.next = "At least 10 characters, including an uppercase letter and a digit";
    else if (next === current) er.next = "The new password must be different";
    if (confirm !== next) er.confirm = "Passwords do not match";
    setErrors(er);
    if (!Object.keys(er).length) change.mutate({ current_password: current, new_password: next });
  };
  return (
    <Card>
      <CardHeader title="Change password" description="Changing your password signs out your other sessions." />
      <form className="space-y-4 p-5" onSubmit={submit}>
        <Field label="Current password" error={errors.current}><Input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>
        <Field label="New password" error={errors.next} hint="At least 10 characters, with an uppercase letter and a digit.">
          <Input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
        </Field>
        <Field label="Confirm new password" error={errors.confirm}><Input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} /></Field>
        <div className="flex justify-end"><Button type="submit" loading={change.isPending}>Update password</Button></div>
      </form>
    </Card>
  );
}
