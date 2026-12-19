"use client";

import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, RefreshCw } from "lucide-react";
import { apiFetch, downloadCsv } from "@/lib/api";
import type { IntegrationItem } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface SyncLog {
  id: string;
  provider: string;
  operation: string;
  status: string;
  records_processed: number;
  credits_consumed: number;
  error_message?: string | null;
  created_at: string;
}

const PROVIDER_META: Record<string, { name: string; purpose: string; capabilityLabels: string[] }> = {
  apollo: {
    name: "Apollo",
    purpose: "Search companies and decision-makers according to your Apollo plan permissions.",
    capabilityLabels: ["Company search", "Contact search", "Manual company enrichment"],
  },
  clay: {
    name: "Clay",
    purpose: "Enrich company and contact records via CSV export/import or an optional webhook.",
    capabilityLabels: ["CSV export & import", "Outbound webhook", "Inbound enrichment callback"],
  },
  hubspot: {
    name: "HubSpot",
    purpose: "Optional external CRM sync for companies, contacts, and deals.",
    capabilityLabels: ["Company sync", "Contact sync", "Deal sync"],
  },
  n8n: {
    name: "n8n",
    purpose: "Optional workflow automation for scheduled reminders and lifecycle events.",
    capabilityLabels: ["Outbound webhooks", "Inbound callbacks"],
  },
  posthog: {
    name: "PostHog",
    purpose: "Optional product analytics without sending personal contact data.",
    capabilityLabels: ["Workspace usage events"],
  },
  email: {
    name: "Email",
    purpose: "Optional email delivery connection. Direct sending stays disabled by default.",
    capabilityLabels: ["Approved draft review", "Mock send testing"],
  },
  calendar: {
    name: "Calendar",
    purpose: "Optional calendar sync. Meetings remain tracked manually when disconnected.",
    capabilityLabels: ["Manual meeting tracking"],
  },
};

function friendlyStatus(status: string): { label: string; tone: "success" | "warning" | "danger" | "outline" } {
  switch (status) {
    case "connected":
    case "verified":
      return { label: "Connected", tone: "success" };
    case "configured":
      return { label: "Configured", tone: "warning" };
    case "blocked":
    case "permission_required":
      return { label: "Permission Required", tone: "warning" };
    case "error":
      return { label: "Error", tone: "danger" };
    default:
      return { label: "Not Connected", tone: "outline" };
  }
}

function friendlySummary(item: IntegrationItem): string {
  if (item.provider === "clay" && item.status === "configured") {
    return "Clay is configured. A test record is required to verify data delivery. Use CSV export as a safe alternative without pushing live records.";
  }
  if (item.provider === "apollo" && (item.status === "connected" || item.status === "verified")) {
    return "Connected. Credit-consuming enrichment and email reveals never run automatically.";
  }
  if (item.provider === "apollo" && item.status === "blocked") {
    return "Your Apollo plan or key limits API access. Available credits remain protected.";
  }
  if (item.status === "not_configured") {
    if (item.provider === "email") return "Not connected. Draft approval and manual tracking remain fully available.";
    if (item.provider === "calendar") return "Not connected. Meetings are tracked manually inside RamAIn.";
    return "This integration is not connected. Core CRM workflows continue working without it.";
  }
  if (item.status === "error") {
    return "Connection check returned an issue. Open diagnostics below for details.";
  }
  return "Ready.";
}

