"use client";

import React, { use, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, ExternalLink, Play, Plus, ShieldAlert } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { CompanyDetail, Evidence, OperationalSignal } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";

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

function evLevelTone(lvl?: string, contra?: boolean): "success" | "warning" | "danger" | "info" | "outline" {
  if (contra) return "danger";
  if (lvl === "DIRECT") return "success";
  if (lvl === "INDIRECT") return "warning";
  return "info";
}

function fitLabel(tier?: string | null): string {
  if (tier === "strong_fit") return "Strong research fit";
  if (tier === "potential_fit") return "Potential research fit";
  if (tier === "weak_fit") return "Weak / uncertain fit";
  if (tier === "insufficient_evidence") return "Insufficient evidence";
  return "Not scored";
}

export default function CompanyDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const qc = useQueryClient();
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
      setNotice("Deep research completed and 7-section profile updated.");
      refreshAll();
    },
    onError: (e: Error) => setErrorMsg(e.message),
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
      setNotice("Observed evidence recorded and workflow analysis updated.");
      refreshAll();
    },
    onError: (e: Error) => setErrorMsg(e.message),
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
      setNotice("Manual research score override saved.");
      refreshAll();
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const verifySignal = useMutation({
    mutationFn: (signalId: string) => apiFetch(`/signals/${signalId}/verify?verified=true`, { method: "PATCH" }),
    onSuccess: () => refreshAll(),
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const prof = rProfile?.profile || {};
  const secB = prof.B_operational_overview;
  const secC = prof.C_technology_overview;
  const secD = prof.D_operational_problems_and_signals;
  const secF = prof.F_research_quality;
  const secG = prof.G_final_conclusion;
  const directItems = (rProfile?.evidence || []).filter((e) => !e.is_contradictory && e.evidence_level === "DIRECT");
  const indirectItems = (rProfile?.evidence || []).filter((e) => !e.is_contradictory && e.evidence_level !== "DIRECT");
  const contraItems = (rProfile?.evidence || []).filter((e) => e.is_contradictory);

  return (
    <AppShell
      title={company ? company.name : "Company Research Profile"}
      subtitle={company ? `${company.insurance_category || company.industry} · ${company.location || company.country}` : "Loading profile"}
      actions={
        <>
          <Link href="/research">
            <Button variant="outline" size="sm">
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Research
            </Button>
          </Link>
          <Button size="sm" onClick={() => runResearch.mutate()} disabled={runResearch.isPending}>
            <Play className="h-3.5 w-3.5" />
            {runResearch.isPending ? "Researching..." : "Run / Refresh Research"}
          </Button>
        </>
      }
    >
      {isLoading || !company ? (
        <p className="text-sm text-muted-foreground">Loading company research profile...</p>
      ) : (
        <div className="space-y-6">
          {notice && <div className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">{notice}</div>}
          {errorMsg && <div className="rounded-md border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">{errorMsg}</div>}

          {/* A. Company Overview + Research Fit Score */}
          <div className="grid gap-4 md:grid-cols-4">
            <Card className="md:col-span-3">
              <CardHeader>
                <CardTitle>A. Company Overview</CardTitle>
                <CardDescription>
                  {company.website ? (
                    <a href={company.website} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                      {company.website} <ExternalLink className="h-3 w-3" />
                    </a>
                  ) : (
                    <span className="text-amber-700">Official website not yet verified ({company.external_id || "pending"})</span>
                  )}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <p>{company.description || "No public description extracted yet."}</p>
                <div className="flex flex-wrap gap-2 pt-1">
                  <Badge tone="outline">Category: {company.insurance_category || company.industry}</Badge>
                  <Badge tone="outline">Business Model: {company.business_type || company.sub_industry || "Unconfirmed"}</Badge>
                  <Badge tone="info">Discovery: {company.discovery_source}</Badge>
                  {company.discovery_source_url && (
                    <a href={company.discovery_source_url} target="_blank" rel="noreferrer" className="text-primary underline self-center">
                      Discovery Source URL
                    </a>
                  )}
                  {company.scale_indicator && <Badge tone="outline">{company.scale_indicator}</Badge>}
                  {company.employee_count && <Badge tone="outline">{company.employee_count.toLocaleString()} employees</Badge>}
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Research Fit Score</CardTitle>
                <CardDescription>25/25/20/15/15 — NOT buying intent</CardDescription>
              </CardHeader>
              <CardContent className="space-y-2">
                <div className="text-3xl font-bold">{rProfile?.research_score ?? "—"} / 100</div>
                <Badge tone={rProfile?.research_fit_tier === "strong_fit" ? "success" : rProfile?.research_fit_tier === "potential_fit" ? "info" : "outline"}>
                  {fitLabel(rProfile?.research_fit_tier)}
                </Badge>
                <div className="text-[11px] text-muted-foreground">
                  Status: {rProfile?.research_status?.replace(/_/g, " ")} · Confidence: {rProfile?.research_confidence || "none"}
                </div>
                {rProfile?.research_score_override && (
                  <div className="text-[10px] text-amber-700">Override: {rProfile.research_score_override_reason}</div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* G. Final Research Conclusion */}
          <Card>
            <CardHeader>
              <CardTitle>G. Final Research Conclusion</CardTitle>
              <CardDescription>Plain-language summary of verified evidence, automation hypotheses, and unknowns</CardDescription>
            </CardHeader>
            <CardContent className="text-xs leading-relaxed">
              {secG?.text || rProfile?.research_conclusion || "Not researched yet. Click 'Run / Refresh Research' above."}
            </CardContent>
          </Card>

          {/* B. Operational Overview & C. Technology Overview */}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>B. Operational Overview</CardTitle>
                <CardDescription>{secB?.workflow_status || "Pending research"}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <p><span className="font-semibold">Operations:</span> {secB?.what_company_does || "Not yet established."}</p>
                <p><span className="font-semibold">Departments:</span> {secB?.relevant_departments || "Verify directly with the company."}</p>
                <div>
                  <span className="font-semibold">Identified Workflows:</span>
                  {secB?.publicly_established_workflows && secB.publicly_established_workflows.length > 0 ? (
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {secB.publicly_established_workflows.map((wf) => (
                        <Badge key={wf} tone="info">{wf}</Badge>
                      ))}
                    </div>
                  ) : (
                    <p className="mt-1 text-muted-foreground">No specific workflow established from public evidence.</p>
                  )}
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>C. Technology Overview</CardTitle>
                <CardDescription>Only software platforms literally mentioned in public excerpts</CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <div>
                  <span className="font-semibold">Named Platforms:</span>{" "}
                  {secC?.identified_platforms && secC.identified_platforms.length > 0 ? (
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {secC.identified_platforms.map((pl) => (
                        <Badge key={pl.name} tone="outline">{pl.name} ({pl.category})</Badge>
                      ))}
                    </div>
                  ) : (
                    <span className="text-muted-foreground">None publicly named in crawled pages.</span>
                  )}
                </div>
                {secC?.legacy_software_signals && secC.legacy_software_signals.length > 0 && (
                  <p><span className="font-semibold">Legacy signals:</span> {secC.legacy_software_signals.join("; ")}</p>
                )}
                <p className="text-[11px] text-amber-800">
                  <span className="font-semibold">Unknowns:</span> {secC?.unknown_technology_information || "Core systems and API availability remain unconfirmed."}
                </p>
              </CardContent>
            </Card>
          </div>

          {/* D. Operational Problems & Signals (DIRECT vs INDIRECT vs CONTRADICTORY) */}
          <Card>
            <CardHeader>
              <CardTitle>D. Evidence &amp; Operational Signals ({rProfile?.evidence?.length ?? 0})</CardTitle>
              <CardDescription>{secD?.summary || "Direct observations separated strictly from indirect cues and contradictory evidence."}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 text-xs">
              {contraItems.length > 0 && (
                <div className="space-y-2 rounded-md border border-rose-200 bg-rose-50 p-3">
                  <div className="font-semibold text-rose-800">Contradictory Evidence ({contraItems.length})</div>
                  {contraItems.map((ev) => (
                    <div key={ev.id}>
                      <span className="font-medium">{ev.evidence_title || ev.observed_fact}:</span> &ldquo;{ev.excerpt}&rdquo;{" "}
                      <a href={ev.source_url} target="_blank" rel="noreferrer" className="underline">{ev.source_url}</a>
                    </div>
                  ))}
                </div>
              )}

              <div>
                <div className="mb-2 font-semibold text-emerald-800">Direct Evidence ({directItems.length})</div>
                {directItems.length === 0 ? (
                  <p className="text-muted-foreground">No direct workflow or task evidence found.</p>
                ) : (
                  <div className="space-y-2">
                    {directItems.map((ev) => (
                      <div key={ev.id} className="rounded-md border border-emerald-200 bg-emerald-50/40 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge tone={evLevelTone(ev.evidence_level)}>{ev.evidence_level}</Badge>
                            <Badge tone="outline">{ev.finding_category}</Badge>
                            <Badge tone="outline">{ev.page_type}</Badge>
                            {ev.workflow_name && <Badge tone="info">{ev.workflow_name}</Badge>}
                          </div>
                          <a href={ev.source_url} target="_blank" rel="noreferrer" className="truncate text-[11px] text-primary underline">
                            {ev.publisher || ev.page_title || ev.source_url}
                          </a>
                        </div>
                        <p className="mt-1.5 font-medium">{ev.evidence_title || ev.observed_fact}</p>
                        <blockquote className="mt-1 border-l-2 border-emerald-400 pl-2 italic text-muted-foreground">&ldquo;{ev.excerpt}&rdquo;</blockquote>
                        {ev.research_notes && <p className="mt-1 text-[10px] text-muted-foreground">Note: {ev.research_notes}</p>}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <div className="mb-2 font-semibold text-amber-800">Indirect Signals ({indirectItems.length})</div>
                {indirectItems.length === 0 ? (
                  <p className="text-muted-foreground">No indirect signals recorded.</p>
                ) : (
                  <div className="space-y-2">
                    {indirectItems.map((ev) => (
                      <div key={ev.id} className="rounded-md border border-border p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge tone={evLevelTone(ev.evidence_level)}>{ev.evidence_level || "INDIRECT"}</Badge>
                            <Badge tone="outline">{ev.finding_category}</Badge>
                            <Badge tone="outline">{ev.page_type}</Badge>
                          </div>
                          <a href={ev.source_url} target="_blank" rel="noreferrer" className="truncate text-[11px] text-primary underline">
                            {ev.publisher || ev.source_url}
                          </a>
                        </div>
                        <p className="mt-1.5 font-medium">{ev.evidence_title || ev.observed_fact}</p>
                        <blockquote className="mt-1 border-l-2 border-amber-300 pl-2 italic text-muted-foreground">&ldquo;{ev.excerpt}&rdquo;</blockquote>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </CardContent>
          </Card>

          {/* E. Automation Opportunities (strictly HYPOTHESIS) */}
          <Card>
            <CardHeader>
              <CardTitle>E. Automation Opportunities &amp; RamAIn Mapping ({rProfile?.workflows?.length ?? 0})</CardTitle>
              <CardDescription>Every proposed RamAIn application is strictly a HYPOTHESIS requiring manual validation — never a verified fact.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              {!rProfile?.workflows || rProfile.workflows.length === 0 ? (
                <p className="text-muted-foreground">No company-specific automation opportunity established from current public evidence.</p>
              ) : (
                rProfile.workflows.map((sig) => (
                  <div key={sig.id} className="rounded-md border border-border p-3 space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge tone="info">HYPOTHESIS</Badge>
                        <span className="font-semibold">{sig.workflow_name || sig.signal_category.replace(/_/g, " ")}</span>
                        <Badge tone="outline">Feasibility: {sig.feasibility || "unknown"}</Badge>
                      </div>
                      {sig.is_verified_by_human ? (
                        <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700">
                          <CheckCircle2 className="h-3.5 w-3.5" /> Verified by human
                        </span>
                      ) : (
                        <Button size="sm" variant="ghost" onClick={() => verifySignal.mutate(sig.id)}>
                          Mark Verified
                        </Button>
                      )}
                    </div>
                    {sig.process_summary && <p><span className="font-semibold">Observed workflow:</span> {sig.process_summary}</p>}
                    <p><span className="font-semibold">Potential operational problem:</span> {sig.possible_problem}</p>
                    <p><span className="font-semibold">Potential RamAIn application:</span> {sig.ramain_use_case}</p>
                    {sig.expected_benefit && <p><span className="font-semibold">Expected benefit:</span> {sig.expected_benefit}</p>}
                    {sig.systems_involved && <p><span className="font-semibold">Systems cited:</span> {sig.systems_involved}</p>}
                    {sig.missing_information && (
                      <p className="flex items-start gap-1 text-[11px] text-amber-700">
                        <ShieldAlert className="mt-0.5 h-3 w-3 shrink-0" />
                        <span>Unknowns to confirm: {sig.missing_information}</span>
                      </p>
                    )}
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          {/* F. Research Quality + Score Breakdown + Override */}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>F. Research Quality &amp; Sources</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div className="grid grid-cols-2 gap-2">
                  <div>Usable sources: <strong>{secF?.usable_sources ?? rProfile?.sources?.length ?? 0}</strong></div>
                  <div>Direct evidence: <strong>{secF?.direct_evidence_count ?? directItems.length}</strong></div>
                  <div>Indirect evidence: <strong>{secF?.indirect_evidence_count ?? indirectItems.length}</strong></div>
                  <div>Hypotheses: <strong>{secF?.hypotheses_count ?? rProfile?.workflows?.length ?? 0}</strong></div>
                </div>
                {secF?.missing_information && secF.missing_information.length > 0 && (
                  <div className="rounded border border-amber-200 bg-amber-50 p-2.5 text-[11px] text-amber-800">
                    <div className="font-semibold">Missing Information</div>
                    <ul className="mt-1 list-disc pl-4">
                      {secF.missing_information.map((m, i) => <li key={i}>{m}</li>)}
                    </ul>
                  </div>
                )}
                <div className="space-y-1">
                  <div className="font-semibold">Checked Sources ({rProfile?.sources?.length ?? 0})</div>
                  {rProfile?.sources?.slice(0, 12).map((s) => (
                    <div key={s.id} className="truncate text-[11px]">
                      <Badge tone="outline" className="mr-1.5">{s.source_type}</Badge>
                      <a href={s.url} target="_blank" rel="noreferrer" className="text-primary underline">{s.title || s.url}</a>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Research Score Breakdown &amp; Manual Correction</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2.5 text-xs">
                {Object.entries(rProfile?.research_score_breakdown || {}).map(([k, v]) => (
                  <div key={k} className="rounded border border-border p-2">
                    <div className="flex justify-between font-medium">
                      <span className="capitalize">{k.replace(/_/g, " ")}</span>
                      <span>{k === "contradictory_penalty" ? `${v.points ?? 0} pts` : `${v.points ?? 0} / ${v.max ?? 0}`}</span>
                    </div>
                    <p className="text-[11px] text-muted-foreground">{v.reason}</p>
                  </div>
                ))}
                <div className="space-y-2 border-t border-border pt-3">
                  <div className="font-semibold">Human Score Correction</div>
                  <div className="flex gap-2">
                    <Input type="number" className="w-24" min={0} max={100} placeholder="0–100" value={overrideScore} onChange={(e) => setOverrideScore(e.target.value)} />
                    <Input placeholder="Evidence-backed correction reason..." value={overrideReason} onChange={(e) => setOverrideReason(e.target.value)} />
                  </div>
                  <Button size="sm" onClick={() => overrideResearch.mutate()} disabled={!overrideReason.trim() || overrideScore === ""}>
                    Save Override
                  </Button>
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Add Manual Observed Evidence */}
          <Card>
            <CardHeader>
              <CardTitle>Log Manual Observed Evidence</CardTitle>
              <CardDescription>Record a verified public job description, filing passage, or operations page excerpt</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-3 md:grid-cols-2">
              <Input placeholder="Source URL (https://...)" value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} />
              <Input placeholder="Observed fact summary" value={observedFact} onChange={(e) => setObservedFact(e.target.value)} />
              <Textarea className="md:col-span-2" placeholder="Exact excerpt from public source..." value={excerpt} onChange={(e) => setExcerpt(e.target.value)} />
              <div>
                <Button onClick={() => addEvidence.mutate()} disabled={!sourceUrl.trim() || !observedFact.trim() || !excerpt.trim() || addEvidence.isPending}>
                  <Plus className="h-4 w-4" />
                  Save Evidence &amp; Re-analyze
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </AppShell>
  );
}
