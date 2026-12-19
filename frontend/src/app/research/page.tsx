"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileSearch, Play, RefreshCw, RotateCcw } from "lucide-react";
import { apiFetch, downloadCsv } from "@/lib/api";
import type { ResearchJob } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select } from "@/components/ui/input";

interface ResearchOverview {
  total_companies: number;
  eligible_for_crawl: number;
  companies_researched: number;
  research_in_progress: number;
  with_direct_evidence: number;
  indirect_evidence_only: number;
  hypotheses_only: number;
  insufficient_information: number;
  needs_manual_verification: number;
  failed: number;
  strong_research_fit: number;
  potential_research_fit: number;
  weak_research_fit: number;
}

interface ResearchCompanyItem {
  id: string;
  name: string;
  website: string;
  domain: string;
  insurance_category?: string | null;
  location?: string | null;
  research_status: string;
  research_score?: number | null;
  research_fit_tier?: string | null;
  research_confidence?: string | null;
  direct_evidence_count: number;
  indirect_evidence_count: number;
  evidence_count: number;
  workflow_count: number;
  workflows: string[];
  is_incomplete: boolean;
  last_researched_at?: string | null;
}

function statusTone(status: string): "success" | "warning" | "danger" | "info" | "outline" {
  if (status === "completed") return "success";
  if (status === "failed") return "danger";
  if (status === "in_progress" || status === "queued" || status === "running") return "info";
  if (status === "insufficient_information" || status === "needs_manual_verification") return "warning";
  return "outline";
}

function fitLabel(tier?: string | null): string {
  if (tier === "strong_fit") return "Strong fit";
  if (tier === "potential_fit") return "Potential fit";
  if (tier === "weak_fit") return "Weak fit";
  if (tier === "insufficient_evidence") return "Insufficient";
  return "Not scored";
}

function fitTone(tier?: string | null): "success" | "info" | "warning" | "outline" {
  if (tier === "strong_fit") return "success";
  if (tier === "potential_fit") return "info";
  if (tier === "weak_fit") return "warning";
  return "outline";
}

