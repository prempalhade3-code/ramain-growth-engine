"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useAuth } from "@/lib/auth-context";
import { ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

const signupSchema = z.object({
  full_name: z.string().min(2, "Full name is required"),
  team_name: z.string().min(2, "Team name is required"),
  email: z.string().email("Enter a valid work email"),
  password: z.string().min(8, "Password must be at least 8 characters"),
});

type SignupForm = z.infer<typeof signupSchema>;

export default function SignupPage() {
  const { register: registerUser } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<SignupForm>({
    resolver: zodResolver(signupSchema),
    defaultValues: { team_name: "RamAIn GTM Team" },
  });

  const onSubmit = async (values: SignupForm) => {
    setError(null);
    try {
      await registerUser(values);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Registration failed");
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-background p-4">
      <Card className="w-full max-w-md">
        <CardHeader>
          <div className="mb-2 flex items-center gap-2">
            <div className="flex h-7 w-7 items-center justify-center rounded-md bg-primary text-xs font-bold text-primary-foreground">
              R
            </div>
            <span className="text-sm font-semibold">RamAIn Growth Engine</span>
          </div>
          <CardTitle className="text-lg">Create your GTM workspace</CardTitle>
          <CardDescription>
            Automatically provisions US ICP defaults, 14 CRM stages, and scoring weights.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-3.5">
            {error && (
              <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                {error}
              </div>
            )}
            <div>
              <label className="mb-1 block text-xs font-medium">Full Name</label>
              <Input placeholder="Alex Rivera" {...register("full_name")} />
              {errors.full_name && <p className="mt-1 text-xs text-destructive">{errors.full_name.message}</p>}
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Workspace / Team Name</label>
              <Input placeholder="RamAIn GTM Team" {...register("team_name")} />
              {errors.team_name && <p className="mt-1 text-xs text-destructive">{errors.team_name.message}</p>}
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Work Email</label>
              <Input type="email" placeholder="alex@ramain.ai" {...register("email")} />
              {errors.email && <p className="mt-1 text-xs text-destructive">{errors.email.message}</p>}
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Password</label>
              <Input type="password" placeholder="At least 8 characters" {...register("password")} />
              {errors.password && <p className="mt-1 text-xs text-destructive">{errors.password.message}</p>}
            </div>
            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? "Creating workspace..." : "Create Workspace"}
            </Button>
            <p className="text-center text-xs text-muted-foreground">
              Already have an account?{" "}
              <Link href="/login" className="font-medium text-primary hover:underline">
                Sign in
              </Link>
            </p>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
