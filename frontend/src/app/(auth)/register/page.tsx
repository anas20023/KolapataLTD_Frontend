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

const registerSchema = z
  .object({
    name: z.string().min(2, "Name must be at least 2 characters."),
    email: z.string().email("Enter a valid email address."),
    password: z.string().min(8, "Password must be at least 8 characters."),
    confirmPassword: z.string(),
  })
  .refine((data) => data.password === data.confirmPassword, {
    message: "Passwords do not match.",
    path: ["confirmPassword"],
  });

type RegisterValues = z.infer<typeof registerSchema>;

export default function RegisterPage() {
  const router = useRouter();
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
  });

  async function onSubmit(values: RegisterValues) {
    setServerError(null);
    const { error } = await authClient.signUp.email({
      name: values.name,
      email: values.email,
      password: values.password,
      callbackURL: "/",
    });

    if (error) {
      setServerError(error.message ?? "Could not create account.");
      return;
    }

    router.push("/");
    router.refresh();
  }

  return (
    <AuthCard
      title="Create account"
      description="Register an operator account for the Kolapata Pay SRE console."
      serverError={serverError}
      submitLabel="Create account"
      submittingLabel="Creating account..."
      isSubmitting={isSubmitting}
      onSubmit={handleSubmit(onSubmit)}
      footerPrompt="Already registered?"
      footerLinkLabel="Sign in"
      footerLinkHref="/login"
    >
      <AuthField id="name" label="Full name" error={errors.name?.message}>
        <Input
          id="name"
          type="text"
          autoComplete="name"
          placeholder="Amina Rahman"
          aria-invalid={Boolean(errors.name)}
          className={authInputClassName}
          {...register("name")}
        />
      </AuthField>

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
          autoComplete="new-password"
          hasError={Boolean(errors.password)}
          registration={register("password")}
        />
      </AuthField>

      <AuthField
        id="confirmPassword"
        label="Confirm password"
        error={errors.confirmPassword?.message}
      >
        <AuthPasswordInput
          id="confirmPassword"
          autoComplete="new-password"
          placeholder="Re-enter your password"
          hasError={Boolean(errors.confirmPassword)}
          registration={register("confirmPassword")}
        />
      </AuthField>
    </AuthCard>
  );
}
