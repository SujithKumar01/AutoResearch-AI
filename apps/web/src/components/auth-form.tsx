"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, errorMessage } from "@/lib/api/client";
import { ME_KEY } from "@/lib/auth";

const loginSchema = z.object({
  email: z.email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});
const registerSchema = loginSchema.extend({
  display_name: z.string().trim().min(1, "Enter your name.").max(80),
  password: z.string().min(12, "Use at least 12 characters.").max(128),
});
type FormValues = z.infer<typeof registerSchema>;

/** Only same-site relative paths are allowed as a post-login destination (no open redirect). */
function safeNext(next: string | null): string | null {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : null;
}

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const isRegister = mode === "register";
  const router = useRouter();
  const params = useSearchParams();
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<FormValues>({
    resolver: zodResolver((isRegister ? registerSchema : loginSchema) as typeof registerSchema),
    defaultValues: { email: "", password: "", display_name: "" },
  });

  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    try {
      const { data } = isRegister
        ? await api.POST("/api/v1/auth/register", { body: values })
        : await api.POST("/api/v1/auth/login", { body: { email: values.email, password: values.password } });
      qc.setQueryData(ME_KEY, data);
      const first = data?.workspaces[0]?.id;
      router.replace(safeNext(params.get("next")) ?? (first ? `/w/${first}` : "/"));
    } catch (err) {
      setError(errorMessage(err));
    }
  });

  const field = (name: keyof FormValues, label: string, type = "text", autoComplete?: string) => (
    <div className="space-y-1.5">
      <Label htmlFor={name}>{label}</Label>
      <Input id={name} type={type} autoComplete={autoComplete} aria-invalid={!!form.formState.errors[name]}
             {...form.register(name)} />
      {form.formState.errors[name] ? (
        <p className="text-xs text-destructive">{form.formState.errors[name]?.message}</p>
      ) : null}
    </div>
  );

  return (
    <Card className="mx-auto w-full max-w-sm">
      <CardHeader>
        <CardTitle>{isRegister ? "Create your account" : "Sign in"}</CardTitle>
        <CardDescription>
          {isRegister ? "You get a personal workspace straight away." : "Welcome back to AutoResearch AI."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          {isRegister ? field("display_name", "Name", "text", "name") : null}
          {field("email", "Email", "email", "email")}
          {field("password", "Password", "password", isRegister ? "new-password" : "current-password")}
          {isRegister ? (
            <p className="text-xs text-muted-foreground">At least 12 characters. A short phrase works well.</p>
          ) : null}
          {error ? (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          ) : null}
          <Button type="submit" className="w-full" disabled={form.formState.isSubmitting}>
            {form.formState.isSubmitting ? "Please wait…" : isRegister ? "Create account" : "Sign in"}
          </Button>
          <p className="text-center text-sm text-muted-foreground">
            {isRegister ? "Already have an account? " : "New here? "}
            <Link className="underline" href={isRegister ? "/login" : "/register"}>
              {isRegister ? "Sign in" : "Create an account"}
            </Link>
          </p>
        </form>
      </CardContent>
    </Card>
  );
}
