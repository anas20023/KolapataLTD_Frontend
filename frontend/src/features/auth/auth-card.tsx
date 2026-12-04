"use client";

import { useState } from "react";
import Link from "next/link";
import { AlertTriangle, Eye, EyeOff, Loader2 } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface AuthCardProps {
  title: string;
  description: string;
  serverError: string | null;
  submitLabel: string;
  submittingLabel: string;
  isSubmitting: boolean;
  onSubmit: (e: React.FormEvent<HTMLFormElement>) => void;
  footerPrompt: string;
  footerLinkLabel: string;
  footerLinkHref: string;
  children: React.ReactNode;
}

export function AuthCard({
  title,
  description,
  serverError,
  submitLabel,
  submittingLabel,
  isSubmitting,
  onSubmit,
  footerPrompt,
  footerLinkLabel,
  footerLinkHref,
  children,
}: AuthCardProps) {
  return (
    <Card className="gap-0 border border-border bg-card py-0 shadow-sm ring-0">
      <CardHeader className="space-y-1.5 px-6 pt-6 pb-5">
        <CardTitle className="text-xl font-semibold tracking-tight">
          {title}
        </CardTitle>
        <CardDescription className="text-xs leading-relaxed">
          {description}
        </CardDescription>
      </CardHeader>

      <form onSubmit={onSubmit} noValidate className="flex flex-col">
        <CardContent className="space-y-4 px-6 pb-6">
          {serverError ? (
            <Alert
              variant="destructive"
              className="border-destructive/40 bg-destructive/10"
            >
              <AlertTriangle className="size-4" aria-hidden="true" />
              <AlertDescription className="text-xs leading-relaxed">
                {serverError}
              </AlertDescription>
            </Alert>
          ) : null}

          {children}
        </CardContent>

        <CardFooter className="flex flex-col items-stretch gap-3 border-t border-border bg-muted/40 px-6 py-4">
          <Button type="submit" className="h-9 w-full font-medium" disabled={isSubmitting}>
            {isSubmitting ? (
              <>
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                <span>{submittingLabel}</span>
              </>
            ) : (
              submitLabel
            )}
          </Button>
          <p className="text-center text-xs text-muted-foreground">
            {footerPrompt}{" "}
            <Link
              href={footerLinkHref}
              className="font-medium text-primary underline-offset-4 hover:underline"
            >
              {footerLinkLabel}
            </Link>
          </p>
        </CardFooter>
      </form>
    </Card>
  );
}

export function AuthField({
  id,
  label,
  error,
  children,
}: {
  id: string;
  label: string;
  error?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-xs font-medium text-foreground">
        {label}
      </label>
      {children}
      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}

export const authInputClassName =
  "h-9 border-border bg-background/80 text-sm dark:bg-background/60";

export function AuthPasswordInput({
  id,
  autoComplete,
  placeholder = "Enter at least 8 characters",
  hasError,
  registration,
}: {
  id: string;
  autoComplete: "current-password" | "new-password";
  placeholder?: string;
  hasError?: boolean;
  registration: React.InputHTMLAttributes<HTMLInputElement>;
}) {
  const [visible, setVisible] = useState(false);

  return (
    <div className="relative">
      <Input
        id={id}
        type={visible ? "text" : "password"}
        autoComplete={autoComplete}
        placeholder={placeholder}
        aria-invalid={hasError}
        className={`${authInputClassName} pr-9`}
        {...registration}
      />
      <Button
        type="button"
        variant="ghost"
        size="icon-xs"
        onClick={() => setVisible((prev) => !prev)}
        aria-label={visible ? "Hide password" : "Show password"}
        className="absolute top-1/2 right-1.5 -translate-y-1/2 text-muted-foreground hover:text-foreground"
      >
        {visible ? (
          <EyeOff className="size-3.5" aria-hidden="true" />
        ) : (
          <Eye className="size-3.5" aria-hidden="true" />
        )}
      </Button>
    </div>
  );
}