export default function ResearchIndexPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [fitFilter, setFitFilter] = useState("");
  const [strengthFilter, setStrengthFilter] = useState("");
  const [completenessFilter, setCompletenessFilter] = useState("");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [page, setPage] = useState(1);
  const [banner, setBanner] = useState<string | null>(null);
  const [errBanner, setErrBanner] = useState<string | null>(null);

  const { data: overview } = useQuery({
    queryKey: ["research-overview"],
    queryFn: () => apiFetch<ResearchOverview>("/research/overview"),
  });

  const { data: companiesPage } = useQuery({
    queryKey: ["research-companies", search, categoryFilter, statusFilter, fitFilter, strengthFilter, completenessFilter, page],
    queryFn: () => {
      const p = new URLSearchParams({ page: String(page), page_size: "25" });
      if (search) p.set("search", search);
      if (categoryFilter) p.set("insurance_category", categoryFilter);
      if (statusFilter) p.set("research_status", statusFilter);
      if (fitFilter) p.set("fit_tier", fitFilter);
      if (strengthFilter) p.set("evidence_strength", strengthFilter);
      if (completenessFilter) p.set("completeness", completenessFilter);
      return apiFetch<{ items: ResearchCompanyItem[]; total: number; page: number; page_size: number }>(
        `/research/companies?${p.toString()}`
      );
    },
  });

  const { data: jobs } = useQuery({
    queryKey: ["research-jobs"],
    queryFn: () => apiFetch<ResearchJob[]>("/research/jobs"),
  });

  const invalidateAll = () => {
    qc.invalidateQueries({ queryKey: ["research-overview"] });
    qc.invalidateQueries({ queryKey: ["research-companies"] });
    qc.invalidateQueries({ queryKey: ["research-jobs"] });
  };

  const runResearch = useMutation({
    mutationFn: (companyId: string) =>
      apiFetch<ResearchJob>(`/research/companies/${companyId}/run?sync=true`, { method: "POST" }),
    onSuccess: (job) => {
      setErrBanner(null);
      setBanner(
        `Research ${job.status}: crawled ${job.pages_crawled} page(s), ${job.evidence_found} evidence item(s), ${job.signals_found} workflow/signal mapping(s).`
      );
      invalidateAll();
    },
    onError: (e: Error) => setErrBanner(e.message),
  });

  const batchMutation = useMutation({
    mutationFn: (mode: "selected" | "all_eligible" | "retry_failed" | "refresh_outdated") =>
      apiFetch<{ matched_companies: number; jobs_queued: number; already_active: number }>("/research/batch", {
        method: "POST",
        body: JSON.stringify({
          mode,
          company_ids: mode === "selected" ? selectedIds : [],
          stale_days: 30,
          limit: 100,
        }),
      }),
    onSuccess: (res, mode) => {
      setErrBanner(null);
      setBanner(
        `Batch (${mode.replace("_", " ")}): matched ${res.matched_companies}, queued ${res.jobs_queued} durable job(s) (${res.already_active} already active).`
      );
      if (mode === "selected") setSelectedIds([]);
      invalidateAll();
    },
    onError: (e: Error) => setErrBanner(e.message),
  });

  const cancelJob = useMutation({
    mutationFn: (jobId: string) => apiFetch<ResearchJob>(`/research/jobs/${jobId}/cancel`, { method: "POST" }),
    onSuccess: () => {
      setBanner("Research job cancelled.");
      invalidateAll();
    },
  });

  const retryJob = useMutation({
    mutationFn: (jobId: string) => apiFetch<ResearchJob>(`/research/jobs/${jobId}/retry`, { method: "POST" }),
    onSuccess: () => {
      setBanner("Research job re-queued.");
      invalidateAll();
    },
  });

  const handleExport = () => {
    const p = new URLSearchParams();
    if (categoryFilter) p.set("insurance_category", categoryFilter);
    if (statusFilter) p.set("research_status", statusFilter);
    if (fitFilter) p.set("fit_tier", fitFilter);
    const qs = p.toString();
    downloadCsv(`/research/export.csv${qs ? `?${qs}` : ""}`, "ramain_research_results.csv");
  };

  return (
    <AppShell
      title="Company Research & Workflow Intelligence"
      subtitle="Investigate discovered companies for verified operational workflows, systems, and RamAIn automation opportunities"
      actions={
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={handleExport}>
            <Download className="h-3.5 w-3.5" />
            Export CSV
          </Button>
          <Button size="sm" variant="outline" onClick={() => batchMutation.mutate("retry_failed")} disabled={batchMutation.isPending}>
            <RotateCcw className="h-3.5 w-3.5" />
            Retry Failed
          </Button>
          <Button size="sm" variant="outline" onClick={() => batchMutation.mutate("refresh_outdated")} disabled={batchMutation.isPending}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Outdated
          </Button>
          <Button size="sm" onClick={() => batchMutation.mutate("all_eligible")} disabled={batchMutation.isPending}>
            <Play className="h-3.5 w-3.5" />
            Research All Eligible
          </Button>
        </div>
      }
    >
      <div className="space-y-6">
        {banner && (
          <div className="rounded-md border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-xs text-indigo-800">{banner}</div>
        )}
        {errBanner && (
          <div className="rounded-md border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">{errBanner}</div>
        )}

        {/* Overview KPI Strip (real DB counts only) */}
        <div className="grid gap-3 grid-cols-2 md:grid-cols-4 lg:grid-cols-7">
          {[
            ["Total", overview?.total_companies ?? 0],
            ["Researched", overview?.companies_researched ?? 0],
            ["In Progress", overview?.research_in_progress ?? 0],
            ["Direct Evidence", overview?.with_direct_evidence ?? 0],
            ["Indirect Only", overview?.indirect_evidence_only ?? 0],
            ["Insufficient Info", overview?.insufficient_information ?? 0],
            ["Strong Fit (80+)", overview?.strong_research_fit ?? 0],
          ].map(([label, val]) => (
            <Card key={String(label)}>
              <CardContent className="p-3">
                <div className="text-[11px] text-muted-foreground">{label}</div>
                <div className="mt-1 text-xl font-bold">{val}</div>
              </CardContent>
            </Card>
          ))}
        </div>

        <div className="grid gap-4 lg:grid-cols-4">
          <Card className="lg:col-span-3">
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>Researched Companies ({companiesPage?.total ?? 0})</CardTitle>
                  <CardDescription>
                    Research fit score (25/25/20/15/15) measures operational automation evidence — NOT buying intent.
                  </CardDescription>
                </div>
                {selectedIds.length > 0 && (
                  <Button size="sm" onClick={() => batchMutation.mutate("selected")} disabled={batchMutation.isPending}>
                    Research Selected ({selectedIds.length})
                  </Button>
                )}
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <Input className="w-44" placeholder="Search company..." value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
                <Select className="w-44" value={categoryFilter} onChange={(e) => { setCategoryFilter(e.target.value); setPage(1); }}>
                  <option value="">All Categories</option>
                  <option value="pc_carrier">P&amp;C Carrier</option>
                  <option value="mga">MGA</option>
                  <option value="tpa">TPA</option>
                  <option value="insurance_brokerage">Insurance Brokerage</option>
                  <option value="claims_management">Claims Management</option>
                </Select>
                <Select className="w-44" value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}>
                  <option value="">All Statuses</option>
                  <option value="not_researched">Not Researched</option>
                  <option value="pending">Pending</option>
                  <option value="queued">Queued</option>
                  <option value="in_progress">In Progress</option>
                  <option value="completed">Completed</option>
                  <option value="insufficient_information">Insufficient Info</option>
                  <option value="needs_manual_verification">Needs Manual Verification</option>
                  <option value="failed">Failed</option>
                </Select>
                <Select className="w-40" value={fitFilter} onChange={(e) => { setFitFilter(e.target.value); setPage(1); }}>
                  <option value="">All Fit Tiers</option>
                  <option value="strong_fit">Strong (80–100)</option>
                  <option value="potential_fit">Potential (60–79)</option>
                  <option value="weak_fit">Weak (40–59)</option>
                  <option value="insufficient_evidence">Insufficient (0–39)</option>
                </Select>
                <Select className="w-36" value={strengthFilter} onChange={(e) => { setStrengthFilter(e.target.value); setPage(1); }}>
                  <option value="">Any Evidence</option>
                  <option value="direct">Has Direct</option>
                  <option value="indirect">Indirect Only</option>
                  <option value="none">No Evidence</option>
                </Select>
                <Select className="w-36" value={completenessFilter} onChange={(e) => { setCompletenessFilter(e.target.value); setPage(1); }}>
                  <option value="">All Records</option>
                  <option value="complete">Complete Identity</option>
                  <option value="incomplete">Incomplete</option>
                </Select>
              </div>
            </CardHeader>
            <CardContent>
              {!companiesPage || companiesPage.items.length === 0 ? (
                <EmptyState
                  icon={FileSearch}
                  title="No matching companies"
                  description="Discover US insurance companies in Step 1 first or adjust your filters."
                  action={
                    <Link href="/discovery">
                      <Button size="sm">Go to Discovery</Button>
                    </Link>
                  }
                />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-border text-muted-foreground">
                      <tr>
                        <th className="py-2 pr-2"></th>
                        <th className="py-2 pr-3 font-medium">Company &amp; Category</th>
                        <th className="py-2 pr-3 font-medium">Status</th>
                        <th className="py-2 pr-3 font-medium">Research Score</th>
                        <th className="py-2 pr-3 font-medium">Evidence</th>
                        <th className="py-2 pr-3 font-medium">Confidence</th>
                        <th className="py-2 pr-3 font-medium">Last Researched</th>
                        <th className="py-2 text-right font-medium">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/70">
                      {companiesPage.items.map((c) => (
                        <tr key={c.id} className="hover:bg-muted/30">
                          <td className="py-2.5 pr-2">
                            <input
                              type="checkbox"
                              checked={selectedIds.includes(c.id)}
                              onChange={(e) =>
                                setSelectedIds((prev) =>
                                  e.target.checked ? [...prev, c.id] : prev.filter((id) => id !== c.id)
                                )
                              }
                            />
                          </td>
                          <td className="py-2.5 pr-3">
                            <Link href={`/companies/${c.id}`} className="font-semibold hover:text-primary">
                              {c.name}
                            </Link>
                            <div className="text-[11px] text-muted-foreground">
                              {c.insurance_category || "other"} · {c.location || c.domain}
                            </div>
                          </td>
                          <td className="py-2.5 pr-3">
                            <Badge tone={statusTone(c.research_status)}>{c.research_status.replace(/_/g, " ")}</Badge>
                          </td>
                          <td className="py-2.5 pr-3">
                            <div className="flex items-center gap-1.5">
                              <span className="font-bold">{c.research_score ?? "—"}</span>
                              <Badge tone={fitTone(c.research_fit_tier)}>{fitLabel(c.research_fit_tier)}</Badge>
                            </div>
                          </td>
                          <td className="py-2.5 pr-3">
                            <span>{c.direct_evidence_count} direct</span>
                            <span className="text-muted-foreground"> / {c.indirect_evidence_count} indirect</span>
                            {c.workflow_count > 0 && (
                              <div className="text-[10px] text-primary">{c.workflow_count} workflow(s)</div>
                            )}
                          </td>
                          <td className="py-2.5 pr-3 capitalize">{c.research_confidence || "—"}</td>
                          <td className="py-2.5 pr-3 text-[11px] text-muted-foreground">
                            {c.last_researched_at ? new Date(c.last_researched_at).toLocaleDateString() : "Never"}
                          </td>
                          <td className="py-2.5 text-right">
                            <div className="flex justify-end gap-1.5">
                              <Button size="sm" variant="outline" onClick={() => runResearch.mutate(c.id)} disabled={runResearch.isPending}>
                                <Play className="h-3 w-3" />
                                Run
                              </Button>
                              <Link href={`/companies/${c.id}`}>
                                <Button size="sm">Profile</Button>
                              </Link>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <div className="mt-4 flex items-center justify-between text-xs text-muted-foreground">
                    <span>
                      Page {page} of {Math.max(1, Math.ceil((companiesPage.total || 0) / 25))}
                    </span>
                    <div className="flex gap-2">
                      <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                        Previous
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={page * 25 >= (companiesPage.total || 0)}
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

          <Card>
            <CardHeader>
              <CardTitle>Durable Research Queue</CardTitle>
              <CardDescription>Persisted DB jobs &amp; retries</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {!jobs || jobs.length === 0 ? (
                <p className="text-xs text-muted-foreground">No jobs queued yet.</p>
              ) : (
                jobs.slice(0, 12).map((job) => (
                  <div key={job.id} className="rounded-md border border-border p-2.5 text-xs">
                    <div className="flex items-center justify-between">
                      <Link href={`/companies/${job.company_id}`} className="font-medium hover:underline">
                        {job.company_id.slice(0, 8)}
                      </Link>
                      <Badge tone={statusTone(job.status)}>{job.status}</Badge>
                    </div>
                    <div className="mt-1 text-[11px] text-muted-foreground">
                      Pages: {job.pages_crawled} · Ev: {job.evidence_found} · Wf: {job.signals_found}
                    </div>
                    {(job.status === "queued" || job.status === "running") && (
                      <div className="mt-1.5 space-y-1">
                        <div className="h-1.5 w-full overflow-hidden rounded bg-muted">
                          <div className="h-full bg-primary" style={{ width: `${Math.min(100, Math.max(0, job.progress_pct ?? 0))}%` }} />
                        </div>
                        <div className="flex items-center justify-between text-[10px] text-muted-foreground">
                          <span>{job.current_step || job.status}</span>
                          <Button size="sm" variant="ghost" onClick={() => cancelJob.mutate(job.id)}>
                            Cancel
                          </Button>
                        </div>
                      </div>
                    )}
                    {job.error_message && <div className="mt-1 text-[11px] text-rose-600">{job.error_message}</div>}
                    {(job.status === "failed" || job.status === "cancelled") && (
                      <div className="mt-1.5">
                        <Button size="sm" variant="outline" onClick={() => retryJob.mutate(job.id)}>
                          Retry
                        </Button>
                      </div>
                    )}
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </AppShell>
  );
}