export default function IntegrationsPage() {
  const qc = useQueryClient();
  const [notice, setNotice] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [clayWebhookUrl, setClayWebhookUrl] = useState("");
  const [n8nWebhookUrl, setN8nWebhookUrl] = useState("");
  const [apolloLimit, setApolloLimit] = useState("50");

  const { data: integrations, isLoading } = useQuery({
    queryKey: ["integrations"],
    queryFn: () => apiFetch<IntegrationItem[]>("/integrations"),
  });

  const { data: logs } = useQuery({
    queryKey: ["integration-logs"],
    queryFn: () => apiFetch<SyncLog[]>("/integrations/logs"),
  });

  useEffect(() => {
    if (!integrations) return;
    const clay = integrations.find((i) => i.provider === "clay");
    if (clay?.config?.webhook_url) setClayWebhookUrl(String(clay.config.webhook_url));
    const n8n = integrations.find((i) => i.provider === "n8n");
    if (n8n?.config?.webhook_base_url) setN8nWebhookUrl(String(n8n.config.webhook_base_url));
    const apollo = integrations.find((i) => i.provider === "apollo");
    if (apollo?.daily_credit_limit != null) setApolloLimit(String(apollo.daily_credit_limit));
  }, [integrations]);

  const testMutation = useMutation({
    mutationFn: (provider: string) =>
      apiFetch<{ ok: boolean; status: string; message: string }>(`/integrations/${provider}/test`, { method: "POST" }),
    onSuccess: (res, provider) => {
      const label = PROVIDER_META[provider]?.name || provider;
      if (res.ok) {
        setErrorBanner(null);
        setNotice(`${label} is connected.`);
      } else if (res.status === "configured") {
        setErrorBanner(null);
        setNotice(res.message);
      } else if (res.status === "not_configured") {
        setErrorBanner(null);
        setNotice(`${label} is not connected.`);
      } else {
        setNotice(null);
        setErrorBanner(`${label}: ${res.message}`);
      }
      qc.invalidateQueries({ queryKey: ["integrations"] });
      qc.invalidateQueries({ queryKey: ["integration-logs"] });
    },
    onError: () => setErrorBanner("Unable to check integration status right now."),
  });

  const updateMutation = useMutation({
    mutationFn: ({
      provider,
      body,
    }: {
      provider: string;
      body: { is_enabled?: boolean; daily_credit_limit?: number; config?: Record<string, unknown> };
    }) => apiFetch(`/integrations/${provider}`, { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: () => {
      setErrorBanner(null);
      setNotice("Integration settings saved.");
      qc.invalidateQueries({ queryKey: ["integrations"] });
    },
    onError: () => setErrorBanner("Could not save integration settings."),
  });

  const ordered = (integrations || []).slice().sort((a, b) => {
    const order = ["apollo", "clay", "hubspot", "n8n", "posthog", "email", "calendar"];
    return order.indexOf(a.provider) - order.indexOf(b.provider);
  });

  return (
    <AppShell
      title="Integrations"
      subtitle="Manage optional connections and monitor sync status"
      actions={
        <Button
          size="sm"
          variant="outline"
          onClick={() => downloadCsv("/integrations/clay/export-csv?min_score=0", "ramain_clay_enrichment_export.csv")}
        >
          <Download className="h-4 w-4" />
          Export Clay CSV
        </Button>
      }
    >
      <div className="space-y-8">
        {notice && <Banner tone="info" message={notice} onDismiss={() => setNotice(null)} />}
        {errorBanner && <Banner tone="error" message={errorBanner} onDismiss={() => setErrorBanner(null)} />}

        <Banner
          tone="info"
          message="All core CRM features work without external integrations. Optional connections never send prospect records or consume paid credits automatically."
        />

        {isLoading ? (
          <p className="text-sm text-muted-foreground">Loading integrations...</p>
        ) : (
          <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3">
            {ordered.map((item) => {
              const meta = PROVIDER_META[item.provider] || {
                name: item.provider,
                purpose: "Connected workspace integration.",
                capabilityLabels: item.capabilities,
              };
              const st = friendlyStatus(item.status);
              return (
                <Card key={item.id} className="flex flex-col">
                  <CardHeader>
                    <div className="flex items-start justify-between gap-4">
                      <div className="space-y-1">
                        <CardTitle>{meta.name}</CardTitle>
                        <CardDescription>{meta.purpose}</CardDescription>
                      </div>
                      <Badge tone={st.tone}>{st.label}</Badge>
                    </div>
                  </CardHeader>
                  <CardContent className="flex flex-1 flex-col justify-between gap-5">
                    <div className="space-y-4">
                      <p className="text-sm leading-relaxed text-foreground">{friendlySummary(item)}</p>

                      <div className="flex flex-wrap gap-2">
                        {meta.capabilityLabels.map((cap) => (
                          <Badge key={cap} tone="outline">
                            {cap}
                          </Badge>
                        ))}
                      </div>

                      {item.provider === "apollo" && (
                        <div className="space-y-3 rounded-md border border-border bg-muted/30 p-4">
                          <div className="flex items-center justify-between text-sm">
                            <span className="text-muted-foreground">Credits used today</span>
                            <span className="font-semibold text-foreground">
                              {item.credits_used_today} / {item.daily_credit_limit ?? "No cap"}
                            </span>
                          </div>
                          <div className="flex items-center gap-2.5">
                            <Input
                              type="number"
                              min={0}
                              className="w-32"
                              aria-label="Apollo daily credit limit"
                              value={apolloLimit}
                              onChange={(e) => setApolloLimit(e.target.value)}
                            />
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() =>
                                updateMutation.mutate({
                                  provider: "apollo",
                                  body: { daily_credit_limit: Number(apolloLimit) },
                                })
                              }
                            >
                              Save Cap
                            </Button>
                          </div>
                        </div>
                      )}

                      {item.provider === "clay" && (
                        <div className="space-y-3 rounded-md border border-border bg-muted/30 p-4">
                          <label htmlFor="clay-url" className="block text-sm font-medium text-foreground">
                            Webhook URL (optional)
                          </label>
                          <div className="flex flex-wrap gap-2.5">
                            <Input
                              id="clay-url"
                              className="flex-1 min-w-[200px]"
                              placeholder="https://api.clay.com/..."
                              value={clayWebhookUrl}
                              onChange={(e) => setClayWebhookUrl(e.target.value)}
                            />
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() =>
                                updateMutation.mutate({
                                  provider: "clay",
                                  body: { is_enabled: true, config: { webhook_url: clayWebhookUrl } },
                                })
                              }
                            >
                              Save
                            </Button>
                          </div>
                          <p className="text-[13px] text-muted-foreground">
                            Prefer CSV export/import to avoid sending live rows automatically.
                          </p>
                        </div>
                      )}

                      {item.provider === "n8n" && (
                        <div className="space-y-3 rounded-md border border-border bg-muted/30 p-4">
                          <label htmlFor="n8n-url" className="block text-sm font-medium text-foreground">
                            Webhook base URL (optional)
                          </label>
                          <div className="flex flex-wrap gap-2.5">
                            <Input
                              id="n8n-url"
                              className="flex-1 min-w-[200px]"
                              placeholder="http://localhost:5678/webhook"
                              value={n8nWebhookUrl}
                              onChange={(e) => setN8nWebhookUrl(e.target.value)}
                            />
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() =>
                                updateMutation.mutate({
                                  provider: "n8n",
                                  body: { is_enabled: true, config: { webhook_base_url: n8nWebhookUrl } },
                                })
                              }
                            >
                              Save
                            </Button>
                          </div>
                        </div>
                      )}

                      {item.last_error && (
                        <details className="rounded-md border border-border bg-muted/20 px-4 py-2.5 text-[13px]">
                          <summary className="cursor-pointer font-medium text-muted-foreground hover:text-foreground">
                            Diagnostic details
                          </summary>
                          <p className="mt-2 leading-relaxed text-muted-foreground">{item.last_error}</p>
                        </details>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
                      <span className="text-[13px] text-muted-foreground">
                        Last sync: {item.last_sync_at ? new Date(item.last_sync_at).toLocaleString() : "Never"}
                      </span>
                      <div className="flex gap-2">
                        {item.provider === "clay" && (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() =>
                              downloadCsv("/integrations/clay/export-csv?min_score=0", "ramain_clay_enrichment_export.csv")
                            }
                          >
                            Export CSV
                          </Button>
                        )}
                        {["apollo", "clay", "hubspot", "n8n", "posthog"].includes(item.provider) && (
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={testMutation.isPending}
                            onClick={() => testMutation.mutate(item.provider)}
                          >
                            <RefreshCw className="h-3.5 w-3.5" />
                            Check Status
                          </Button>
                        )}
                      </div>
                    </div>
                  </CardContent>
                </Card>
              );
            })}
          </div>
        )}

        {/* Recent Sync Activity */}
        <Card>
          <CardHeader>
            <CardTitle>Recent Activity</CardTitle>
            <CardDescription>Latest connection checks and sync events across workspace integrations.</CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-left">
                <thead className="border-b border-border bg-muted/40">
                  <tr>
                    <th className="px-6 py-3.5">Integration</th>
                    <th className="px-4 py-3.5">Operation</th>
                    <th className="px-4 py-3.5">Status</th>
                    <th className="px-4 py-3.5">Records</th>
                    <th className="px-4 py-3.5">Credits</th>
                    <th className="px-6 py-3.5 text-right">Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {!logs || logs.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-6 py-6 text-center text-muted-foreground">
                        No integration activity recorded yet.
                      </td>
                    </tr>
                  ) : (
                    logs.slice(0, 15).map((log) => (
                      <tr key={log.id} className="hover:bg-muted/30">
                        <td className="px-6 py-3.5 font-medium capitalize text-foreground">{log.provider}</td>
                        <td className="px-4 py-3.5 text-muted-foreground">{log.operation.replace(/_/g, " ")}</td>
                        <td className="px-4 py-3.5">
                          <Badge
                            tone={
                              log.status === "success"
                                ? "success"
                                : log.status === "configured"
                                  ? "warning"
                                  : "outline"
                            }
                          >
                            <span className="capitalize">{log.status}</span>
                          </Badge>
                        </td>
                        <td className="px-4 py-3.5 text-muted-foreground">{log.records_processed}</td>
                        <td className="px-4 py-3.5 text-muted-foreground">{log.credits_consumed}</td>
                        <td className="px-6 py-3.5 text-right text-muted-foreground">
                          {new Date(log.created_at).toLocaleString()}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
