"use client";

import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save, UserPlus } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Tabs } from "@/components/ui/tabs";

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

type SettingsTab = "icp" | "scoring" | "team" | "notifications";

export default function SettingsPage() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const [tab, setTab] = useState<SettingsTab>("icp");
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
    if (scoring) setWeights(scoring);
  }, [scoring]);
  useEffect(() => {
    if (notifPrefsData) setNotifPrefs(notifPrefsData);
  }, [notifPrefsData]);
  useEffect(() => {
    if (icp) {
      setCountriesText(icp.target_countries.join(", "));
      setWorkflowsText(icp.target_workflows.join("\n"));
      setKeywordsText(icp.keywords.join(", "));
    }
  }, [icp]);

  const weightTotal = weights
    ? weights.weight_repetitive_workflows +
      weights.weight_multiple_systems +
      weights.weight_operational_hiring +
      weights.weight_industry_relevance +
      weights.weight_workflow_volume +
      weights.weight_decision_maker
    : 0;

  const saveWeights = useMutation({
    mutationFn: () => apiFetch("/auth/scoring-config", { method: "PUT", body: JSON.stringify(weights) }),
    onSuccess: () => {
      setErrorMsg(null);
      setNotice("Lead scoring weights saved.");
      qc.invalidateQueries({ queryKey: ["scoring-config"] });
    },
    onError: () => setErrorMsg("Scoring weights must sum to exactly 100."),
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
      setNotice("Ideal Customer Profile saved.");
      qc.invalidateQueries({ queryKey: ["icp-config"] });
    },
    onError: () => setErrorMsg("Unable to save Ideal Customer Profile."),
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
    onError: () => setErrorMsg("Could not add team member."),
  });

  const updateMemberRole = useMutation({
    mutationFn: ({ id, role }: { id: string; role: string }) =>
      apiFetch(`/auth/team/members/${id}/role`, { method: "PATCH", body: JSON.stringify({ role }) }),
    onSuccess: () => {
      setErrorMsg(null);
      setNotice("Member role updated.");
      qc.invalidateQueries({ queryKey: ["team-members"] });
    },
    onError: () => setErrorMsg("Could not update member role."),
  });

  const saveNotifPrefs = useMutation({
    mutationFn: () => apiFetch("/auth/notifications/prefs", { method: "PUT", body: JSON.stringify(notifPrefs) }),
    onSuccess: () => {
      setErrorMsg(null);
      setNotice("Notification preferences saved.");
    },
    onError: () => setErrorMsg("Could not save notification preferences."),
  });

  return (
    <AppShell
      title="Settings"
      subtitle="Manage target customer criteria, scoring weights, team permissions, and notifications"
    >
      <div className="space-y-6">
        {notice && <Banner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
        {errorMsg && <Banner tone="error" message={errorMsg} onDismiss={() => setErrorMsg(null)} />}

        <Tabs
          value={tab}
          onChange={setTab}
          tabs={[
            { value: "icp", label: "Ideal Customer Profile" },
            { value: "scoring", label: "Lead Scoring" },
            { value: "team", label: "Team & Permissions", count: members?.length ?? 0 },
            { value: "notifications", label: "Notifications" },
          ]}
        />

        {tab === "icp" && (
          <Card className="w-full">
            <CardHeader>
              <CardTitle>Ideal Customer Profile</CardTitle>
              <CardDescription>
                Configure target countries, industries, workflows, and operational keywords for your workspace.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              {icp?.target_industries && icp.target_industries.length > 0 && (
                <div className="space-y-2">
                  <div className="text-sm font-medium text-foreground">Target industries</div>
                  <div className="flex flex-wrap gap-2">
                    {icp.target_industries.map((ind, idx) => (
                      <Badge key={idx} tone="outline">
                        {String(ind.name || ind.industry || "Industry")}
                      </Badge>
                    ))}
                  </div>
                </div>
              )}
              <div className="grid gap-6 lg:grid-cols-2">
              <div className="space-y-2">
                <label htmlFor="icp-countries" className="block text-sm font-medium text-foreground">
                  Target countries (comma-separated)
                </label>
                <Input
                  id="icp-countries"
                  value={countriesText}
                  onChange={(e) => setCountriesText(e.target.value)}
                />
              </div>
              <div className="space-y-2">
                <label htmlFor="icp-keywords" className="block text-sm font-medium text-foreground">
                  Operational keywords (comma-separated)
                </label>
                <Input
                  id="icp-keywords"
                  value={keywordsText}
                  onChange={(e) => setKeywordsText(e.target.value)}
                />
              </div>
              </div>
              <div className="space-y-2">
                <label htmlFor="icp-workflows" className="block text-sm font-medium text-foreground">
                  Target workflows (one per line)
                </label>
                <Textarea
                  id="icp-workflows"
                  className="min-h-[160px]"
                  value={workflowsText}
                  onChange={(e) => setWorkflowsText(e.target.value)}
                />
              </div>
              <Button onClick={() => saveIcp.mutate()} disabled={saveIcp.isPending}>
                <Save className="h-4 w-4" />
                Save Profile
              </Button>
            </CardContent>
          </Card>
        )}

        {tab === "scoring" && weights && (
          <Card className="w-full">
            <CardHeader>
              <div className="flex items-center justify-between gap-4">
                <div>
                  <CardTitle>Lead Scoring Weights</CardTitle>
                  <CardDescription>Weights must add up to 100 points.</CardDescription>
                </div>
                <Badge tone={weightTotal === 100 ? "success" : "danger"}>Total: {weightTotal} / 100</Badge>
              </div>
            </CardHeader>
            <CardContent className="space-y-5">
              <div className="grid gap-4 lg:grid-cols-2">
              {(
                [
                  ["weight_repetitive_workflows", "Repetitive manual workflows"],
                  ["weight_multiple_systems", "Multiple software systems or portals"],
                  ["weight_operational_hiring", "Relevant operational hiring"],
                  ["weight_industry_relevance", "Industry relevance"],
                  ["weight_workflow_volume", "Potential workflow volume"],
                  ["weight_decision_maker", "Decision-maker identified"],
                ] as const
              ).map(([key, label]) => (
                <div key={key} className="flex items-center justify-between gap-6 rounded-md border border-border px-4 py-3.5">
                  <label htmlFor={key} className="text-sm font-medium text-foreground">
                    {label}
                  </label>
                  <Input
                    id={key}
                    type="number"
                    min={0}
                    max={100}
                    className="w-24 text-right"
                    value={weights[key]}
                    onChange={(e) => setWeights({ ...weights, [key]: Number(e.target.value) })}
                  />
                </div>
              ))}
              </div>
              <div className="pt-2">
                <Button onClick={() => saveWeights.mutate()} disabled={saveWeights.isPending || weightTotal !== 100}>
                  <Save className="h-4 w-4" />
                  Save Weights
                </Button>
              </div>
            </CardContent>
          </Card>
        )}

        {tab === "team" && (
          <Card className="w-full">
            <CardHeader>
              <CardTitle>Team Members ({user?.team_name})</CardTitle>
              <CardDescription>Manage workspace access and role assignments.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-6">
              <div className="divide-y divide-border">
                {members?.map((m) => (
                  <div key={m.id} className="flex flex-wrap items-center justify-between gap-4 py-4">
                    <div>
                      <div className="text-sm font-semibold text-foreground">{m.full_name}</div>
                      <div className="text-[13px] text-muted-foreground">{m.email}</div>
                    </div>
                    {user?.role === "admin" ? (
                      <Select
                        className="w-40"
                        aria-label={`Role for ${m.full_name}`}
                        value={m.role}
                        onChange={(e) => updateMemberRole.mutate({ id: m.id, role: e.target.value })}
                      >
                        <option value="admin">Admin</option>
                        <option value="growth_lead">Growth Lead</option>
                        <option value="sdr">SDR</option>
                        <option value="viewer">Viewer</option>
                      </Select>
                    ) : (
                      <Badge tone="outline">
                        <span className="capitalize">{m.role.replace(/_/g, " ")}</span>
                      </Badge>
                    )}
                  </div>
                ))}
              </div>

              {user?.role === "admin" && (
                <div className="space-y-4 border-t border-border pt-6">
                  <div className="text-sm font-semibold text-foreground">Add team member</div>
                  <div className="grid gap-4 sm:grid-cols-3">
                    <Input
                      placeholder="Full name"
                      value={inviteName}
                      onChange={(e) => setInviteName(e.target.value)}
                    />
                    <Input
                      type="email"
                      placeholder="name@company.com"
                      value={inviteEmail}
                      onChange={(e) => setInviteEmail(e.target.value)}
                    />
                    <Select value={inviteRole} onChange={(e) => setInviteRole(e.target.value)}>
                      <option value="sdr">SDR</option>
                      <option value="growth_lead">Growth Lead</option>
                      <option value="admin">Admin</option>
                      <option value="viewer">Viewer</option>
                    </Select>
                  </div>
                  <Button
                    onClick={() => inviteMember.mutate()}
                    disabled={!inviteEmail.trim() || !inviteName.trim() || inviteMember.isPending}
                  >
                    <UserPlus className="h-4 w-4" />
                    Add Member
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {tab === "notifications" && notifPrefs && (
          <Card className="w-full">
            <CardHeader>
              <CardTitle>Notification Preferences</CardTitle>
              <CardDescription>Choose which workspace events trigger alerts.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-6">
              <div className="grid gap-6 lg:grid-cols-2">
              <div className="space-y-2">
                <label htmlFor="notif-email" className="block text-sm font-medium text-foreground">
                  Notification email
                </label>
                <Input
                  id="notif-email"
                  type="email"
                  placeholder="alerts@company.com"
                  value={notifPrefs.notification_email || ""}
                  onChange={(e) => setNotifPrefs({ ...notifPrefs, notification_email: e.target.value })}
                />
              </div>
              <div className="space-y-3">
                {(
                  [
                    ["notify_on_qualified", "When a company is qualified"],
                    ["notify_on_reply", "When a reply is logged"],
                    ["notify_on_follow_up_due", "When a follow-up is due"],
                    ["notify_on_integration_error", "When an integration reports an error"],
                  ] as const
                ).map(([key, label]) => (
                  <label key={key} className="flex items-center gap-3 text-sm text-foreground">
                    <input
                      type="checkbox"
                      checked={notifPrefs[key]}
                      onChange={(e) => setNotifPrefs({ ...notifPrefs, [key]: e.target.checked })}
                    />
                    {label}
                  </label>
                ))}
              </div>
              </div>
              <Button onClick={() => saveNotifPrefs.mutate()} disabled={saveNotifPrefs.isPending}>
                <Save className="h-4 w-4" />
                Save Preferences
              </Button>
            </CardContent>
          </Card>
        )}
      </div>
    </AppShell>
  );
}
