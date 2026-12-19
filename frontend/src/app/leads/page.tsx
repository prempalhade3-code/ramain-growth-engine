"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, RefreshCw, Target, XCircle } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { Lead, PaginatedResponse } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select } from "@/components/ui/input";

export default function LeadsPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [priority, setPriority] = useState("");
  const [industry, setIndustry] = useState("");
  const [page, setPage] = useState(1);
  const [selectedLead, setSelectedLead] = useState<Lead | null>(null);
  const [overrideScore, setOverrideScore] = useState("");
  const [overrideReason, setOverrideReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const { data: leadsPage, isLoading } = useQuery({
    queryKey: ["leads", search, priority, industry, page],
    queryFn: () => {
      const p = new URLSearchParams({ page: String(page), page_size: "25" });
      if (search) p.set("search", search);
      if (priority) p.set("priority", priority);
      if (industry) p.set("industry", industry);
      return apiFetch<PaginatedResponse<Lead>>(`/leads?${p.toString()}`);
    },
  });

  const { data: scoreHistory } = useQuery({
    queryKey: ["lead-score-history", selectedLead?.id],
    enabled: Boolean(selectedLead?.id),
    queryFn: () =>
      apiFetch<
        Array<{ id: string; total_score: number; priority: string; is_override: boolean; override_reason?: string; scored_at: string }>
      >(`/leads/${selectedLead!.id}/score-history`),
  });

  const approveMutation = useMutation({
    mutationFn: ({ id, approved }: { id: string; approved: boolean }) =>
      apiFetch<Lead>(`/leads/${id}/approve`, {
        method: "POST",
        body: JSON.stringify({
          approved,
          disqualification_reason: approved ? undefined : "Not aligned with ideal customer profile",
        }),
      }),
    onSuccess: (_, vars) => {
      setErrMsg(null);
      setNotice(vars.approved ? "Lead approved." : "Lead marked disqualified.");
      qc.invalidateQueries({ queryKey: ["leads"] });
    },
    onError: () => setErrMsg("Unable to update lead approval status."),
  });

  const overrideMutation = useMutation({
    mutationFn: () =>
      apiFetch<Lead>(`/leads/${selectedLead!.id}/override`, {
        method: "POST",
        body: JSON.stringify({ score: Number(overrideScore), reason: overrideReason }),
      }),
    onSuccess: (updated) => {
      setErrMsg(null);
      setNotice("Score override saved.");
      setSelectedLead(updated);
      setOverrideReason("");
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["lead-score-history", updated.id] });
    },
    onError: () => setErrMsg("Please enter a score between 0 and 100 and a short reason."),
  });

  const recalcMutation = useMutation({
    mutationFn: (id: string) => apiFetch<Lead>(`/leads/${id}/recalculate?reset_override=true`, { method: "POST" }),
    onSuccess: (updated) => {
      setErrMsg(null);
      setNotice("Score recalculated from current evidence.");
      setSelectedLead(updated);
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["lead-score-history", updated.id] });
    },
    onError: () => setErrMsg("Unable to recalculate lead score."),
  });

  return (
    <AppShell
      title="Leads"
      subtitle="Review lead scores, approval status, and exact evidence breakdowns"
    >
      <div className="space-y-6">
        {notice && <Banner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
        {errMsg && <Banner tone="error" message={errMsg} onDismiss={() => setErrMsg(null)} />}

        {/* Filter Bar */}
        <Card>
          <CardContent className="grid gap-4 p-5 sm:grid-cols-3">
            <div className="space-y-1.5">
              <label htmlFor="leads-search" className="text-sm font-medium text-foreground">
                Search
              </label>
              <Input
                id="leads-search"
                placeholder="Company name or domain"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="leads-industry" className="text-sm font-medium text-foreground">
                Industry
              </label>
              <Select
                id="leads-industry"
                value={industry}
                onChange={(e) => {
                  setIndustry(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All industries</option>
                <option value="Insurance">Insurance</option>
                <option value="Financial Services">Financial Services</option>
                <option value="Pharma & Healthcare Operations">Pharma &amp; Healthcare</option>
                <option value="Enterprise Operations">Enterprise Operations</option>
              </Select>
            </div>
            <div className="space-y-1.5">
              <label htmlFor="leads-priority" className="text-sm font-medium text-foreground">
                Priority
              </label>
              <Select
                id="leads-priority"
                value={priority}
                onChange={(e) => {
                  setPriority(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All priorities</option>
                <option value="high">High (75–100)</option>
                <option value="medium">Medium (50–74)</option>
                <option value="low">Low (below 50)</option>
                <option value="unqualified">Unqualified</option>
              </Select>
            </div>
          </CardContent>
        </Card>

        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
          <Card>
            <CardHeader>
              <CardTitle>Leads ({leadsPage?.total ?? 0})</CardTitle>
              <CardDescription>Select a row to inspect how its score was calculated.</CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              {isLoading ? (
                <p className="p-6 text-sm text-muted-foreground">Loading leads...</p>
              ) : !leadsPage || leadsPage.items.length === 0 ? (
                <div className="p-6">
                  <EmptyState
                    icon={Target}
                    title="No leads found"
                    description="Try changing your filters or discover and research companies first."
                  />
                </div>
              ) : (
                <>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left">
                      <thead className="border-b border-border bg-muted/40">
                        <tr>
                          <th className="px-6 py-3.5">Company</th>
                          <th className="px-4 py-3.5">Score</th>
                          <th className="px-4 py-3.5">Priority</th>
                          <th className="px-4 py-3.5">Stage</th>
                          <th className="px-4 py-3.5">Contact</th>
                          <th className="px-6 py-3.5 text-right">Actions</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {leadsPage.items.map((lead) => {
                          const selected = selectedLead?.id === lead.id;
                          return (
                            <tr
                              key={lead.id}
                              onClick={() => {
                                setSelectedLead(lead);
                                setOverrideScore(String(lead.current_score));
                              }}
                              className={`cursor-pointer transition-colors ${
                                selected ? "bg-primary/5" : "hover:bg-muted/30"
                              }`}
                            >
                              <td className="px-6 py-4">
                                <Link
                                  href={`/companies/${lead.company_id}`}
                                  onClick={(e) => e.stopPropagation()}
                                  className="font-medium text-foreground hover:text-primary"
                                >
                                  {lead.company_name}
                                </Link>
                                <div className="mt-0.5 text-[13px] text-muted-foreground">{lead.industry}</div>
                              </td>
                              <td className="px-4 py-4 font-semibold text-foreground">
                                {lead.current_score}
                                {lead.is_manual_override && (
                                  <span className="ml-1.5 text-xs font-normal text-amber-700">(Override)</span>
                                )}
                              </td>
                              <td className="px-4 py-4">
                                <Badge
                                  tone={
                                    lead.priority === "high"
                                      ? "success"
                                      : lead.priority === "medium"
                                        ? "warning"
                                        : lead.priority === "unqualified"
                                          ? "danger"
                                          : "outline"
                                  }
                                >
                                  <span className="capitalize">{lead.priority}</span>
                                </Badge>
                              </td>
                              <td className="px-4 py-4 text-muted-foreground capitalize">
                                {lead.pipeline_stage.replace(/_/g, " ")}
                              </td>
                              <td className="px-4 py-4 text-muted-foreground">
                                {lead.primary_contact_name || "None added"}
                              </td>
                              <td className="px-6 py-4 text-right" onClick={(e) => e.stopPropagation()}>
                                <div className="flex justify-end gap-1.5">
                                  <Button
                                    size="sm"
                                    variant={lead.is_human_approved ? "secondary" : "outline"}
                                    onClick={() => approveMutation.mutate({ id: lead.id, approved: true })}
                                  >
                                    <Check className="h-3.5 w-3.5" />
                                    {lead.is_human_approved ? "Approved" : "Approve"}
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    aria-label={`Disqualify ${lead.company_name}`}
                                    onClick={() => approveMutation.mutate({ id: lead.id, approved: false })}
                                  >
                                    <XCircle className="h-4 w-4 text-rose-600" />
                                  </Button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                  <div className="flex items-center justify-between border-t border-border px-6 py-4 text-sm text-muted-foreground">
                    <span>
                      Page {page} of {Math.max(1, Math.ceil((leadsPage.total || 0) / 25))}
                    </span>
                    <div className="flex gap-2">
                      <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                        Previous
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={page * 25 >= (leadsPage.total || 0)}
                        onClick={() => setPage((p) => p + 1)}
                      >
                        Next
                      </Button>
                    </div>
                  </div>
                </>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Score Explanation</CardTitle>
              <CardDescription>
                {selectedLead ? selectedLead.company_name : "Select a lead to view scoring details"}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {!selectedLead ? (
                <p className="text-sm text-muted-foreground">
                  Choose any row from the table to inspect score components, missing evidence, and override history.
                </p>
              ) : (
                <div className="space-y-5">
                  <div className="space-y-3">
                    {Object.entries(selectedLead.score_breakdown || {})
                      .filter(([k]) => k !== "signal_categories" && k !== "raw_total_before_penalty")
                      .map(([key, val]) => {
                        const item = val as { points?: number; max?: number; penalty?: number; reason?: string };
                        return (
                          <div key={key} className="rounded-md border border-border p-3.5">
                            <div className="flex items-center justify-between gap-2 text-sm font-medium text-foreground">
                              <span className="capitalize">{key.replace(/_/g, " ")}</span>
                              <span>
                                {key === "negative_evidence"
                                  ? `${item.penalty ?? 0} pts`
                                  : `${item.points ?? 0} / ${item.max ?? 0}`}
                              </span>
                            </div>
                            {item.reason && (
                              <p className="mt-1 text-[13px] text-muted-foreground">{item.reason}</p>
                            )}
                          </div>
                        );
                      })}
                  </div>

                  {selectedLead.missing_evidence.length > 0 && (
                    <div className="rounded-md border border-amber-200 bg-amber-50 p-4">
                      <div className="text-sm font-medium text-amber-900">Missing evidence</div>
                      <ul className="mt-2 list-disc space-y-1 pl-4 text-[13px] text-amber-800">
                        {selectedLead.missing_evidence.map((m, idx) => (
                          <li key={idx}>{m}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <div className="space-y-3 border-t border-border pt-5">
                    <div className="text-sm font-semibold text-foreground">Manual Score Override</div>
                    <div className="space-y-2">
                      <label htmlFor="override-score" className="block text-[13px] font-medium text-muted-foreground">
                        Score (0–100)
                      </label>
                      <Input
                        id="override-score"
                        type="number"
                        min={0}
                        max={100}
                        value={overrideScore}
                        onChange={(e) => setOverrideScore(e.target.value)}
                      />
                    </div>
                    <div className="space-y-2">
                      <label htmlFor="override-reason" className="block text-[13px] font-medium text-muted-foreground">
                        Reason
                      </label>
                      <Input
                        id="override-reason"
                        value={overrideReason}
                        onChange={(e) => setOverrideReason(e.target.value)}
                        placeholder="Explain why you adjusted this score"
                      />
                    </div>
                    <div className="flex flex-wrap gap-2 pt-1">
                      <Button
                        size="sm"
                        onClick={() => overrideMutation.mutate()}
                        disabled={!overrideReason.trim() || overrideMutation.isPending}
                      >
                        Save Override
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => recalcMutation.mutate(selectedLead.id)}
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                        Recalculate
                      </Button>
                    </div>
                  </div>

                  {scoreHistory && scoreHistory.length > 0 && (
                    <div className="space-y-2 border-t border-border pt-5">
                      <div className="text-sm font-semibold text-foreground">Score History</div>
                      {scoreHistory.slice(0, 5).map((h) => (
                        <div key={h.id} className="rounded-md border border-border px-3.5 py-2.5 text-[13px]">
                          <div className="flex justify-between font-medium text-foreground">
                            <span>
                              {h.total_score} pts · <span className="capitalize">{h.priority}</span>
                            </span>
                            <span className="text-muted-foreground">
                              {new Date(h.scored_at).toLocaleDateString()}
                            </span>
                          </div>
                          {h.is_override && h.override_reason && (
                            <p className="mt-1 text-muted-foreground">Override: {h.override_reason}</p>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </AppShell>
  );
}
