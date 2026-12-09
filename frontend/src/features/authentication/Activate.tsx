import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { Button, ErrorBox, Field, Input } from "@/components/ui";
import { post } from "@/services/api-client";
import AuthShell from "@/features/authentication/AuthShell";

const schema = z
  .object({
    password: z.string().min(10, "At least 10 characters").regex(/[A-Z]/, "Include an uppercase letter").regex(/\d/, "Include a digit"),
    confirm: z.string(),
  })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Passwords do not match" });

/** Completes an invitation (set first password) or a password reset using a single-use link. */
export default function Activate({ mode }: { mode: "activation" | "reset" }) {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState(false);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  const title = mode === "activation" ? "Activate your account" : "Choose a new password";

  if (!token) {
    return <AuthShell title={title}><ErrorBox error="This link is incomplete. Open the link from your e-mail again." /></AuthShell>;
  }
  if (done) {
    return (
      <AuthShell title="Password saved" footer={<Link className="font-medium text-accent-700 hover:underline" to="/login">Sign in</Link>}>
        <p className="text-sm text-slate-600">Your password is set. Any other sessions were signed out.</p>
      </AuthShell>
    );
  }
  return (
    <AuthShell title={title} subtitle="Links are single-use and expire.">
      <form className="space-y-4" onSubmit={handleSubmit(async (v) => {
        setError(null);
        try {
          await post("/auth/activate", { token, password: v.password });
          setDone(true);
        } catch (e) {
          setError(e);
        }
      })}>
        <ErrorBox error={error} />
        <Field label="New password" error={formState.errors.password?.message} hint="10+ characters with an uppercase letter and a digit.">
          <Input type="password" autoComplete="new-password" autoFocus {...register("password")} />
        </Field>
        <Field label="Confirm password" error={formState.errors.confirm?.message}>
          <Input type="password" autoComplete="new-password" {...register("confirm")} />
        </Field>
        <Button type="submit" className="w-full" loading={formState.isSubmitting}>Save password</Button>
      </form>
    </AuthShell>
  );
}
