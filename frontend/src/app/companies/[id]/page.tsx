"use client";

import React, { use, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, ExternalLink, Play, Plus } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { CompanyDetail, Evidence, OperationalSignal } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";
import { Tabs } from "@/components/ui/tabs";

interface ResearchProfilePayload {
  company_id: string;
  research_status: string;
  research_score?: number | null;
  research_fit_tier?: string | null;
  research_confidence?: string | null;
  research_score_breakdown?: Record<string, { points?: number; max?: number; reason?: string; evidence_ids?: string[] }>;
  research_score_override: boolean;
  research_score_override_reason?: string | null;
  research_conclusion?: string | null;
  last_researched_at?: string | null;
  profile?: {
    A_company_overview?: Record<string, unknown>;
    B_operational_overview?: { what_company_does?: string; relevant_departments?: string; publicly_established_workflows?: string[]; workflow_status?: string };
    C_technology_overview?: { identified_platforms?: Array<{ name: string; category: string }>; legacy_software_signals?: string[]; integration_evidence?: string[]; unknown_technology_information?: string };
    D_operational_problems_and_signals?: { manual_or_repetitive_tasks?: string[]; document_heavy_workflows?: string[]; operational_hiring_signals?: string[]; contradictory_evidence?: string[]; summary?: string };
    E_automation_opportunities?: Array<Record<string, unknown>>;
    F_research_quality?: { usable_sources?: number; direct_evidence_count?: number; indirect_evidence_count?: number; hypotheses_count?: number; contradictory_count?: number; overall_confidence?: string; missing_information?: string[]; last_researched_at?: string };
    G_final_conclusion?: { text?: string; worth_investigating?: boolean; research_score?: number; research_fit_tier?: string };
  };
  sources: Array<{ id: string; source_type: string; url: string; title?: string | null }>;
  evidence: Evidence[];
  workflows: OperationalSignal[];
}

function fitLabel(tier?: string | null): string {
  if (tier === "strong_fit") return "Strong fit";
  if (tier === "potential_fit") return "Potential fit";
  if (tier === "weak_fit") return "Weak fit";
  if (tier === "insufficient_evidence") return "Insufficient evidence";
  return "Not scored";
}

