"use client";

import React, { use, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, ExternalLink, Mail, Play, Plus, RefreshCw, ShieldAlert } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { CompanyDetail, Contact, PaginatedResponse } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";

interface ScoreHistoryItem {
  id: string;
  total_score: number;
  priority: string;
  breakdown?: Record<string, { points?: number; max?: number; penalty?: number; count?: number; reason?: string } | number | string[]>;
  is_override: boolean;
  override_reason?: string | null;
  scored_at: string;
}

interface NoteItem {
  id: string;
  content: string;
  created_at: string;
}

interface TaskItem {
  id: string;
  title: string;
  status: string;
  due_at?: string | null;
}

export default function CompanyDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const qc = useQueryClient();
  const [sourceUrl, setSourceUrl] = useState("");
  const [observedFact, setObservedFact] = useState("");
  const [excerpt, setExcerpt] = useState("");
  const [noteText, setNoteText] = useState("");
  const [taskTitle, setTaskTitle] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: company, isLoading } = useQuery({
    queryKey: ["company", id],
    queryFn: () => apiFetch<CompanyDetail>(`/companies/${id}`),
  });

  const { data: scoreHistory } = useQuery({
    queryKey: ["score-history", company?.lead_id],
    enabled: Boolean(company?.lead_id),
    queryFn: () => apiFetch<ScoreHistoryItem[]>(`/leads/${company!.lead_id}/score-history`),
  });

  const { data: notes } = useQuery({
    queryKey: ["notes", id],
    queryFn: () => apiFetch<NoteItem[]>(`/notes?company_id=${id}`),
  });

  const { data: tasks } = useQuery({
    queryKey: ["tasks", id],
    queryFn: () => apiFetch<TaskItem[]>(`/tasks?company_id=${id}`),
  });

  const { data: companyContacts } = useQuery({
    queryKey: ["company-contacts", id],
    queryFn: () => apiFetch<PaginatedResponse<Contact>>(`/contacts?company_id=${id}&page_size=25`),
  });

  const runResearch = useMutation({
    mutationFn: () => apiFetch(`/research/companies/${id}/run?sync=true`, { method: "POST" }),
    onSuccess: () => {
      setErrorMsg(null);
      setNotice("Research completed and score recalculated.");
      qc.invalidateQueries({ queryKey: ["company", id] });
      qc.invalidateQueries({ queryKey: ["score-history"] });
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
      setNotice("Observed evidence recorded and operational signals updated.");
      qc.invalidateQueries({ queryKey: ["company", id] });
      qc.invalidateQueries({ queryKey: ["score-history"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const verifySignal = useMutation({
    mutationFn: (signalId: string) => apiFetch(`/signals/${signalId}/verify?verified=true`, { method: "PATCH" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["company", id] }),
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const generateDraft = useMutation({
    mutationFn: () => apiFetch("/outreach/generate", { method: "POST", body: JSON.stringify({ company_id: id }) }),
    onSuccess: () => {
      setErrorMsg(null);
      setNotice("Personalized outreach draft created. Open Outreach to review and approve.");
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const syncHubspot = useMutation({
    mutationFn: () =>
      apiFetch<{ message: string; hubspot_company_id?: string; contacts_synced: number }>("/integrations/hubspot/sync", {
        method: "POST",
        body: JSON.stringify({ company_id: id, sync_contacts: true, sync_deal: true }),
      }),
    onSuccess: (res) => {
      setErrorMsg(null);
      setNotice(`${res.message} (ID: ${res.hubspot_company_id || "—"}, contacts: ${res.contacts_synced}).`);
      qc.invalidateQueries({ queryKey: ["company", id] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const enrichApollo = useMutation({
    mutationFn: () => apiFetch<{ message: string }>(`/integrations/apollo/enrich/${id}`, { method: "POST" }),
    onSuccess: (res) => {
      setErrorMsg(null);
      setNotice(res.message);
      qc.invalidateQueries({ queryKey: ["company", id] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const addNote = useMutation({
    mutationFn: () =>
      apiFetch("/notes", { method: "POST", body: JSON.stringify({ company_id: id, lead_id: company?.lead_id, content: noteText }) }),
    onSuccess: () => {
      setNoteText("");
      qc.invalidateQueries({ queryKey: ["notes", id] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const addTask = useMutation({
    mutationFn: () =>
      apiFetch("/tasks", { method: "POST", body: JSON.stringify({ company_id: id, lead_id: company?.lead_id, title: taskTitle }) }),
    onSuccess: () => {
      setTaskTitle("");
      qc.invalidateQueries({ queryKey: ["tasks", id] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const completeTask = useMutation({
    mutationFn: (taskId: string) => apiFetch(`/tasks/${taskId}/complete`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tasks", id] }),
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
          <Button size="sm" variant="outline" onClick={() => enrichApollo.mutate()} disabled={enrichApollo.isPending}>
            <RefreshCw className="h-3.5 w-3.5" />
            Enrich (Apollo)
          </Button>
          <Button size="sm" variant="outline" onClick={() => syncHubspot.mutate()} disabled={syncHubspot.isPending}>
            Sync HubSpot
          </Button>
          <Button size="sm" variant="outline" onClick={() => runResearch.mutate()} disabled={runResearch.isPending}>
            <Play className="h-3.5 w-3.5" />
            {runResearch.isPending ? "Researching..." : "Run Research"}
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
          {errorMsg && (
            <div className="rounded-md border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
              {errorMsg}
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
                  {company.hubspot_company_id && <Badge tone="success">HubSpot ID: {company.hubspot_company_id}</Badge>}
                  {company.employee_count && <Badge tone="outline">Employees: {company.employee_count}</Badge>}
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Lead Score</CardTitle>
                <CardDescription>Deduplicated evidence fit</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold">{company.lead_score ?? 0} / 100</div>
                <div className="mt-2">
                  <Badge
                    tone={
                      company.priority === "high"
                        ? "success"
                        : company.priority === "medium"
                          ? "warning"
                          : company.priority === "unqualified"
                            ? "danger"
                            : "outline"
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
                <CardDescription>Verified excerpts captured from public URLs — never AI guesses</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {company.evidence.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No evidence recorded yet. Run research or add manually below.</p>
                ) : (
                  company.evidence.map((ev) => (
                    <div key={ev.id} className="rounded-md border border-border p-3 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <Badge tone="outline">{ev.page_type}</Badge>
                          <Badge tone={ev.verification_status === "verified" ? "success" : "info"}>
                            {ev.verification_status || "observed"}
                          </Badge>
                          <Badge tone="outline">{ev.extraction_method}</Badge>
                        </div>
                        <a href={ev.source_url} target="_blank" rel="noreferrer" className="truncate text-[11px] text-primary hover:underline">
                          {ev.page_title || ev.source_url}
                        </a>
                      </div>
                      <p className="mt-2 font-medium text-foreground">{ev.observed_fact}</p>
                      <blockquote className="mt-1.5 border-l-2 border-primary/40 pl-2.5 italic text-muted-foreground">
                        &ldquo;{ev.excerpt}&rdquo;
                      </blockquote>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Hypotheses & RamAIn Use Cases ({company.signals.length})</CardTitle>
                <CardDescription>Interpretations inferred from evidence — verify with human review</CardDescription>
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

          {/* Negative Evidence Warning (if detected) */}
          {(() => {
            const latestNeg = scoreHistory?.[0]?.breakdown?.negative_evidence as { penalty?: number; count?: number; reason?: string } | undefined;
            if (!latestNeg || !latestNeg.count) return null;
            return (
              <div className="rounded-md border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
                <span className="font-semibold">Negative Fit Indicators ({latestNeg.penalty} pts): </span>
                {latestNeg.reason}
              </div>
            );
          })()}

          {/* Identified Decision-Makers */}
          <Card>
            <CardHeader>
              <CardTitle>Identified Decision-Makers ({companyContacts?.total ?? 0})</CardTitle>
              <CardDescription>Workflow-linked buyers with source verification and relevance rationale</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              {!companyContacts || companyContacts.items.length === 0 ? (
                <p className="text-muted-foreground">No contacts recorded for this company yet. Add or search via Contacts.</p>
              ) : (
                companyContacts.items.map((c) => (
                  <div key={c.id} className="rounded-md border border-border p-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold">
                        {c.full_name} · <span className="font-normal text-muted-foreground">{c.job_title}</span>
                      </span>
                      <div className="flex gap-1.5">
                        <Badge tone="outline">{c.data_source}</Badge>
                        <Badge tone={c.verification_status === "source_verified" || c.verification_status === "user_verified" ? "success" : "warning"}>
                          {c.verification_status}
                        </Badge>
                      </div>
                    </div>
                    {c.relevance_rationale && (
                      <p className="mt-1 text-[11px] text-muted-foreground">
                        <span className="font-medium text-foreground">Why relevant:</span> {c.relevance_rationale}
                      </p>
                    )}
                    {c.email && <div className="mt-1 text-[11px] text-primary">{c.email}</div>}
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          {/* Notes, Tasks, and Score History */}
          <div className="grid gap-4 lg:grid-cols-3">
            <Card>
              <CardHeader>
                <CardTitle>Team Notes</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <div className="flex gap-2">
                  <Input placeholder="Add note..." value={noteText} onChange={(e) => setNoteText(e.target.value)} />
                  <Button size="sm" onClick={() => addNote.mutate()} disabled={!noteText.trim()}>
                    Save
                  </Button>
                </div>
                {notes?.map((n) => (
                  <div key={n.id} className="rounded border border-border p-2">
                    <p>{n.content}</p>
                    <p className="mt-1 text-[10px] text-muted-foreground">{new Date(n.created_at).toLocaleString()}</p>
                  </div>
                ))}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Follow-Up Tasks</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                <div className="flex gap-2">
                  <Input placeholder="Add task..." value={taskTitle} onChange={(e) => setTaskTitle(e.target.value)} />
                  <Button size="sm" onClick={() => addTask.mutate()} disabled={!taskTitle.trim()}>
                    Add
                  </Button>
                </div>
                {tasks?.map((t) => (
                  <div key={t.id} className="flex items-center justify-between rounded border border-border p-2">
                    <span className={t.status === "completed" ? "line-through text-muted-foreground" : ""}>{t.title}</span>
                    {t.status !== "completed" && (
                      <Button size="sm" variant="ghost" onClick={() => completeTask.mutate(t.id)}>
                        Done
                      </Button>
                    )}
                  </div>
                ))}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Score Audit History</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                {!scoreHistory || scoreHistory.length === 0 ? (
                  <p className="text-muted-foreground">No score snapshots yet.</p>
                ) : (
                  scoreHistory.slice(0, 6).map((h) => (
                    <div key={h.id} className="rounded border border-border p-2">
                      <div className="flex justify-between font-semibold">
                        <span>{h.total_score} / 100 ({h.priority})</span>
                        {h.is_override && <Badge tone="warning">override</Badge>}
                      </div>
                      {h.override_reason && <div className="text-[11px] text-muted-foreground">{h.override_reason}</div>}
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
