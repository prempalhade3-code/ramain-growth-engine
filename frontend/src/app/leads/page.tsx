"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, RefreshCw, SlidersHorizontal, Target, XCircle } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { Lead, PaginatedResponse } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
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
      apiFetch<Array<{ id: string; total_score: number; priority: string; is_override: boolean; override_reason?: string; scored_at: string }>>(
        `/leads/${selectedLead!.id}/score-history`
      ),
  });

  const approveMutation = useMutation({
    mutationFn: ({ id, approved }: { id: string; approved: boolean }) =>
      apiFetch<Lead>(`/leads/${id}/approve`, {
        method: "POST",
        body: JSON.stringify({
          approved,
          disqualification_reason: approved ? undefined : "Not aligned with RamAIn ICP",
        }),
      }),
    onSuccess: () => {
      setErrMsg(null);
      qc.invalidateQueries({ queryKey: ["leads"] });
    },
    onError: (e: Error) => setErrMsg(e.message),
  });

  const overrideMutation = useMutation({
    mutationFn: () =>
      apiFetch<Lead>(`/leads/${selectedLead!.id}/override`, {
        method: "POST",
        body: JSON.stringify({ score: Number(overrideScore), reason: overrideReason }),
      }),
    onSuccess: (updated) => {
      setErrMsg(null);
      setSelectedLead(updated);
      setOverrideReason("");
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["lead-score-history", updated.id] });
    },
    onError: (e: Error) => setErrMsg(e.message),
  });

  const recalcMutation = useMutation({
    mutationFn: (id: string) => apiFetch<Lead>(`/leads/${id}/recalculate?reset_override=true`, { method: "POST" }),
    onSuccess: (updated) => {
      setErrMsg(null);
      setSelectedLead(updated);
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["lead-score-history", updated.id] });
    },
    onError: (e: Error) => setErrMsg(e.message),
  });

  return (
    <AppShell
      title="Qualified Leads & Scoring"
      subtitle="Prioritize prospects using explainable evidence scores and human-in-the-loop review"
      actions={
        <div className="flex gap-2">
          <Input
            className="w-52"
            placeholder="Filter leads..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Select className="w-44" value={industry} onChange={(e) => { setIndustry(e.target.value); setPage(1); }}>
            <option value="">All Industries</option>
            <option value="Insurance">Insurance</option>
            <option value="Financial Services">Financial Services</option>
            <option value="Pharma & Healthcare Operations">Pharma & Healthcare</option>
            <option value="Enterprise Operations">Enterprise Ops</option>
          </Select>
          <Select className="w-40" value={priority} onChange={(e) => { setPriority(e.target.value); setPage(1); }}>
            <option value="">All Priorities</option>
            <option value="high">High (75–100)</option>
            <option value="medium">Medium (50–74)</option>
            <option value="low">Low (&lt;50)</option>
            <option value="unqualified">Unqualified</option>
          </Select>
        </div>
      }
    >
      <div className="space-y-4">
      {errMsg && (
        <div className="rounded-md border border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-700">{errMsg}</div>
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Prospects ({leadsPage?.total ?? 0})</CardTitle>
            <CardDescription>Click any lead to inspect its exact score breakdown and missing evidence</CardDescription>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <p className="text-xs text-muted-foreground">Loading leads...</p>
            ) : !leadsPage || leadsPage.items.length === 0 ? (
              <EmptyState
                icon={Target}
                title="No leads yet"
                description="Discover and research companies to generate prioritized prospect scores."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground">
                    <tr>
                      <th className="py-2 pr-3 font-medium">Company</th>
                      <th className="py-2 pr-3 font-medium">Score</th>
                      <th className="py-2 pr-3 font-medium">Priority</th>
                      <th className="py-2 pr-3 font-medium">Signals</th>
                      <th className="py-2 pr-3 font-medium">Decision-Maker</th>
                      <th className="py-2 pr-3 font-medium">Stage</th>
                      <th className="py-2 text-right font-medium">Review</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/70">
                    {leadsPage.items.map((lead) => (
                      <tr
                        key={lead.id}
                        className="cursor-pointer hover:bg-muted/40"
                        onClick={() => {
                          setSelectedLead(lead);
                          setOverrideScore(String(lead.current_score));
                        }}
                      >
                        <td className="py-2.5 pr-3">
                          <Link href={`/companies/${lead.company_id}`} className="font-semibold hover:text-primary">
                            {lead.company_name}
                          </Link>
                          <div className="text-[11px] text-muted-foreground">{lead.industry}</div>
                        </td>
                        <td className="py-2.5 pr-3 font-bold">
                          {lead.current_score}
                          {lead.is_manual_override && (
                            <span className="ml-1 text-[10px] font-normal text-amber-600">(override)</span>
                          )}
                        </td>
                        <td className="py-2.5 pr-3">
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
                            {lead.priority}
                          </Badge>
                        </td>
                        <td className="py-2.5 pr-3">{lead.signal_count}</td>
                        <td className="py-2.5 pr-3">
                          {lead.primary_contact_name ? (
                            <span>
                              {lead.primary_contact_name}{" "}
                              <span className="text-muted-foreground">({lead.primary_contact_title})</span>
                            </span>
                          ) : (
                            <span className="text-muted-foreground">None yet</span>
                          )}
                        </td>
                        <td className="py-2.5 pr-3">
                          <Badge tone="info">{lead.pipeline_stage.replace(/_/g, " ")}</Badge>
                        </td>
                        <td className="py-2.5 text-right" onClick={(e) => e.stopPropagation()}>
                          <div className="flex justify-end gap-1">
                            <Button
                              size="sm"
                              variant={lead.is_human_approved ? "secondary" : "outline"}
                              onClick={() => approveMutation.mutate({ id: lead.id, approved: true })}
                            >
                              <Check className="h-3 w-3" />
                              {lead.is_human_approved ? "Approved" : "Approve"}
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => approveMutation.mutate({ id: lead.id, approved: false })}
                              title="Disqualify"
                            >
                              <XCircle className="h-3.5 w-3.5 text-rose-600" />
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <div className="mt-4 flex items-center justify-between text-xs text-muted-foreground">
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
              </div>
            )}
          </CardContent>
        </Card>

        {/* Score Breakdown & Override Panel */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <SlidersHorizontal className="h-4 w-4" />
              Score Explanation & Override
            </CardTitle>
            <CardDescription>
              {selectedLead ? selectedLead.company_name : "Select a lead row to inspect scoring details"}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!selectedLead ? (
              <p className="text-xs text-muted-foreground">No lead selected.</p>
            ) : (
              <div className="space-y-4 text-xs">
                <div className="space-y-2">
                  {Object.entries(selectedLead.score_breakdown || {})
                    .filter(([k]) => k !== "signal_categories" && k !== "raw_total_before_penalty")
                    .map(([key, val]) => {
                      const item = val as { points?: number; max?: number; penalty?: number; reason?: string };
                      return (
                        <div key={key} className="rounded-md border border-border p-2.5">
                          <div className="flex justify-between font-medium">
                            <span className="capitalize">{key.replace(/_/g, " ")}</span>
                            <span>
                              {key === "negative_evidence"
                                ? `${item.penalty ?? 0} pts`
                                : `${item.points ?? 0} / ${item.max ?? 0}`}
                            </span>
                          </div>
                          <p className="mt-1 text-[11px] text-muted-foreground">{item.reason}</p>
                        </div>
                      );
                    })}
                </div>

                {selectedLead.negative_evidence && selectedLead.negative_evidence.length > 0 && (
                  <div className="rounded-md border border-rose-200 bg-rose-50 p-3">
                    <div className="font-semibold text-rose-800">Negative Fit Evidence</div>
                    <ul className="mt-1 list-disc pl-4 text-[11px] text-rose-700">
                      {selectedLead.negative_evidence.map((n, idx) => (
                        <li key={idx}>
                          {n.reason} {n.excerpt ? `("${n.excerpt}")` : ""}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {selectedLead.missing_evidence.length > 0 && (
                  <div className="rounded-md border border-amber-200 bg-amber-50 p-3">
                    <div className="font-semibold text-amber-800">Missing Evidence</div>
                    <ul className="mt-1 list-disc pl-4 text-[11px] text-amber-700">
                      {selectedLead.missing_evidence.map((m, idx) => (
                        <li key={idx}>{m}</li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="space-y-2 border-t border-border pt-3">
                  <div className="font-semibold">Human Score Override</div>
                  <Input
                    type="number"
                    min={0}
                    max={100}
                    value={overrideScore}
                    onChange={(e) => setOverrideScore(e.target.value)}
                    placeholder="Score (0-100)"
                  />
                  <Input
                    value={overrideReason}
                    onChange={(e) => setOverrideReason(e.target.value)}
                    placeholder="Audit reason for override..."
                  />
                  <div className="flex gap-2">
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
                      <RefreshCw className="h-3 w-3" />
                      Recalculate
                    </Button>
                  </div>
                </div>

                {scoreHistory && scoreHistory.length > 0 && (
                  <div className="space-y-1.5 border-t border-border pt-3">
                    <div className="font-semibold">Score Audit History</div>
                    {scoreHistory.slice(0, 5).map((h) => (
                      <div key={h.id} className="rounded border border-border p-2 text-[11px]">
                        <div className="flex justify-between font-medium">
                          <span>{h.total_score} ({h.priority})</span>
                          <span>{h.is_override ? "override" : "auto"}</span>
                        </div>
                        {h.override_reason && <div className="text-muted-foreground">{h.override_reason}</div>}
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
