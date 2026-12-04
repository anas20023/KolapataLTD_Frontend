"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Input } from "@/components/ui/input";
import {
  AuthCard,
  AuthField,
  AuthPasswordInput,
  authInputClassName,
} from "@/features/auth/auth-card";
import { authClient } from "@/lib/auth-client";

const loginSchema = z.object({
  email: z.string().email("Enter a valid email address."),
  password: z.string().min(8, "Password must be at least 8 characters."),
});

type LoginValues = z.infer<typeof loginSchema>;

export default function LoginPage() {
  const router = useRouter();
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
  });

  async function onSubmit(values: LoginValues) {
    setServerError(null);
    const { error } = await authClient.signIn.email({
      email: values.email,
      password: values.password,
      callbackURL: "/",
    });

    if (error) {
      setServerError(error.message ?? "Sign in failed. Check your credentials.");
      return;
    }

    router.push("/");
    router.refresh();
  }

  return (
    <AuthCard
      title="Sign in"
      description="Access the Kolapata Pay SRE incident and remediation console."
      serverError={serverError}
      submitLabel="Sign in"
      submittingLabel="Signing in..."
      isSubmitting={isSubmitting}
      onSubmit={handleSubmit(onSubmit)}
      footerPrompt="Need an operator account?"
      footerLinkLabel="Create account"
      footerLinkHref="/register"
    >
      <AuthField id="email" label="Email" error={errors.email?.message}>
        <Input
          id="email"
          type="email"
          autoComplete="email"
          placeholder="operator@kolapata.local"
          aria-invalid={Boolean(errors.email)}
          className={authInputClassName}
          {...register("email")}
        />
      </AuthField>

      <AuthField id="password" label="Password" error={errors.password?.message}>
        <AuthPasswordInput
          id="password"
          autoComplete="current-password"
          placeholder="Enter your password"
          hasError={Boolean(errors.password)}
          registration={register("password")}
        />
      </AuthField>
    </AuthCard>
  );
}
