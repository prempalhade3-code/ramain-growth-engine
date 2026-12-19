"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Eye, EyeOff, ShieldCheck } from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import { ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const signupSchema = z.object({
  full_name: z.string().min(2, "Full name is required"),
  team_name: z.string().min(2, "Workspace name is required"),
  email: z.string().email("Enter a valid email address"),
  password: z.string().min(8, "Password must be at least 8 characters"),
});

type SignupForm = z.infer<typeof signupSchema>;

export default function SignupPage() {
  const { register: registerUser } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<SignupForm>({
    resolver: zodResolver(signupSchema),
    defaultValues: { team_name: "RamAIn Team" },
  });

  const onSubmit = async (values: SignupForm) => {
    setError(null);
    try {
      await registerUser(values);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create your workspace. Please try again.");
    }
  };

  return (
    <div className="grid min-h-screen w-full lg:grid-cols-2">
      <div className="hidden flex-col justify-between bg-slate-900 p-12 text-slate-100 lg:flex">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-md bg-primary text-base font-bold text-primary-foreground">
            R
          </div>
          <span className="text-xl font-semibold tracking-tight">RamAIn</span>
        </div>

        <div className="max-w-md space-y-5">
          <h1 className="text-3xl font-semibold leading-tight tracking-tight text-white">
            Set up your sales workspace in minutes.
          </h1>
          <p className="text-base leading-relaxed text-slate-300">
            Organize target accounts, review operational evidence, manage decision-makers, prepare approved outreach, and track your sales pipeline.
          </p>
          <div className="flex items-center gap-2.5 pt-2 text-sm text-slate-300">
            <ShieldCheck className="h-5 w-5 text-slate-400" />
            <span>Isolated workspace with human review required before outreach.</span>
          </div>
        </div>

        <p className="text-sm text-slate-400">RamAIn Workspace</p>
      </div>

      <div className="flex flex-col justify-center bg-card px-6 py-12 sm:px-12 lg:px-16">
        <div className="mx-auto w-full max-w-md space-y-8">
          <div className="space-y-2">
            <div className="mb-6 flex items-center gap-2.5 lg:hidden">
              <div className="flex h-8 w-8 items-center justify-center rounded-md bg-primary text-sm font-bold text-primary-foreground">
                R
              </div>
              <span className="text-lg font-semibold text-foreground">RamAIn</span>
            </div>
            <h2 className="text-[28px] font-semibold tracking-tight text-foreground">Create account</h2>
            <p className="text-[15px] text-muted-foreground">
              Enter your details to create a new RamAIn workspace.
            </p>
          </div>

          <form onSubmit={handleSubmit(onSubmit)} className="space-y-5" noValidate>
            {error && (
              <div
                role="alert"
                className="rounded-md border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
              >
                {error}
              </div>
            )}

            <div className="space-y-2">
              <label htmlFor="signup-name" className="block text-sm font-medium text-foreground">
                Full name
              </label>
              <Input id="signup-name" placeholder="Enter your full name" {...register("full_name")} />
              {errors.full_name && <p className="text-sm text-destructive">{errors.full_name.message}</p>}
            </div>

            <div className="space-y-2">
              <label htmlFor="signup-team" className="block text-sm font-medium text-foreground">
                Workspace name
              </label>
              <Input id="signup-team" placeholder="e.g. Sales Team" {...register("team_name")} />
              {errors.team_name && <p className="text-sm text-destructive">{errors.team_name.message}</p>}
            </div>

            <div className="space-y-2">
              <label htmlFor="signup-email" className="block text-sm font-medium text-foreground">
                Work email
              </label>
              <Input
                id="signup-email"
                type="email"
                autoComplete="email"
                placeholder="name@company.com"
                {...register("email")}
              />
              {errors.email && <p className="text-sm text-destructive">{errors.email.message}</p>}
            </div>

            <div className="space-y-2">
              <label htmlFor="signup-password" className="block text-sm font-medium text-foreground">
                Password
              </label>
              <div className="relative">
                <Input
                  id="signup-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  placeholder="At least 8 characters"
                  className="pr-11"
                  {...register("password")}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              {errors.password && <p className="text-sm text-destructive">{errors.password.message}</p>}
            </div>

            <Button type="submit" size="lg" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? "Creating workspace..." : "Create Account"}
            </Button>
          </form>

          <p className="text-center text-sm text-muted-foreground">
            Already have an account?{" "}
            <Link href="/login" className="font-medium text-primary hover:underline">
              Sign in
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
