"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, Plug, RefreshCw, XCircle } from "lucide-react";
import { apiFetch, downloadCsv } from "@/lib/api";
import type { IntegrationItem } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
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

export default function IntegrationsPage() {
  const qc = useQueryClient();
  const [testBanner, setTestBanner] = useState<string | null>(null);
  const [clayWebhookUrl, setClayWebhookUrl] = useState("");
  const [n8nWebhookUrl, setN8nWebhookUrl] = useState("");
  const [apolloLimit, setApolloLimit] = useState("50");

  const { data: integrations } = useQuery({
    queryKey: ["integrations"],
    queryFn: () => apiFetch<IntegrationItem[]>("/integrations"),
  });

  const { data: logs } = useQuery({
    queryKey: ["integration-logs"],
    queryFn: () => apiFetch<SyncLog[]>("/integrations/logs"),
  });

  const testMutation = useMutation({
    mutationFn: (provider: string) =>
      apiFetch<{ ok: boolean; message: string }>(`/integrations/${provider}/test`, { method: "POST" }),
    onSuccess: (res) => {
      setTestBanner(res.message);
      qc.invalidateQueries({ queryKey: ["integrations"] });
      qc.invalidateQueries({ queryKey: ["integration-logs"] });
    },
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
      setTestBanner("Integration settings updated.");
      qc.invalidateQueries({ queryKey: ["integrations"] });
    },
  });

  return (
    <AppShell
      title="Integrations & Credit Governance"
      subtitle="Configure Apollo, Clay, HubSpot, n8n, and PostHog without risking unexpected paid usage"
      actions={
        <Button
          size="sm"
          variant="outline"
          onClick={() => downloadCsv("/integrations/clay/export-csv?min_score=50", "ramain_clay_enrichment_export.csv")}
        >
          <Download className="h-3.5 w-3.5" />
          Export Qualified Leads for Clay (CSV)
        </Button>
      }
    >
      <div className="space-y-6">
        {testBanner && (
          <div className="rounded-md border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-xs text-indigo-800">
            {testBanner}
          </div>
        )}

        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {integrations?.map((item) => (
            <Card key={item.id}>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="flex items-center gap-2 capitalize">
                    <Plug className="h-4 w-4 text-primary" />
                    {item.provider}
                  </CardTitle>
                  <Badge tone={item.status === "connected" ? "success" : "outline"}>
                    {item.status === "connected" ? (
                      <span className="flex items-center gap-1">
                        <CheckCircle2 className="h-3 w-3" /> Connected
                      </span>
                    ) : (
                      <span className="flex items-center gap-1">
                        <XCircle className="h-3 w-3" /> {item.status}
                      </span>
                    )}
                  </Badge>
                </div>
                <CardDescription>
                  Capabilities: {item.capabilities.join(", ")}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                {item.provider === "apollo" && (
                  <div className="space-y-2 rounded-md border border-border p-2.5">
                    <div className="flex justify-between">
                      <span>Credits used today</span>
                      <span className="font-semibold">
                        {item.credits_used_today} / {item.daily_credit_limit ?? "∞"}
                      </span>
                    </div>
                    <div className="flex gap-2">
                      <Input
                        type="number"
                        value={apolloLimit}
                        onChange={(e) => setApolloLimit(e.target.value)}
                        placeholder="Daily cap"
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
                        Set Cap
                      </Button>
                    </div>
                  </div>
                )}

                {item.provider === "clay" && (
                  <div className="space-y-2">
                    <Input
                      placeholder="Clay Table Webhook URL (optional)"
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
                      Save Webhook URL
                    </Button>
                  </div>
                )}

                {item.provider === "n8n" && (
                  <div className="space-y-2">
                    <Input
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
                      Save n8n Base URL
                    </Button>
                  </div>
                )}

                {item.last_error && (
                  <p className="rounded bg-rose-50 p-2 text-[11px] text-rose-700">{item.last_error}</p>
                )}

                <div className="flex items-center justify-between pt-1">
                  <span className="text-[11px] text-muted-foreground">
                    Last sync: {item.last_sync_at ? new Date(item.last_sync_at).toLocaleString() : "Never"}
                  </span>
                  <Button size="sm" variant="secondary" onClick={() => testMutation.mutate(item.provider)}>
                    <RefreshCw className="h-3 w-3" />
                    Test
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>

        <Card>
          <CardHeader>
            <CardTitle>Recent Sync & Usage Logs</CardTitle>
          </CardHeader>
          <CardContent>
            {!logs || logs.length === 0 ? (
              <p className="text-xs text-muted-foreground">No integration sync activity recorded yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground">
                    <tr>
                      <th className="py-2 pr-4 font-medium">Provider</th>
                      <th className="py-2 pr-4 font-medium">Operation</th>
                      <th className="py-2 pr-4 font-medium">Status</th>
                      <th className="py-2 pr-4 font-medium">Records</th>
                      <th className="py-2 pr-4 font-medium">Credits</th>
                      <th className="py-2 font-medium">Message</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/70">
                    {logs.map((l) => (
                      <tr key={l.id}>
                        <td className="py-2 pr-4 font-medium capitalize">{l.provider}</td>
                        <td className="py-2 pr-4">{l.operation}</td>
                        <td className="py-2 pr-4">
                          <Badge tone={l.status === "success" ? "success" : "danger"}>{l.status}</Badge>
                        </td>
                        <td className="py-2 pr-4">{l.records_processed}</td>
                        <td className="py-2 pr-4">{l.credits_consumed}</td>
                        <td className="py-2 text-muted-foreground">{l.error_message || "OK"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
