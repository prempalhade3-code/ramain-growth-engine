"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileSearch, Play, RefreshCw, RotateCcw } from "lucide-react";
import { apiFetch, downloadCsv } from "@/lib/api";
import type { ResearchJob } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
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
        `Research ${job.status}: crawled ${job.pages_crawled} page(s), found ${job.evidence_found} evidence item(s).`
      );
      invalidateAll();
    },
    onError: () => setErrBanner("Research could not be completed for this company."),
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
      setBanner(`Queued ${res.jobs_queued} research job(s) (${res.already_active} already active).`);
      if (mode === "selected") setSelectedIds([]);
      invalidateAll();
    },
    onError: () => setErrBanner("Could not queue batch research jobs."),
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
      title="Company Research"
      subtitle="Review operational workflows, supporting evidence, and research fit scores"
      actions={
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={handleExport}>
            <Download className="h-4 w-4" />
            Export CSV
          </Button>
          <Button size="sm" variant="outline" onClick={() => batchMutation.mutate("retry_failed")} disabled={batchMutation.isPending}>
            <RotateCcw className="h-4 w-4" />
            Retry Failed
          </Button>
          <Button size="sm" variant="outline" onClick={() => batchMutation.mutate("refresh_outdated")} disabled={batchMutation.isPending}>
            <RefreshCw className="h-4 w-4" />
            Refresh Outdated
          </Button>
          <Button size="sm" onClick={() => batchMutation.mutate("all_eligible")} disabled={batchMutation.isPending}>
            <Play className="h-4 w-4" />
            Research All Eligible
          </Button>
        </div>
      }
    >
      <div className="space-y-8">
        {banner && <Banner tone="info" message={banner} onDismiss={() => setBanner(null)} />}
        {errBanner && <Banner tone="error" message={errBanner} onDismiss={() => setErrBanner(null)} />}

        {/* Summary KPI Grid */}
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {[
            ["Total Companies", overview?.total_companies ?? 0],
            ["Researched", overview?.companies_researched ?? 0],
            ["Direct Evidence", overview?.with_direct_evidence ?? 0],
            ["Insufficient Info", overview?.insufficient_information ?? 0],
          ].map(([label, val]) => (
            <Card key={String(label)}>
              <CardContent className="p-6">
                <div className="text-sm font-medium text-muted-foreground">{label}</div>
                <div className="mt-2.5 text-3xl font-semibold text-foreground">{val}</div>
              </CardContent>
            </Card>
          ))}
        </div>

        {/* Filters */}
        <Card>
          <CardContent className="grid gap-4 p-5 sm:grid-cols-2 lg:grid-cols-3">
            <Input
              placeholder="Search company name"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
            <Select value={categoryFilter} onChange={(e) => { setCategoryFilter(e.target.value); setPage(1); }}>
              <option value="">All categories</option>
              <option value="pc_carrier">P&amp;C Carrier</option>
              <option value="mga">MGA</option>
              <option value="tpa">TPA</option>
              <option value="insurance_brokerage">Insurance Brokerage</option>
              <option value="claims_management">Claims Management</option>
            </Select>
            <Select value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}>
              <option value="">All statuses</option>
              <option value="not_researched">Not researched</option>
              <option value="pending">Pending</option>
              <option value="queued">Queued</option>
              <option value="in_progress">In progress</option>
              <option value="completed">Completed</option>
              <option value="insufficient_information">Insufficient info</option>
              <option value="needs_manual_verification">Needs manual verification</option>
              <option value="failed">Failed</option>
            </Select>
            <Select value={fitFilter} onChange={(e) => { setFitFilter(e.target.value); setPage(1); }}>
              <option value="">All fit tiers</option>
              <option value="strong_fit">Strong fit (80–100)</option>
              <option value="potential_fit">Potential fit (60–79)</option>
              <option value="weak_fit">Weak fit (40–59)</option>
              <option value="insufficient_evidence">Insufficient (0–39)</option>
            </Select>
            <Select value={strengthFilter} onChange={(e) => { setStrengthFilter(e.target.value); setPage(1); }}>
              <option value="">Any evidence strength</option>
              <option value="direct">Has direct evidence</option>
              <option value="indirect">Indirect evidence only</option>
              <option value="none">No evidence</option>
            </Select>
            <Select value={completenessFilter} onChange={(e) => { setCompletenessFilter(e.target.value); setPage(1); }}>
              <option value="">All records</option>
              <option value="complete">Complete identity</option>
              <option value="incomplete">Incomplete identity</option>
            </Select>
          </CardContent>
        </Card>

        {/* Research Table */}
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <CardTitle>Companies ({companiesPage?.total ?? 0})</CardTitle>
                <CardDescription>
                  Open any company profile to inspect direct evidence, indirect evidence, and hypotheses.
                </CardDescription>
              </div>
              {selectedIds.length > 0 && (
                <Button size="sm" onClick={() => batchMutation.mutate("selected")} disabled={batchMutation.isPending}>
                  Research Selected ({selectedIds.length})
                </Button>
              )}
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {!companiesPage || companiesPage.items.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  icon={FileSearch}
                  title="No matching companies"
                  description="Discover companies first or adjust your filters."
                  action={
                    <Link href="/discovery">
                      <Button variant="outline">Discover Companies</Button>
                    </Link>
                  }
                />
              </div>
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full text-left">
                    <thead className="border-b border-border bg-muted/40">
                      <tr>
                        <th className="w-10 px-4 py-3.5" aria-label="Select" />
                        <th className="px-4 py-3.5">Company</th>
                        <th className="px-4 py-3.5">Status</th>
                        <th className="px-4 py-3.5">Research Score</th>
                        <th className="px-4 py-3.5">Evidence</th>
                        <th className="px-4 py-3.5">Confidence</th>
                        <th className="px-4 py-3.5">Last Researched</th>
                        <th className="px-6 py-3.5 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {companiesPage.items.map((c) => (
                        <tr key={c.id} className="hover:bg-muted/30">
                          <td className="px-4 py-4">
                            <input
                              type="checkbox"
                              aria-label={`Select ${c.name}`}
                              checked={selectedIds.includes(c.id)}
                              onChange={(e) =>
                                setSelectedIds((prev) =>
                                  e.target.checked ? [...prev, c.id] : prev.filter((id) => id !== c.id)
                                )
                              }
                            />
                          </td>
                          <td className="px-4 py-4">
                            <Link href={`/companies/${c.id}`} className="font-medium text-foreground hover:text-primary">
                              {c.name}
                            </Link>
                            <div className="mt-0.5 text-[13px] text-muted-foreground">
                              {c.location || c.domain}
                            </div>
                          </td>
                          <td className="px-4 py-4">
                            <Badge tone={statusTone(c.research_status)}>
                              <span className="capitalize">{c.research_status.replace(/_/g, " ")}</span>
                            </Badge>
                          </td>
                          <td className="px-4 py-4">
                            <div className="flex items-center gap-2">
                              <span className="font-semibold text-foreground">{c.research_score ?? "—"}</span>
                              <Badge tone={fitTone(c.research_fit_tier)}>{fitLabel(c.research_fit_tier)}</Badge>
                            </div>
                          </td>
                          <td className="px-4 py-4 text-muted-foreground">
                            {c.direct_evidence_count} direct · {c.indirect_evidence_count} indirect
                          </td>
                          <td className="px-4 py-4 capitalize text-muted-foreground">{c.research_confidence || "—"}</td>
                          <td className="px-4 py-4 text-muted-foreground">
                            {c.last_researched_at ? new Date(c.last_researched_at).toLocaleDateString() : "Never"}
                          </td>
                          <td className="px-6 py-4 text-right">
                            <div className="flex justify-end gap-2">
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => runResearch.mutate(c.id)}
                                disabled={runResearch.isPending}
                              >
                                <Play className="h-3.5 w-3.5" />
                                Research
                              </Button>
                              <Link href={`/companies/${c.id}`}>
                                <Button size="sm" variant="secondary">
                                  View Details
                                </Button>
                              </Link>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="flex items-center justify-between border-t border-border px-6 py-4 text-sm text-muted-foreground">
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
              </>
            )}
          </CardContent>
        </Card>

        {/* Background Research Jobs */}
        {jobs && jobs.length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Recent Research Jobs</CardTitle>
              <CardDescription>Track queued, running, and completed background research jobs.</CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="border-b border-border bg-muted/40">
                    <tr>
                      <th className="px-6 py-3.5">Company</th>
                      <th className="px-4 py-3.5">Status</th>
                      <th className="px-4 py-3.5">Pages</th>
                      <th className="px-4 py-3.5">Evidence</th>
                      <th className="px-4 py-3.5">Notes</th>
                      <th className="px-6 py-3.5 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {jobs.slice(0, 10).map((job) => (
                      <tr key={job.id}>
                        <td className="px-6 py-3.5">
                          <Link href={`/companies/${job.company_id}`} className="font-medium text-primary hover:underline">
                            View company
                          </Link>
                        </td>
                        <td className="px-4 py-3.5">
                          <Badge tone={statusTone(job.status)}>
                            <span className="capitalize">{job.status}</span>
                          </Badge>
                        </td>
                        <td className="px-4 py-3.5 text-muted-foreground">{job.pages_crawled}</td>
                        <td className="px-4 py-3.5 text-muted-foreground">{job.evidence_found}</td>
                        <td className="max-w-md truncate px-4 py-3.5 text-[13px] text-muted-foreground">
                          {job.error_message || job.current_step || "—"}
                        </td>
                        <td className="px-6 py-3.5 text-right">
                          {(job.status === "queued" || job.status === "running") && (
                            <Button size="sm" variant="ghost" onClick={() => cancelJob.mutate(job.id)}>
                              Cancel
                            </Button>
                          )}
                          {(job.status === "failed" || job.status === "cancelled") && (
                            <Button size="sm" variant="outline" onClick={() => retryJob.mutate(job.id)}>
                              Retry
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        )}
      </div>
    </AppShell>
  );
}
