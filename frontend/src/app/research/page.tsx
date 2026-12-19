"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileSearch, Play, RefreshCw } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { Company, PaginatedResponse, ResearchJob } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Select } from "@/components/ui/input";

export default function ResearchIndexPage() {
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
  const [banner, setBanner] = useState<string | null>(null);

  const { data: companies } = useQuery({
    queryKey: ["companies-research", statusFilter],
    queryFn: () => {
      const p = new URLSearchParams({ page_size: "50" });
      if (statusFilter) p.set("research_status", statusFilter);
      return apiFetch<PaginatedResponse<Company>>(`/companies?${p.toString()}`);
    },
  });

  const { data: jobs } = useQuery({
    queryKey: ["research-jobs"],
    queryFn: () => apiFetch<ResearchJob[]>("/research/jobs"),
  });

  const runResearch = useMutation({
    mutationFn: (companyId: string) =>
      apiFetch<ResearchJob>(`/research/companies/${companyId}/run?sync=true`, { method: "POST" }),
    onSuccess: (job) => {
      setBanner(
        `Research ${job.status}: crawled ${job.pages_crawled} pages, extracted ${job.evidence_found} evidence items and ${job.signals_found} operational signals.`
      );
      qc.invalidateQueries({ queryKey: ["companies-research"] });
      qc.invalidateQueries({ queryKey: ["research-jobs"] });
    },
  });

  const cancelJob = useMutation({
    mutationFn: (jobId: string) => apiFetch<ResearchJob>(`/research/jobs/${jobId}/cancel`, { method: "POST" }),
    onSuccess: () => {
      setBanner("Research job cancelled.");
      qc.invalidateQueries({ queryKey: ["research-jobs"] });
      qc.invalidateQueries({ queryKey: ["companies-research"] });
    },
  });

  const retryJob = useMutation({
    mutationFn: (jobId: string) => apiFetch<ResearchJob>(`/research/jobs/${jobId}/retry`, { method: "POST" }),
    onSuccess: () => {
      setBanner("Research job re-queued for durable worker.");
      qc.invalidateQueries({ queryKey: ["research-jobs"] });
      qc.invalidateQueries({ queryKey: ["companies-research"] });
    },
  });

  return (
    <AppShell
      title="Company Research & Problem Intelligence"
      subtitle="Examine public website evidence separately from AI operational problem hypotheses"
      actions={
        <Select className="w-44" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="">All Statuses</option>
          <option value="pending">Pending</option>
          <option value="completed">Completed</option>
          <option value="failed">Failed</option>
        </Select>
      }
    >
      <div className="space-y-6">
        {banner && (
          <div className="rounded-md border border-indigo-200 bg-indigo-50 px-4 py-2.5 text-xs text-indigo-800">
            {banner}
          </div>
        )}

        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle>Companies for Operational Research</CardTitle>
              <CardDescription>Click Inspect to view observed sources, evidence excerpts, and RamAIn use-case mappings</CardDescription>
            </CardHeader>
            <CardContent>
              {!companies || companies.items.length === 0 ? (
                <EmptyState
                  icon={FileSearch}
                  title="No companies queued for research"
                  description="Import companies in Company Discovery first."
                  action={
                    <Link href="/discovery">
                      <Button size="sm">Go to Discovery</Button>
                    </Link>
                  }
                />
              ) : (
                <div className="divide-y divide-border">
                  {companies.items.map((c) => (
                    <div key={c.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                      <div>
                        <Link href={`/companies/${c.id}`} className="text-sm font-semibold hover:text-primary">
                          {c.name}
                        </Link>
                        <div className="text-xs text-muted-foreground">
                          {c.domain} · {c.industry} · Score {c.lead_score ?? 0}
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge
                          tone={
                            c.research_status === "completed"
                              ? "success"
                              : c.research_status === "failed"
                                ? "danger"
                                : "warning"
                          }
                        >
                          {c.research_status}
                        </Badge>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => runResearch.mutate(c.id)}
                          disabled={runResearch.isPending}
                        >
                          {c.research_status === "completed" ? (
                            <RefreshCw className="h-3 w-3" />
                          ) : (
                            <Play className="h-3 w-3" />
                          )}
                          Run Research
                        </Button>
                        <Link href={`/companies/${c.id}`}>
                          <Button size="sm">View Intelligence</Button>
                        </Link>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Recent Research Jobs</CardTitle>
              <CardDescription>Crawl & extraction telemetry</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {!jobs || jobs.length === 0 ? (
                <p className="text-xs text-muted-foreground">No research jobs executed yet.</p>
              ) : (
                jobs.slice(0, 12).map((job) => (
                  <div key={job.id} className="rounded-md border border-border p-2.5 text-xs">
                    <div className="flex items-center justify-between">
                      <Link href={`/companies/${job.company_id}`} className="font-medium hover:underline">
                        Company {job.company_id.slice(0, 8)}
                      </Link>
                      <Badge
                        tone={
                          job.status === "completed"
                            ? "success"
                            : job.status === "failed"
                              ? "danger"
                              : "warning"
                        }
                      >
                        {job.status}
                      </Badge>
                    </div>
                    <div className="mt-1 text-[11px] text-muted-foreground">
                      Pages: {job.pages_crawled} · Evidence: {job.evidence_found} · Signals: {job.signals_found} · Attempt {job.attempts ?? 1}/{job.max_attempts ?? 3}
                    </div>
                    {(job.status === "queued" || job.status === "running") && (
                      <div className="mt-1.5 space-y-1">
                        <div className="h-1.5 w-full overflow-hidden rounded bg-muted">
                          <div
                            className="h-full bg-primary transition-all"
                            style={{ width: `${Math.min(100, Math.max(0, job.progress_pct ?? 0))}%` }}
                          />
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