export default function CompanyDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const qc = useQueryClient();
  const [tab, setTab] = useState<"overview" | "evidence" | "workflows" | "score">("overview");
  const [sourceUrl, setSourceUrl] = useState("");
  const [observedFact, setObservedFact] = useState("");
  const [excerpt, setExcerpt] = useState("");
  const [overrideScore, setOverrideScore] = useState("");
  const [overrideReason, setOverrideReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: company, isLoading } = useQuery({
    queryKey: ["company", id],
    queryFn: () => apiFetch<CompanyDetail>(`/companies/${id}`),
  });

  const { data: rProfile } = useQuery({
    queryKey: ["research-profile", id],
    queryFn: () => apiFetch<ResearchProfilePayload>(`/research/companies/${id}/profile`),
  });

  const refreshAll = () => {
    qc.invalidateQueries({ queryKey: ["company", id] });
    qc.invalidateQueries({ queryKey: ["research-profile", id] });
  };

  const runResearch = useMutation({
    mutationFn: () => apiFetch(`/research/companies/${id}/run?sync=true`, { method: "POST" }),
    onSuccess: () => {
      setErrorMsg(null);
      setNotice("Company research updated.");
      refreshAll();
    },
    onError: () => setErrorMsg("Unable to refresh research for this company right now."),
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
      setErrorMsg(null);
      setSourceUrl("");
      setObservedFact("");
      setExcerpt("");
      setNotice("Observed evidence saved.");
      refreshAll();
    },
    onError: () => setErrorMsg("Check the source URL and required fields before saving evidence."),
  });

  const overrideResearch = useMutation({
    mutationFn: () =>
      apiFetch(`/research/companies/${id}/score-override`, {
        method: "POST",
        body: JSON.stringify({ score: Number(overrideScore), reason: overrideReason }),
      }),
    onSuccess: () => {
      setErrorMsg(null);
      setOverrideReason("");
      setNotice("Research score override saved.");
      refreshAll();
    },
    onError: () => setErrorMsg("Provide a score from 0 to 100 and a short reason."),
  });

  const verifySignal = useMutation({
    mutationFn: (signalId: string) => apiFetch(`/signals/${signalId}/verify?verified=true`, { method: "PATCH" }),
    onSuccess: () => {
      setNotice("Use case marked verified.");
      refreshAll();
    },
    onError: () => setErrorMsg("Could not update verification status."),
  });

  const prof = rProfile?.profile || {};
  const secB = prof.B_operational_overview;
  const secC = prof.C_technology_overview;
  const secF = prof.F_research_quality;
  const secG = prof.G_final_conclusion;
  const directItems = (rProfile?.evidence || []).filter((e) => !e.is_contradictory && e.evidence_level === "DIRECT");
  const indirectItems = (rProfile?.evidence || []).filter((e) => !e.is_contradictory && e.evidence_level !== "DIRECT");
  const contraItems = (rProfile?.evidence || []).filter((e) => e.is_contradictory);

  return (
    <AppShell
      title={company ? company.name : "Company Details"}
      subtitle={company ? `${company.insurance_category?.replace(/_/g, " ") || company.industry} · ${company.location || company.country}` : "Loading company profile"}
      actions={
        <div className="flex flex-wrap gap-2">
          <Link href="/research">
            <Button variant="outline" size="sm">
              <ArrowLeft className="h-4 w-4" />
              Back to Research
            </Button>
          </Link>
          <Button size="sm" onClick={() => runResearch.mutate()} disabled={runResearch.isPending}>
            <Play className="h-4 w-4" />
            {runResearch.isPending ? "Researching..." : "Research Company"}
          </Button>
        </div>
      }
    >
      {isLoading || !company ? (
        <p className="text-sm text-muted-foreground">Loading company details...</p>
      ) : (
        <div className="space-y-8">
          {notice && <Banner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
          {errorMsg && <Banner tone="error" message={errorMsg} onDismiss={() => setErrorMsg(null)} />}

          {/* Summary Strip */}
          <div className="grid gap-4 lg:grid-cols-12">
            <Card className="lg:col-span-9">
              <CardContent className="space-y-4 p-6">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    {company.website ? (
                      <a
                        href={company.website}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
                      >
                        {company.website}
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    ) : (
                      <span className="text-sm text-muted-foreground">Official website not verified yet</span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="outline">
                      <span className="capitalize">{rProfile?.research_status?.replace(/_/g, " ") || company.research_status}</span>
                    </Badge>
                    <Badge tone="outline">
                      Confidence: {rProfile?.research_confidence || "none"}
                    </Badge>
                  </div>
                </div>
                <p className="text-[15px] leading-relaxed text-foreground">
                  {company.description || "No public company description has been captured yet."}
                </p>
                <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
                  <span>Last researched: {rProfile?.last_researched_at ? new Date(rProfile.last_researched_at).toLocaleDateString() : "Never"}</span>
                  <span>·</span>
                  <span>Source: <span className="capitalize">{company.discovery_source.replace(/_/g, " ")}</span></span>
                  {company.discovery_source_url && (
                    <>
                      <span>·</span>
                      <a href={company.discovery_source_url} target="_blank" rel="noreferrer" className="text-primary hover:underline">
                        Discovery source link
                      </a>
                    </>
                  )}
                </div>
              </CardContent>
            </Card>

            <Card className="lg:col-span-3">
              <CardContent className="flex h-full flex-col justify-between p-6">
                <div className="space-y-1">
                  <div className="text-sm font-medium text-muted-foreground">Research Fit Score</div>
                  <div className="text-3xl font-semibold text-foreground">
                    {rProfile?.research_score ?? "—"} <span className="text-base font-normal text-muted-foreground">/ 100</span>
                  </div>
                </div>
                <div className="mt-4">
                  <Badge
                    tone={
                      rProfile?.research_fit_tier === "strong_fit"
                        ? "success"
                        : rProfile?.research_fit_tier === "potential_fit"
                          ? "info"
                          : "outline"
                    }
                  >
                    {fitLabel(rProfile?.research_fit_tier)}
                  </Badge>
                </div>
              </CardContent>
            </Card>
          </div>

          <Tabs
            value={tab}
            onChange={setTab}
            tabs={[
              { value: "overview", label: "Overview" },
              { value: "evidence", label: "Evidence", count: rProfile?.evidence?.length ?? 0 },
              { value: "workflows", label: "Use Cases & Hypotheses", count: rProfile?.workflows?.length ?? 0 },
              { value: "score", label: "Score & Sources" },
            ]}
          />

          {tab === "overview" && (
            <div className="grid gap-6 lg:grid-cols-2">
              <Card className="lg:col-span-2">
                <CardHeader>
                  <CardTitle>Research Summary</CardTitle>
                  <CardDescription>Plain-language summary separating observed evidence from hypotheses.</CardDescription>
                </CardHeader>
                <CardContent>
                  <p className="text-[15px] leading-relaxed text-foreground">
                    {secG?.text || rProfile?.research_conclusion || "Not researched yet. Click Research Company to gather public evidence."}
                  </p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Operational Workflows</CardTitle>
                  <CardDescription>{secB?.workflow_status || "Pending research"}</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <p className="text-sm leading-relaxed text-foreground">
                    {secB?.what_company_does || "Not established yet."}
                  </p>
                  {secB?.publicly_established_workflows && secB.publicly_established_workflows.length > 0 ? (
                    <div className="flex flex-wrap gap-2">
                      {secB.publicly_established_workflows.map((wf) => (
                        <Badge key={wf} tone="info">
                          {wf}
                        </Badge>
                      ))}
                    </div>
                  ) : (
                    <p className="text-sm text-muted-foreground">No specific workflows established from public sources.</p>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Mentioned Technology</CardTitle>
                  <CardDescription>Only software platforms explicitly cited in public sources.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {secC?.identified_platforms && secC.identified_platforms.length > 0 ? (
                    <div className="flex flex-wrap gap-2">
                      {secC.identified_platforms.map((pl) => (
                        <Badge key={pl.name} tone="outline">
                          {pl.name} · {pl.category}
                        </Badge>
                      ))}
                    </div>
                  ) : (
                    <p className="text-sm text-muted-foreground">No software platforms named in accessible pages.</p>
                  )}
                  <p className="text-sm text-muted-foreground">
                    {secC?.unknown_technology_information || "Core systems and API availability require confirmation."}
                  </p>
                </CardContent>
              </Card>
            </div>
          )}

          {tab === "evidence" && (
            <div className="space-y-6">
              {contraItems.length > 0 && (
                <Card>
                  <CardHeader>
                    <CardTitle>Contradictory Evidence ({contraItems.length})</CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    {contraItems.map((ev) => (
                      <div key={ev.id} className="rounded-lg border border-rose-200 bg-rose-50/50 p-4 text-sm">
                        <p className="font-medium text-rose-900">{ev.evidence_title || ev.observed_fact}</p>
                        <p className="mt-1.5 italic text-rose-800">&ldquo;{ev.excerpt}&rdquo;</p>
                        <a href={ev.source_url} target="_blank" rel="noreferrer" className="mt-2 inline-block text-primary hover:underline">
                          View source
                        </a>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              )}

              <div className="grid gap-6 xl:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle>Direct Evidence ({directItems.length})</CardTitle>
                  <CardDescription>Observed operational tasks or system statements from public sources.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {directItems.length === 0 ? (
                    <p className="text-sm text-muted-foreground">No direct evidence found in public sources yet.</p>
                  ) : (
                    directItems.map((ev) => (
                      <div key={ev.id} className="space-y-2 rounded-lg border border-emerald-200 bg-emerald-50/30 p-5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge tone="success">Direct Evidence</Badge>
                            {ev.workflow_name && <Badge tone="outline">{ev.workflow_name}</Badge>}
                          </div>
                          <a href={ev.source_url} target="_blank" rel="noreferrer" className="text-sm text-primary hover:underline">
                            View source
                          </a>
                        </div>
                        <p className="text-sm font-medium text-foreground">{ev.evidence_title || ev.observed_fact}</p>
                        <blockquote className="border-l-2 border-emerald-400 pl-3.5 text-sm italic leading-relaxed text-muted-foreground">
                          &ldquo;{ev.excerpt}&rdquo;
                        </blockquote>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Indirect Evidence ({indirectItems.length})</CardTitle>
                  <CardDescription>Contextual references that require direct confirmation before outreach.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {indirectItems.length === 0 ? (
                    <p className="text-sm text-muted-foreground">No indirect evidence recorded.</p>
                  ) : (
                    indirectItems.map((ev) => (
                      <div key={ev.id} className="space-y-2 rounded-lg border border-border p-5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge tone="warning">Indirect Evidence</Badge>
                            <Badge tone="outline">{ev.page_type}</Badge>
                          </div>
                          <a href={ev.source_url} target="_blank" rel="noreferrer" className="text-sm text-primary hover:underline">
                            View source
                          </a>
                        </div>
                        <p className="text-sm font-medium text-foreground">{ev.evidence_title || ev.observed_fact}</p>
                        <blockquote className="border-l-2 border-amber-300 pl-3.5 text-sm italic leading-relaxed text-muted-foreground">
                          &ldquo;{ev.excerpt}&rdquo;
                        </blockquote>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>
              </div>

              <Card>
                <CardHeader>
                  <CardTitle>Add Observed Evidence</CardTitle>
                  <CardDescription>Save a verified excerpt from a public page, filing, or job description.</CardDescription>
                </CardHeader>
                <CardContent className="grid gap-4 md:grid-cols-2">
                  <div className="space-y-2">
                    <label htmlFor="ev-url" className="block text-sm font-medium text-foreground">
                      Source URL
                    </label>
                    <Input id="ev-url" placeholder="https://..." value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} />
                  </div>
                  <div className="space-y-2">
                    <label htmlFor="ev-fact" className="block text-sm font-medium text-foreground">
                      Summary
                    </label>
                    <Input id="ev-fact" placeholder="Short description of what the source states" value={observedFact} onChange={(e) => setObservedFact(e.target.value)} />
                  </div>
                  <div className="space-y-2 md:col-span-2">
                    <label htmlFor="ev-excerpt" className="block text-sm font-medium text-foreground">
                      Exact excerpt
                    </label>
                    <Textarea id="ev-excerpt" placeholder="Paste the relevant excerpt" value={excerpt} onChange={(e) => setExcerpt(e.target.value)} />
                  </div>
                  <div>
                    <Button
                      onClick={() => addEvidence.mutate()}
                      disabled={!sourceUrl.trim() || !observedFact.trim() || !excerpt.trim() || addEvidence.isPending}
                    >
                      <Plus className="h-4 w-4" />
                      Save Evidence
                    </Button>
                  </div>
                </CardContent>
              </Card>
            </div>
          )}

          {tab === "workflows" && (
            <div className="space-y-4">
              {!rProfile?.workflows || rProfile.workflows.length === 0 ? (
                <Card>
                  <CardContent className="p-8 text-center text-sm text-muted-foreground">
                    No potential RamAIn use cases have been established from current public evidence.
                  </CardContent>
                </Card>
              ) : (
                rProfile.workflows.map((sig) => (
                  <Card key={sig.id}>
                    <CardHeader>
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="flex flex-wrap items-center gap-2.5">
                          <CardTitle>{sig.workflow_name || sig.signal_category.replace(/_/g, " ")}</CardTitle>
                          <Badge tone="info">Hypothesis</Badge>
                          <Badge tone="outline">Feasibility: {sig.feasibility || "unknown"}</Badge>
                        </div>
                        {sig.is_verified_by_human ? (
                          <span className="inline-flex items-center gap-1.5 text-sm font-medium text-emerald-700">
                            <CheckCircle2 className="h-4 w-4" /> Verified
                          </span>
                        ) : (
                          <Button size="sm" variant="outline" onClick={() => verifySignal.mutate(sig.id)}>
                            Mark Verified
                          </Button>
                        )}
                      </div>
                    </CardHeader>
                    <CardContent className="space-y-3 text-sm leading-relaxed">
                      <p><span className="font-semibold text-foreground">Hypothesis:</span> <span className="text-muted-foreground">{sig.possible_problem}</span></p>
                      <p><span className="font-semibold text-foreground">Potential use case:</span> <span className="text-foreground">{sig.ramain_use_case}</span></p>
                      {sig.expected_benefit && (
                        <p><span className="font-semibold text-foreground">Potential benefit:</span> <span className="text-muted-foreground">{sig.expected_benefit}</span></p>
                      )}
                      {sig.missing_information && (
                        <p className="rounded-md border border-amber-200 bg-amber-50 px-4 py-2.5 text-[13px] text-amber-900">
                          To confirm: {sig.missing_information}
                        </p>
                      )}
                    </CardContent>
                  </Card>
                ))
              )}
            </div>
          )}

          {tab === "score" && (
            <div className="grid gap-6 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle>Score Breakdown</CardTitle>
                  <CardDescription>Explains how the research fit score was calculated.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  {Object.entries(rProfile?.research_score_breakdown || {}).map(([k, v]) => (
                    <div key={k} className="rounded-md border border-border p-4">
                      <div className="flex justify-between text-sm font-medium text-foreground">
                        <span className="capitalize">{k.replace(/_/g, " ")}</span>
                        <span>{k === "contradictory_penalty" ? `${v.points ?? 0} pts` : `${v.points ?? 0} / ${v.max ?? 0}`}</span>
                      </div>
                      {v.reason && <p className="mt-1 text-[13px] text-muted-foreground">{v.reason}</p>}
                    </div>
                  ))}
                  <div className="space-y-3 border-t border-border pt-5">
                    <div className="text-sm font-semibold text-foreground">Manual Score Correction</div>
                    <div className="grid gap-3 sm:grid-cols-3">
                      <Input
                        type="number"
                        min={0}
                        max={100}
                        placeholder="0–100"
                        value={overrideScore}
                        onChange={(e) => setOverrideScore(e.target.value)}
                      />
                      <Input
                        className="sm:col-span-2"
                        placeholder="Reason for manual adjustment"
                        value={overrideReason}
                        onChange={(e) => setOverrideReason(e.target.value)}
                      />
                    </div>
                    <Button
                      size="sm"
                      onClick={() => overrideResearch.mutate()}
                      disabled={!overrideReason.trim() || overrideScore === ""}
                    >
                      Save Override
                    </Button>
                  </div>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Checked Sources ({rProfile?.sources?.length ?? 0})</CardTitle>
                  <CardDescription>Public pages and filings checked during research.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {secF?.missing_information && secF.missing_information.length > 0 && (
                    <div className="rounded-md border border-amber-200 bg-amber-50 p-4 text-[13px] text-amber-900">
                      <div className="font-semibold">Missing information</div>
                      <ul className="mt-1.5 list-disc space-y-1 pl-4">
                        {secF.missing_information.map((m, i) => (
                          <li key={i}>{m}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  <div className="space-y-2.5">
                    {(rProfile?.sources || []).length === 0 ? (
                      <p className="text-sm text-muted-foreground">No sources checked yet.</p>
                    ) : (
                      rProfile?.sources.map((s) => (
                        <div key={s.id} className="flex items-center justify-between gap-3 rounded-md border border-border px-4 py-2.5 text-sm">
                          <a href={s.url} target="_blank" rel="noreferrer" className="truncate text-primary hover:underline">
                            {s.title || s.url}
                          </a>
                          <Badge tone="outline">{s.source_type}</Badge>
                        </div>
                      ))
                    )}
                  </div>
                </CardContent>
              </Card>
            </div>
          )}
        </div>
      )}
    </AppShell>
  );
}
