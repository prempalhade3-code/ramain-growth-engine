"use client";

import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save, UserPlus } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select, Textarea } from "@/components/ui/input";

interface ScoringConfig {
  weight_repetitive_workflows: number;
  weight_multiple_systems: number;
  weight_operational_hiring: number;
  weight_industry_relevance: number;
  weight_workflow_volume: number;
  weight_decision_maker: number;
  high_priority_threshold: number;
  medium_priority_threshold: number;
}

interface ICPConfig {
  name: string;
  target_countries: string[];
  target_industries: Array<Record<string, unknown>>;
  target_company_sizes: string[];
  target_workflows: string[];
  target_titles: string[];
  keywords: string[];
  notes?: string | null;
}

interface TeamMember {
  id: string;
  email: string;
  full_name: string;
  role: string;
}

interface NotifPrefs {
  notification_email?: string | null;
  notify_on_qualified: boolean;
  notify_on_reply: boolean;
  notify_on_follow_up_due: boolean;
  notify_on_integration_error: boolean;
}

export default function SettingsPage() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: scoring } = useQuery({
    queryKey: ["scoring-config"],
    queryFn: () => apiFetch<ScoringConfig>("/auth/scoring-config"),
  });

  const { data: icp } = useQuery({
    queryKey: ["icp-config"],
    queryFn: () => apiFetch<ICPConfig>("/auth/icp"),
  });

  const { data: members } = useQuery({
    queryKey: ["team-members"],
    queryFn: () => apiFetch<TeamMember[]>("/auth/team/members"),
  });

  const { data: notifPrefsData } = useQuery({
    queryKey: ["notif-prefs"],
    queryFn: () => apiFetch<NotifPrefs>("/auth/notifications/prefs"),
  });

  const [weights, setWeights] = useState<ScoringConfig | null>(null);
  const [countriesText, setCountriesText] = useState("");
  const [workflowsText, setWorkflowsText] = useState("");
  const [keywordsText, setKeywordsText] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteName, setInviteName] = useState("");
  const [inviteRole, setInviteRole] = useState("sdr");
  const [notifPrefs, setNotifPrefs] = useState<NotifPrefs | null>(null);

  useEffect(() => {
    if (notifPrefsData) setNotifPrefs(notifPrefsData);
  }, [notifPrefsData]);

  const saveNotifPrefs = useMutation({
    mutationFn: () => apiFetch("/auth/notifications/prefs", { method: "PUT", body: JSON.stringify(notifPrefs) }),
    onSuccess: () => {
      setErrorMsg(null);
      setNotice("Notification preferences saved.");
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const updateMemberRole = useMutation({
    mutationFn: ({ id, role }: { id: string; role: string }) =>
      apiFetch(`/auth/team/members/${id}/role`, { method: "PATCH", body: JSON.stringify({ role }) }),
    onSuccess: () => {
      setNotice("Member role updated.");
      qc.invalidateQueries({ queryKey: ["team-members"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  useEffect(() => {
    if (scoring) setWeights(scoring);
  }, [scoring]);

  useEffect(() => {
    if (icp) {
      setCountriesText(icp.target_countries.join(", "));
      setWorkflowsText(icp.target_workflows.join("\n"));
      setKeywordsText(icp.keywords.join(", "));
    }
  }, [icp]);

  const saveWeights = useMutation({
    mutationFn: () => apiFetch("/auth/scoring-config", { method: "PUT", body: JSON.stringify(weights) }),
    onSuccess: () => {
      setErrorMsg(null);
      setNotice("Lead scoring weights updated.");
      qc.invalidateQueries({ queryKey: ["scoring-config"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const saveIcp = useMutation({
    mutationFn: () =>
      apiFetch("/auth/icp", {
        method: "PUT",
        body: JSON.stringify({
          ...icp,
          target_countries: countriesText.split(",").map((s) => s.trim()).filter(Boolean),
          target_workflows: workflowsText.split("\n").map((s) => s.trim()).filter(Boolean),
          keywords: keywordsText.split(",").map((s) => s.trim()).filter(Boolean),
        }),
      }),
    onSuccess: () => {
      setErrorMsg(null);
      setNotice("ICP configuration saved.");
      qc.invalidateQueries({ queryKey: ["icp-config"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const inviteMember = useMutation({
    mutationFn: () =>
      apiFetch("/auth/team/invite", {
        method: "POST",
        body: JSON.stringify({ email: inviteEmail, full_name: inviteName, role: inviteRole }),
      }),
    onSuccess: () => {
      setErrorMsg(null);
      setNotice("Team member added.");
      setInviteEmail("");
      setInviteName("");
      qc.invalidateQueries({ queryKey: ["team-members"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  return (
    <AppShell title="Workspace Settings" subtitle="Configure ICP criteria, scoring weights, team permissions, and notifications">
      <div className="space-y-6">
        {notice && (
          <div className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-800">
            {notice}
          </div>
        )}
        {errorMsg && (
          <div className="rounded-md border border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-700">
            {errorMsg}
          </div>
        )}

        <div className="grid gap-4 lg:grid-cols-2">
          {/* Scoring Weights */}
          <Card>
            <CardHeader>
              <CardTitle>Lead Scoring Weights (Must sum to 100)</CardTitle>
              <CardDescription>Customize how RamAIn prioritizes operational signals</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              {weights && (
                <>
                  {(
                    [
                      ["weight_repetitive_workflows", "Repetitive manual workflows"],
                      ["weight_multiple_systems", "Multiple software systems / portals"],
                      ["weight_operational_hiring", "Relevant operational hiring"],
                      ["weight_industry_relevance", "Industry relevance"],
                      ["weight_workflow_volume", "Potential workflow volume"],
                      ["weight_decision_maker", "Decision-maker identified"],
                    ] as const
                  ).map(([key, label]) => (
                    <div key={key} className="flex items-center justify-between gap-4">
                      <label>{label}</label>
                      <Input
                        type="number"
                        className="w-24"
                        value={weights[key]}
                        onChange={(e) => setWeights({ ...weights, [key]: Number(e.target.value) })}
                      />
                    </div>
                  ))}
                  <Button size="sm" onClick={() => saveWeights.mutate()}>
                    <Save className="h-3.5 w-3.5" />
                    Save Scoring Weights
                  </Button>
                </>
              )}
            </CardContent>
          </Card>

          {/* ICP Configuration */}
          <Card>
            <CardHeader>
              <CardTitle>Ideal Customer Profile (ICP)</CardTitle>
              <CardDescription>Target geographies, workflows, and discovery keywords</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div>
                <label className="mb-1 block font-medium">Target Countries (comma-separated)</label>
                <Input value={countriesText} onChange={(e) => setCountriesText(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block font-medium">Target Workflows (one per line)</label>
                <Textarea value={workflowsText} onChange={(e) => setWorkflowsText(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block font-medium">Operational Signal Keywords</label>
                <Input value={keywordsText} onChange={(e) => setKeywordsText(e.target.value)} />
              </div>
              <Button size="sm" onClick={() => saveIcp.mutate()}>
                <Save className="h-3.5 w-3.5" />
                Save ICP Profile
              </Button>
            </CardContent>
          </Card>
        </div>

        {/* Team Members & Profile */}
        <Card>
          <CardHeader>
            <CardTitle>Team Members & Permissions ({user?.team_name})</CardTitle>
            <CardDescription>Role-based access: admin, growth_lead, sdr, viewer</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <div className="divide-y divide-border">
              {members?.map((m) => (
                <div key={m.id} className="flex items-center justify-between py-2">
                  <div>
                    <span className="font-semibold">{m.full_name}</span>{" "}
                    <span className="text-muted-foreground">({m.email})</span>
                  </div>
                  {user?.role === "admin" ? (
                    <Select
                      className="h-7 w-32 text-xs"
                      value={m.role}
                      onChange={(e) => updateMemberRole.mutate({ id: m.id, role: e.target.value })}
                    >
                      <option value="admin">admin</option>
                      <option value="growth_lead">growth_lead</option>
                      <option value="sdr">sdr</option>
                      <option value="viewer">viewer</option>
                    </Select>
                  ) : (
                    <Badge tone="info">{m.role}</Badge>
                  )}
                </div>
              ))}
            </div>

            {user?.role === "admin" && (
              <div className="flex flex-wrap items-end gap-2 border-t border-border pt-3">
                <Input
                  className="w-48"
                  placeholder="Full Name"
                  value={inviteName}
                  onChange={(e) => setInviteName(e.target.value)}
                />
                <Input
                  className="w-56"
                  placeholder="teammate@ramain.ai"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                />
                <Select className="w-36" value={inviteRole} onChange={(e) => setInviteRole(e.target.value)}>
                  <option value="sdr">SDR</option>
                  <option value="growth_lead">Growth Lead</option>
                  <option value="admin">Admin</option>
                  <option value="viewer">Viewer</option>
                </Select>
                <Button size="sm" onClick={() => inviteMember.mutate()} disabled={!inviteEmail || !inviteName}>
                  <UserPlus className="h-3.5 w-3.5" />
                  Add Member
                </Button>
              </div>
            )}
          </CardContent>
        </Card>

        {notifPrefs && (
          <Card>
            <CardHeader>
              <CardTitle>Notification Preferences</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <div className="max-w-sm">
                <label className="mb-1 block font-medium">Alert Email</label>
                <Input
                  type="email"
                  value={notifPrefs.notification_email || ""}
                  onChange={(e) => setNotifPrefs({ ...notifPrefs, notification_email: e.target.value })}
                />
              </div>
              <div className="flex flex-wrap gap-4">
                {(
                  [
                    ["notify_on_qualified", "Prospect Qualified"],
                    ["notify_on_reply", "Prospect Replied"],
                    ["notify_on_follow_up_due", "Follow-up Due"],
                    ["notify_on_integration_error", "Integration Errors"],
                  ] as const
                ).map(([key, label]) => (
                  <label key={key} className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={notifPrefs[key]}
                      onChange={(e) => setNotifPrefs({ ...notifPrefs, [key]: e.target.checked })}
                    />
                    {label}
                  </label>
                ))}
              </div>
              <Button size="sm" onClick={() => saveNotifPrefs.mutate()}>
                <Save className="h-3.5 w-3.5" />
                Save Notification Preferences
              </Button>
            </CardContent>
          </Card>
        )}
      </div>
    </AppShell>
  );
}
