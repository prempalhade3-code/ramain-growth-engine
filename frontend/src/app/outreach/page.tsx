"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Mail, MessageSquare, Send, Sparkles } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { Company, OutreachDraft, PaginatedResponse } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select, Textarea } from "@/components/ui/input";

export default function OutreachPage() {
  const qc = useQueryClient();
  const [selectedCompanyId, setSelectedCompanyId] = useState("");
  const [customAngle, setCustomAngle] = useState("");
  const [activeDraft, setActiveDraft] = useState<OutreachDraft | null>(null);
  const [editSubject, setEditSubject] = useState("");
  const [editBody, setEditBody] = useState("");
  const [editLinkedin, setEditLinkedin] = useState("");
  const [editFollowUp, setEditFollowUp] = useState("");
  const [replySentiment, setReplySentiment] = useState<"positive" | "neutral" | "negative">("positive");
  const [replySummary, setReplySummary] = useState("");
  const [meetingBooked, setMeetingBooked] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const { data: drafts, isLoading } = useQuery({
    queryKey: ["outreach-drafts"],
    queryFn: () => apiFetch<OutreachDraft[]>("/outreach/drafts"),
  });

  const { data: companies } = useQuery({
    queryKey: ["companies-outreach"],
    queryFn: () => apiFetch<PaginatedResponse<Company>>("/companies?page_size=100"),
  });

  const selectDraft = (d: OutreachDraft) => {
    setActiveDraft(d);
    setEditSubject(d.subject);
    setEditBody(d.email_body);
    setEditLinkedin(d.linkedin_intro);
    setEditFollowUp(d.follow_up_body);
  };

  const generateMutation = useMutation({
    mutationFn: () =>
      apiFetch<OutreachDraft>("/outreach/generate", {
        method: "POST",
        body: JSON.stringify({ company_id: selectedCompanyId, custom_angle: customAngle || undefined }),
      }),
    onSuccess: (draft) => {
      setNotice("Generated evidence-grounded outreach draft.");
      selectDraft(draft);
      qc.invalidateQueries({ queryKey: ["outreach-drafts"] });
    },
  });

  const saveDraftMutation = useMutation({
    mutationFn: () =>
      apiFetch<OutreachDraft>(`/outreach/drafts/${activeDraft!.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          subject: editSubject,
          email_body: editBody,
          linkedin_intro: editLinkedin,
          follow_up_body: editFollowUp,
        }),
      }),
    onSuccess: (updated) => {
      setNotice("Draft edits saved.");
      selectDraft(updated);
      qc.invalidateQueries({ queryKey: ["outreach-drafts"] });
    },
  });

  const approveMutation = useMutation({
    mutationFn: (id: string) => apiFetch<OutreachDraft>(`/outreach/drafts/${id}/approve`, { method: "POST" }),
    onSuccess: (updated) => {
      setNotice("Draft approved for manual sending.");
      selectDraft(updated);
      qc.invalidateQueries({ queryKey: ["outreach-drafts"] });
    },
  });

  const markSentMutation = useMutation({
    mutationFn: (id: string) => apiFetch<OutreachDraft>(`/outreach/drafts/${id}/mark-sent`, { method: "POST" }),
    onSuccess: (updated) => {
      setNotice("Marked as sent manually. Follow-up reminder scheduled in 4 days.");
      selectDraft(updated);
      qc.invalidateQueries({ queryKey: ["outreach-drafts"] });
    },
  });

  const replyMutation = useMutation({
    mutationFn: () =>
      apiFetch<OutreachDraft>(`/outreach/drafts/${activeDraft!.id}/reply`, {
        method: "POST",
        body: JSON.stringify({
          sentiment: replySentiment,
          summary: replySummary,
          meeting_booked: meetingBooked,
        }),
      }),
    onSuccess: (updated) => {
      setNotice("Reply recorded and CRM pipeline updated.");
      setReplySummary("");
      selectDraft(updated);
      qc.invalidateQueries({ queryKey: ["outreach-drafts"] });
    },
  });

  const copyToClipboard = async (text: string, label: string) => {
    await navigator.clipboard.writeText(text);
    setNotice(`Copied ${label} to clipboard.`);
  };

  return (
    <AppShell
      title="AI-Assisted Outreach"
      subtitle="Evidence-grounded personalized drafts with strict human review before sending"
    >
      <div className="space-y-6">
        {notice && (
          <div className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-800">
            {notice}
          </div>
        )}

        {/* Generator Bar */}
        <Card>
          <CardHeader>
            <CardTitle>Generate Personalized Outreach Draft</CardTitle>
            <CardDescription>Uses observed public evidence, detected workflows, and decision-maker context</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap items-end gap-3">
            <div className="min-w-[240px] flex-1">
              <label className="mb-1 block text-xs font-medium">Select Company</label>
              <Select value={selectedCompanyId} onChange={(e) => setSelectedCompanyId(e.target.value)}>
                <option value="">Choose company...</option>
                {companies?.items.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.industry})
                  </option>
                ))}
              </Select>
            </div>
            <div className="min-w-[240px] flex-1">
              <label className="mb-1 block text-xs font-medium">Optional Focus Angle</label>
              <Input
                placeholder="e.g. broker-carrier portal submission"
                value={customAngle}
                onChange={(e) => setCustomAngle(e.target.value)}
              />
            </div>
            <Button
              onClick={() => generateMutation.mutate()}
              disabled={!selectedCompanyId || generateMutation.isPending}
            >
              <Sparkles className="h-4 w-4" />
              {generateMutation.isPending ? "Generating..." : "Generate Draft"}
            </Button>
          </CardContent>
        </Card>

        <div className="grid gap-4 lg:grid-cols-3">
          {/* Drafts Queue */}
          <Card>
            <CardHeader>
              <CardTitle>Outreach Queue ({drafts?.length ?? 0})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {isLoading ? (
                <p className="text-xs text-muted-foreground">Loading drafts...</p>
              ) : !drafts || drafts.length === 0 ? (
                <EmptyState
                  icon={Mail}
                  title="No outreach drafts yet"
                  description="Select a researched company above to generate an evidence-backed outreach draft."
                />
              ) : (
                drafts.map((d) => (
                  <button
                    key={d.id}
                    type="button"
                    onClick={() => selectDraft(d)}
                    className={`w-full rounded-md border p-3 text-left text-xs transition-colors ${
                      activeDraft?.id === d.id ? "border-primary bg-primary/5" : "border-border hover:bg-muted/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">{d.company_name || "Company"}</span>
                      <Badge
                        tone={
                          d.status === "replied"
                            ? "success"
                            : d.status === "sent_manual"
                              ? "info"
                              : d.status === "approved"
                                ? "warning"
                                : "outline"
                        }
                      >
                        {d.status}
                      </Badge>
                    </div>
                    <div className="mt-1 truncate text-muted-foreground">{d.subject}</div>
                  </button>
                ))
              )}
            </CardContent>
          </Card>

          {/* Draft Editor & Review */}
          <Card className="lg:col-span-2">
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>{activeDraft ? activeDraft.company_name : "Select a draft to review"}</CardTitle>
                  <CardDescription>
                    {activeDraft
                      ? `${activeDraft.contact_name || "General Operations"} · ${activeDraft.generation_method}`
                      : "Human approval is required before sending"}
                  </CardDescription>
                </div>
                {activeDraft && (
                  <div className="flex flex-wrap gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => copyToClipboard(`Subject: ${editSubject}\n\n${editBody}`, "email")}
                    >
                      <Copy className="h-3.5 w-3.5" />
                      Copy Email
                    </Button>
                    {activeDraft.status === "draft" && (
                      <Button size="sm" variant="secondary" onClick={() => approveMutation.mutate(activeDraft.id)}>
                        <Check className="h-3.5 w-3.5" />
                        Approve
                      </Button>
                    )}
                    {activeDraft.status === "approved" && (
                      <Button size="sm" onClick={() => markSentMutation.mutate(activeDraft.id)}>
                        <Send className="h-3.5 w-3.5" />
                        Mark Sent Manually
                      </Button>
                    )}
                  </div>
                )}
              </div>
            </CardHeader>
            <CardContent>
              {!activeDraft ? (
                <p className="text-xs text-muted-foreground">Choose a draft from the left panel.</p>
              ) : (
                <div className="space-y-4 text-xs">
                  <div className="rounded-md border border-indigo-200 bg-indigo-50/70 p-3">
                    <div className="font-semibold text-indigo-900">Why we are targeting this prospect</div>
                    <p className="mt-1 text-indigo-800">{activeDraft.targeting_reason}</p>
                    {activeDraft.evidence_used.length > 0 && (
                      <div className="mt-2 space-y-1">
                        <div className="font-semibold text-indigo-900">Evidence cited:</div>
                        {activeDraft.evidence_used.map((ev, i) => (
                          <div key={i} className="text-[11px] text-indigo-800">
                            • [{ev.page_type}] &ldquo;{ev.excerpt}&rdquo; ({ev.source_url})
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <div>
                    <label className="mb-1 block font-medium">Email Subject</label>
                    <Input value={editSubject} onChange={(e) => setEditSubject(e.target.value)} />
                  </div>
                  <div>
                    <label className="mb-1 block font-medium">Email Body</label>
                    <Textarea className="min-h-[160px]" value={editBody} onChange={(e) => setEditBody(e.target.value)} />
                  </div>
                  <div className="grid gap-3 md:grid-cols-2">
                    <div>
                      <label className="mb-1 block font-medium">LinkedIn Intro Draft</label>
                      <Textarea value={editLinkedin} onChange={(e) => setEditLinkedin(e.target.value)} />
                    </div>
                    <div>
                      <label className="mb-1 block font-medium">Follow-Up Draft</label>
                      <Textarea value={editFollowUp} onChange={(e) => setEditFollowUp(e.target.value)} />
                    </div>
                  </div>
                  <Button size="sm" variant="outline" onClick={() => saveDraftMutation.mutate()}>
                    Save Edits
                  </Button>

                  {/* Reply Logger */}
                  <div className="border-t border-border pt-4">
                    <div className="mb-2 flex items-center gap-1.5 font-semibold">
                      <MessageSquare className="h-3.5 w-3.5" />
                      Log Prospect Reply / Outcome
                    </div>
                    <div className="grid gap-2 sm:grid-cols-3">
                      <Select
                        value={replySentiment}
                        onChange={(e) => setReplySentiment(e.target.value as "positive" | "neutral" | "negative")}
                      >
                        <option value="positive">Positive Reply</option>
                        <option value="neutral">Neutral Reply</option>
                        <option value="negative">Negative / Not Interested</option>
                      </Select>
                      <Input
                        className="sm:col-span-2"
                        placeholder="Reply summary (e.g. Requested demo for AP workflow next Tuesday)"
                        value={replySummary}
                        onChange={(e) => setReplySummary(e.target.value)}
                      />
                    </div>
                    <div className="mt-2 flex items-center justify-between">
                      <label className="flex items-center gap-2 text-xs">
                        <input
                          type="checkbox"
                          checked={meetingBooked}
                          onChange={(e) => setMeetingBooked(e.target.checked)}
                        />
                        Meeting Scheduled
                      </label>
                      <Button
                        size="sm"
                        onClick={() => replyMutation.mutate()}
                        disabled={!replySummary.trim() || replyMutation.isPending}
                      >
                        Record Reply
                      </Button>
                    </div>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </AppShell>
  );
}
