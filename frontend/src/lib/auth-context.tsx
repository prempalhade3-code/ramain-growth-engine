"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch, getStoredToken, setStoredToken } from "./api";
import { initPostHog } from "./posthog";
import { isSupabaseConfigured, supabaseClient } from "./supabase";
import type { TokenResponse, User } from "./types";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  authMode: "supabase" | "local_jwt";
  login: (email: string, password: string) => Promise<void>;
  register: (payload: { email: string; password: string; full_name: string; team_name?: string }) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

async function exchangeSupabaseAccessToken(
  accessToken: string,
  extra?: { full_name?: string; team_name?: string }
): Promise<TokenResponse> {
  return apiFetch<TokenResponse>("/auth/supabase/exchange", {
    method: "POST",
    body: JSON.stringify({
      access_token: accessToken,
      full_name: extra?.full_name,
      team_name: extra?.team_name,
    }),
  });
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();
  const authMode: "supabase" | "local_jwt" = isSupabaseConfigured ? "supabase" : "local_jwt";

  const refreshUser = async () => {
    // In Supabase mode, reconcile active browser session and exchange with backend
    if (isSupabaseConfigured && supabaseClient) {
      const token = getStoredToken();
      if (token) {
        try {
          const me = await apiFetch<User>("/auth/me");
          setUser(me);
          setLoading(false);
          return;
        } catch {
          // Attempt silent refresh from Supabase session
        }
      }
      try {
        const { data } = await supabaseClient.auth.getSession();
        let session = data.session;
        if (!session) {
          const refreshed = await supabaseClient.auth.refreshSession();
          session = refreshed.data.session;
        }
        if (session?.access_token) {
          const exchanged = await exchangeSupabaseAccessToken(session.access_token);
          setStoredToken(exchanged.access_token);
          setUser(exchanged.user);
        } else {
          setStoredToken(null);
          setUser(null);
        }
      } catch {
        setStoredToken(null);
        setUser(null);
      } finally {
        setLoading(false);
      }
      return;
    }

    // Local HS256 JWT mode (default when Supabase env vars are not configured)
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await apiFetch<User>("/auth/me");
      setUser(me);
    } catch {
      setStoredToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    initPostHog();
    refreshUser();

    if (isSupabaseConfigured && supabaseClient) {
      const { data: sub } = supabaseClient.auth.onAuthStateChange(async (event, session) => {
        if (event === "SIGNED_OUT") {
          setStoredToken(null);
          setUser(null);
        } else if (event === "TOKEN_REFRESHED" && session?.access_token) {
          try {
            const exchanged = await exchangeSupabaseAccessToken(session.access_token);
            setStoredToken(exchanged.access_token);
            setUser(exchanged.user);
          } catch {
            // Keep state clear if exchange fails
          }
        }
      });
      return () => {
        sub.subscription.unsubscribe();
      };
    }
  }, []);

  const login = async (email: string, password: string) => {
    if (isSupabaseConfigured && supabaseClient) {
      const { data, error } = await supabaseClient.auth.signInWithPassword({ email, password });
      if (error || !data.session?.access_token) {
        throw new Error(error?.message || "Supabase sign-in failed.");
      }
      const res = await exchangeSupabaseAccessToken(data.session.access_token);
      setStoredToken(res.access_token);
      setUser(res.user);
      router.push("/");
      return;
    }

    const res = await apiFetch<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setStoredToken(res.access_token);
    setUser(res.user);
    router.push("/");
  };

  const register = async (payload: {
    email: string;
    password: string;
    full_name: string;
    team_name?: string;
  }) => {
    if (isSupabaseConfigured && supabaseClient) {
      const { data, error } = await supabaseClient.auth.signUp({
        email: payload.email,
        password: payload.password,
        options: {
          data: { full_name: payload.full_name, team_name: payload.team_name },
        },
      });
      if (error) {
        throw new Error(error.message);
      }
      if (!data.session?.access_token) {
        throw new Error("Account created. Please confirm your email address via the verification link before signing in.");
      }
      const res = await exchangeSupabaseAccessToken(data.session.access_token, {
        full_name: payload.full_name,
        team_name: payload.team_name,
      });
      setStoredToken(res.access_token);
      setUser(res.user);
      router.push("/");
      return;
    }

    const res = await apiFetch<TokenResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setStoredToken(res.access_token);
    setUser(res.user);
    router.push("/");
  };

  const logout = async () => {
    if (isSupabaseConfigured && supabaseClient) {
      try {
        await supabaseClient.auth.signOut();
      } catch {
        // Always clear local token even if remote revoke fails
      }
    }
    setStoredToken(null);
    setUser(null);
    router.push("/login");
  };

  return (
    <AuthContext.Provider value={{ user, loading, authMode, login, register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
