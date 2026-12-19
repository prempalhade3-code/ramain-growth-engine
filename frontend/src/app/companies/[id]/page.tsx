"use client";

import React, { use, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, ExternalLink, Mail, Play, Plus, ShieldAlert } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { CompanyDetail } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";

export default function CompanyDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const qc = useQueryClient();
  const [sourceUrl, setSourceUrl] = useState("");
  const [observedFact, setObservedFact] = useState("");
  const [excerpt, setExcerpt] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const { data: company, isLoading } = useQuery({
    queryKey: ["company", id],
    queryFn: () => apiFetch<CompanyDetail>(`/companies/${id}`),
  });

  const runResearch = useMutation({
    mutationFn: () => apiFetch(`/research/companies/${id}/run?sync=true`, { method: "POST" }),
    onSuccess: () => {
      setNotice("Research completed and score recalculated.");
      qc.invalidateQueries({ queryKey: ["company", id] });
    },
  });

  const addEvidence = useMutation({
    mutationFn: () =>
      apiFetch(`/evidence/companies/${id}`, {
        method: "POST",
        body: JSON.stringify({
          source_url: sourceUrl,
          page_type: "manual",
          observed_fact: observedFact,
          excerpt,
          reanalyze_signals: true,
        }),
      }),
    onSuccess: () => {
      setSourceUrl("");
      setObservedFact("");
      setExcerpt("");
      setNotice("Observed evidence recorded and operational signals updated.");
      qc.invalidateQueries({ queryKey: ["company", id] });
    },
  });

  const verifySignal = useMutation({
    mutationFn: (signalId: string) => apiFetch(`/signals/${signalId}/verify?verified=true`, { method: "PATCH" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["company", id] }),
  });

  const generateDraft = useMutation({
    mutationFn: () => apiFetch("/outreach/generate", { method: "POST", body: JSON.stringify({ company_id: id }) }),
    onSuccess: () => setNotice("Personalized outreach draft created. Open Outreach to review and approve."),
  });

  return (
    <AppShell
      title={company ? company.name : "Company Intelligence"}
      subtitle={company ? `${company.domain} · ${company.industry} · ${company.country}` : "Loading company profile"}
      actions={
        <>
          <Link href="/research">
            <Button variant="outline" size="sm">
              <ArrowLeft className="h-3.5 w-3.5" />
              Back
            </Button>
          </Link>
          <Button size="sm" variant="outline" onClick={() => runResearch.mutate()} disabled={runResearch.isPending}>
            <Play className="h-3.5 w-3.5" />
            {runResearch.isPending ? "Researching..." : "Run Public Research"}
          </Button>
          <Button size="sm" onClick={() => generateDraft.mutate()} disabled={generateDraft.isPending}>
            <Mail className="h-3.5 w-3.5" />
            Generate Outreach
          </Button>
        </>
      }
    >
      {isLoading || !company ? (
        <p className="text-sm text-muted-foreground">Loading company intelligence...</p>
      ) : (
        <div className="space-y-6">
          {notice && (
            <div className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">
              {notice}
            </div>
          )}

          {/* Profile Header */}
          <div className="grid gap-4 md:grid-cols-4">
            <Card className="md:col-span-3">
              <CardHeader>
                <CardTitle>Company Profile</CardTitle>
                <CardDescription>
                  <a href={company.website} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                    {company.website} <ExternalLink className="h-3 w-3" />
                  </a>
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <p className="text-foreground">{company.description || "No public description extracted yet."}</p>
                <div className="flex flex-wrap gap-2 pt-2">
                  <Badge tone="info">Source: {company.discovery_source}</Badge>
                  <Badge tone="outline">Research: {company.research_status}</Badge>
                  <Badge tone="outline">Stage: {company.pipeline_stage || "discovered"}</Badge>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Lead Score</CardTitle>
                <CardDescription>Evidence-backed fit</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold">{company.lead_score ?? 0} / 100</div>
                <div className="mt-2">
                  <Badge
                    tone={
                      company.priority === "high" ? "success" : company.priority === "medium" ? "warning" : "outline"
                    }
                  >
                    {(company.priority || "low").toUpperCase()} PRIORITY
                  </Badge>
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Evidence vs Interpretation Split */}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Observed Public Evidence ({company.evidence.length})</CardTitle>
                <CardDescription>Factual excerpts captured from public URLs — never AI guesses</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {company.evidence.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No evidence recorded yet. Run research or add manually below.</p>
                ) : (
                  company.evidence.map((ev) => (
                    <div key={ev.id} className="rounded-md border border-border p-3 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <Badge tone="outline">{ev.page_type}</Badge>
                        <a href={ev.source_url} target="_blank" rel="noreferrer" className="truncate text-[11px] text-primary hover:underline">
                          {ev.source_url}
                        </a>
                      </div>
                      <p className="mt-2 font-medium text-foreground">{ev.observed_fact}</p>
                      <blockquote className="mt-1.5 border-l-2 border-primary/40 pl-2.5 text-muted-foreground italic">
                        &ldquo;{ev.excerpt}&rdquo;
                      </blockquote>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Possible Operational Problems & RamAIn Fit ({company.signals.length})</CardTitle>
                <CardDescription>Hypotheses inferred from evidence — verify with human review</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {company.signals.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No operational workflow signals detected yet.</p>
                ) : (
                  company.signals.map((sig) => (
                    <div key={sig.id} className="rounded-md border border-border p-3 text-xs">
                      <div className="flex items-center justify-between">
                        <Badge tone={sig.confidence_level === "high" ? "info" : "warning"}>
                          {sig.signal_category.replace(/_/g, " ")} ({sig.confidence_level})
                        </Badge>
                        {sig.is_verified_by_human ? (
                          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700">
                            <CheckCircle2 className="h-3.5 w-3.5" /> Verified
                          </span>
                        ) : (
                          <Button size="sm" variant="ghost" onClick={() => verifySignal.mutate(sig.id)}>
                            Mark Verified
                          </Button>
                        )}
                      </div>
                      <p className="mt-2 font-medium text-foreground">{sig.possible_problem}</p>
                      <p className="mt-1 text-muted-foreground">
                        <span className="font-semibold text-foreground">RamAIn Use Case:</span> {sig.ramain_use_case}
                      </p>
                      {sig.missing_information && (
                        <p className="mt-1.5 flex items-start gap-1 text-[11px] text-amber-700">
                          <ShieldAlert className="mt-0.5 h-3 w-3 shrink-0" />
                          <span>Missing: {sig.missing_information}</span>
                        </p>
                      )}
                    </div>
                  ))
                )}
              </CardContent>
            </Card>
          </div>

          {/* Add Manual Observed Evidence */}
          <Card>
            <CardHeader>
              <CardTitle>Log Manual Observed Evidence</CardTitle>
              <CardDescription>Record a verified public job posting, case study, or website excerpt</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-3 md:grid-cols-2">
              <Input
                placeholder="Source URL (e.g. https://company.com/careers/ap-specialist)"
                value={sourceUrl}
                onChange={(e) => setSourceUrl(e.target.value)}
              />
              <Input
                placeholder="Observed fact summary (e.g. Job description cites manual invoice entry)"
                value={observedFact}
                onChange={(e) => setObservedFact(e.target.value)}
              />
              <Textarea
                className="md:col-span-2"
                placeholder="Exact excerpt from public source..."
                value={excerpt}
                onChange={(e) => setExcerpt(e.target.value)}
              />
              <div>
                <Button
                  onClick={() => addEvidence.mutate()}
                  disabled={!sourceUrl.trim() || !observedFact.trim() || !excerpt.trim() || addEvidence.isPending}
                >
                  <Plus className="h-4 w-4" />
                  Save Evidence & Re-score
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </AppShell>
  );
}
