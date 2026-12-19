"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Mail, Send, Sparkles } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { Company, OutreachDraft, PaginatedResponse } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Tabs } from "@/components/ui/tabs";

function draftStageInfo(d: OutreachDraft): { label: string; tone: "default" | "warning" | "info" | "success" | "danger" } {
  if (d.status === "rejected") return { label: "Rejected", tone: "danger" };
  if (d.is_mock_send || d.delivery_status === "mock_sent") {
    return { label: d.status === "replied" ? "Mock Email (Replied)" : "Mock Email", tone: "info" };
  }
  if (d.status === "replied") return { label: "Actually Sent (Replied)", tone: "success" };
  if (d.status === "sent_manual" || d.status === "sent") return { label: "Actually Sent", tone: "success" };
  if (d.status === "approved") return { label: "Approved Draft", tone: "warning" };
  return { label: "Generated Draft", tone: "default" };
}

export default function OutreachPage() {
  const qc = useQueryClient();
  const [selectedCompanyId, setSelectedCompanyId] = useState("");
  const [customAngle, setCustomAngle] = useState("");
  const [activeDraft, setActiveDraft] = useState<OutreachDraft | null>(null);
  const [detailTab, setDetailTab] = useState<"email" | "linkedin" | "followup" | "evidence" | "activity">("email");
  const [editSubject, setEditSubject] = useState("");
  const [editBody, setEditBody] = useState("");
  const [editLinkedin, setEditLinkedin] = useState("");
  const [editFollowUp, setEditFollowUp] = useState("");
  const [followUpDays, setFollowUpDays] = useState("4");
  const [notice, setNotice] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const { data: drafts, isLoading } = useQuery({
    queryKey: ["outreach-drafts"],
    queryFn: () => apiFetch<OutreachDraft[]>("/outreach/drafts"),
  });

  const { data: companies } = useQuery({
    queryKey: ["companies-outreach"],
    queryFn: () => apiFetch<PaginatedResponse<Company>>("/companies?page_size=100"),
  });

  const { data: activities } = useQuery({
    queryKey: ["outreach-activities", activeDraft?.company_id],
    enabled: Boolean(activeDraft?.company_id),
    queryFn: () =>
      apiFetch<Array<{ id: string; activity_type: string; summary: string; occurred_at: string }>>(
        `/outreach/activities?company_id=${activeDraft!.company_id}`
      ),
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
        body: JSON.stringify({ company_id: selectedCompanyId, custom_angle: customAngle.trim() || undefined }),
      }),
    onSuccess: (draft) => {
      setErrMsg(null);
      setNotice("Generated draft created. Review evidence and approve before sending.");
      selectDraft(draft);
      setDetailTab("email");
      qc.invalidateQueries({ queryKey: ["outreach-drafts"] });
    },
    onError: () => setErrMsg("Could not generate outreach draft for this company."),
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
      setErrMsg(null);
      setNotice("Draft changes saved.");
      selectDraft(updated);
      qc.invalidateQueries({ queryKey: ["outreach-drafts"] });
    },
    onError: () => setErrMsg("Unable to save draft edits."),
  });

  const approveMutation = useMutation({
    mutationFn: (id: string) => apiFetch<OutreachDraft>(`/outreach/drafts/${id}/approve`, { method: "POST" }),
    onSuccess: (updated) => {
      setErrMsg(null);
      setNotice("Draft approved. Live sending remains disabled; copy to send manually or record a manual send.");
      selectDraft(updated);
      qc.invalidateQueries({ queryKey: ["outreach-drafts"] });
    },
    onError: () => setErrMsg("Unable to approve this draft."),
  });

  const markSentMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch<OutreachDraft>(`/outreach/drafts/${id}/mark-sent?follow_up_days=${Number(followUpDays) || 4}`, {
        method: "POST",
      }),
    onSuccess: (updated) => {
      setErrMsg(null);
      setNotice(`Recorded as manually sent. Follow-up reminder set for ${followUpDays} days.`);
      selectDraft(updated);
      qc.invalidateQueries({ queryKey: ["outreach-drafts"] });
      qc.invalidateQueries({ queryKey: ["outreach-activities"] });
    },
    onError: () => setErrMsg("Unable to mark draft as manually sent."),
  });

  const copyText = async (text: string, label: string) => {
    await navigator.clipboard.writeText(text);
    setNotice(`Copied ${label} to clipboard.`);
  };

  return (
    <AppShell
      title="Outreach"
      subtitle="Create, review, edit, and approve outreach drafts grounded in company research"
    >
      <div className="space-y-6">
        {notice && <Banner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
        {errMsg && <Banner tone="error" message={errMsg} onDismiss={() => setErrMsg(null)} />}

        <Banner
          tone="info"
          message="Direct email sending is disabled. Drafts must be approved by a team member before manual delivery. Mock sends are labeled separately from actually sent emails."
        />

        {/* Create Draft Card */}
        <Card>
          <CardHeader>
            <CardTitle>Create Draft</CardTitle>
            <CardDescription>Select a company and optional workflow focus to generate a reviewable draft.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4 lg:grid-cols-[minmax(260px,1fr)_minmax(260px,1fr)_auto] lg:items-end">
            <div className="space-y-2">
              <label htmlFor="outreach-company" className="block text-sm font-medium text-foreground">
                Company
              </label>
              <Select
                id="outreach-company"
                value={selectedCompanyId}
                onChange={(e) => setSelectedCompanyId(e.target.value)}
              >
                <option value="">Choose a company</option>
                {companies?.items.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </div>
            <div className="space-y-2">
              <label htmlFor="outreach-angle" className="block text-sm font-medium text-foreground">
                Workflow or focus angle (optional)
              </label>
              <Input
                id="outreach-angle"
                placeholder="e.g. Claims intake and loss runs"
                value={customAngle}
                onChange={(e) => setCustomAngle(e.target.value)}
              />
            </div>
            <div className="flex items-center gap-3">
              <Button
                className="w-full md:w-auto"
                onClick={() => generateMutation.mutate()}
                disabled={!selectedCompanyId || generateMutation.isPending}
              >
                <Sparkles className="h-4 w-4" />
                {generateMutation.isPending ? "Creating..." : "Create Draft"}
              </Button>
              {selectedCompanyId && (
                <Link href={`/companies/${selectedCompanyId}`} className="text-sm font-medium text-primary hover:underline">
                  Review Research
                </Link>
              )}
            </div>
          </CardContent>
        </Card>

        {/* Split Draft List + Draft Workspace */}
        <div className="grid gap-6 lg:grid-cols-[340px_minmax(0,1fr)] xl:grid-cols-[380px_minmax(0,1fr)]">
          <Card>
            <CardHeader>
              <CardTitle>Drafts ({drafts?.length ?? 0})</CardTitle>
              <CardDescription>Select a draft to review or approve.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {isLoading ? (
                <p className="text-sm text-muted-foreground">Loading drafts...</p>
              ) : !drafts || drafts.length === 0 ? (
                <EmptyState
                  icon={Mail}
                  title="No outreach drafts yet"
                  description="Choose a company above to create your first draft."
                />
              ) : (
                drafts.map((d) => {
                  const stage = draftStageInfo(d);
                  const active = activeDraft?.id === d.id;
                  return (
                    <button
                      key={d.id}
                      type="button"
                      onClick={() => selectDraft(d)}
                      className={`w-full rounded-lg border p-4 text-left transition-colors ${
                        active ? "border-primary bg-primary/5" : "border-border bg-card hover:bg-muted/40"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-foreground">{d.company_name || "Company"}</span>
                        <Badge tone={stage.tone}>{stage.label}</Badge>
                      </div>
                      <p className="mt-2 line-clamp-2 text-[13px] text-muted-foreground">{d.subject}</p>
                      <p className="mt-1.5 text-xs text-muted-foreground">
                        {new Date(d.created_at).toLocaleDateString()}
                      </p>
                    </button>
                  );
                })
              )}
            </CardContent>
          </Card>

          <Card>
            {!activeDraft ? (
              <CardContent className="py-16">
                <EmptyState
                  icon={Mail}
                  title="Select a draft"
                  description="Choose a draft from the list to inspect evidence, edit copy, and approve it."
                />
              </CardContent>
            ) : (
              <>
                <CardHeader>
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2.5">
                        <CardTitle>{activeDraft.company_name || "Draft Details"}</CardTitle>
                        <Badge tone={draftStageInfo(activeDraft).tone}>{draftStageInfo(activeDraft).label}</Badge>
                      </div>
                      <CardDescription>
                        {activeDraft.contact_name
                          ? `To: ${activeDraft.contact_name}${activeDraft.contact_title ? ` (${activeDraft.contact_title})` : ""}`
                          : "No specific contact linked yet"}
                      </CardDescription>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {activeDraft.status === "draft" && (
                        <Button size="sm" onClick={() => approveMutation.mutate(activeDraft.id)}>
                          <Check className="h-4 w-4" />
                          Approve Draft
                        </Button>
                      )}
                      {activeDraft.status === "approved" && (
                        <>
                          <Input
                            type="number"
                            className="h-9 w-20"
                            min={1}
                            max={30}
                            value={followUpDays}
                            onChange={(e) => setFollowUpDays(e.target.value)}
                            aria-label="Follow-up days"
                          />
                          <Button size="sm" onClick={() => markSentMutation.mutate(activeDraft.id)}>
                            <Send className="h-4 w-4" />
                            Mark Sent Manually
                          </Button>
                        </>
                      )}
                    </div>
                  </div>
                </CardHeader>

                <CardContent className="space-y-6">
                  {activeDraft.is_mock_send && (
                    <Banner
                      tone="warning"
                      message="This record is a mock email test. It was not delivered to an external inbox."
                    />
                  )}

                  <Tabs
                    value={detailTab}
                    onChange={setDetailTab}
                    tabs={[
                      { value: "email", label: "Email" },
                      { value: "linkedin", label: "LinkedIn" },
                      { value: "followup", label: "Follow-Up" },
                      { value: "evidence", label: "Evidence & Rationale", count: activeDraft.evidence_used.length },
                      { value: "activity", label: "Activity", count: activities?.length ?? 0 },
                    ]}
                  />

                  {detailTab === "email" && (
                    <div className="space-y-5">
                      <div className="space-y-2">
                        <label htmlFor="draft-subject" className="block text-sm font-medium text-foreground">
                          Email subject
                        </label>
                        <Input id="draft-subject" value={editSubject} onChange={(e) => setEditSubject(e.target.value)} />
                      </div>
                      <div className="space-y-2">
                        <label htmlFor="draft-body" className="block text-sm font-medium text-foreground">
                          Email body
                        </label>
                        <Textarea
                          id="draft-body"
                          className="min-h-[220px]"
                          value={editBody}
                          onChange={(e) => setEditBody(e.target.value)}
                        />
                      </div>
                      <div className="flex flex-wrap gap-2.5">
                        <Button onClick={() => saveDraftMutation.mutate()} disabled={saveDraftMutation.isPending}>
                          Save Changes
                        </Button>
                        <Button
                          variant="outline"
                          onClick={() => copyText(`Subject: ${editSubject}\n\n${editBody}`, "email")}
                        >
                          <Copy className="h-4 w-4" />
                          Copy Email
                        </Button>
                      </div>
                    </div>
                  )}

                  {detailTab === "linkedin" && (
                    <div className="space-y-4">
                      <div className="space-y-2">
                        <label htmlFor="draft-linkedin" className="block text-sm font-medium text-foreground">
                          LinkedIn introduction draft
                        </label>
                        <Textarea
                          id="draft-linkedin"
                          className="min-h-[160px]"
                          value={editLinkedin}
                          onChange={(e) => setEditLinkedin(e.target.value)}
                        />
                      </div>
                      <div className="flex gap-2.5">
                        <Button onClick={() => saveDraftMutation.mutate()}>Save Changes</Button>
                        <Button variant="outline" onClick={() => copyText(editLinkedin, "LinkedIn intro")}>
                          <Copy className="h-4 w-4" />
                          Copy Text
                        </Button>
                      </div>
                    </div>
                  )}

                  {detailTab === "followup" && (
                    <div className="space-y-4">
                      <div className="space-y-2">
                        <label htmlFor="draft-followup" className="block text-sm font-medium text-foreground">
                          Follow-up message draft
                        </label>
                        <Textarea
                          id="draft-followup"
                          className="min-h-[160px]"
                          value={editFollowUp}
                          onChange={(e) => setEditFollowUp(e.target.value)}
                        />
                      </div>
                      <div className="flex gap-2.5">
                        <Button onClick={() => saveDraftMutation.mutate()}>Save Changes</Button>
                        <Button variant="outline" onClick={() => copyText(editFollowUp, "follow-up draft")}>
                          <Copy className="h-4 w-4" />
                          Copy Text
                        </Button>
                      </div>
                    </div>
                  )}

                  {detailTab === "evidence" && (
                    <div className="space-y-4">
                      <div className="rounded-lg border border-border bg-muted/40 p-4">
                        <div className="text-sm font-semibold text-foreground">Reason for targeting</div>
                        <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
                          {activeDraft.targeting_reason}
                        </p>
                      </div>
                      {activeDraft.evidence_used.length === 0 ? (
                        <p className="text-sm text-muted-foreground">No specific public evidence excerpts were linked to this draft.</p>
                      ) : (
                        <div className="space-y-3">
                          {activeDraft.evidence_used.map((ev, i) => (
                            <div key={i} className="rounded-lg border border-border p-4 text-sm">
                              <p className="leading-relaxed text-foreground">&ldquo;{ev.excerpt}&rdquo;</p>
                              <div className="mt-2 flex flex-wrap items-center gap-3 text-[13px] text-muted-foreground">
                                <Badge tone="outline">{ev.page_type}</Badge>
                                <a
                                  href={ev.source_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-primary hover:underline"
                                >
                                  View source
                                </a>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {detailTab === "activity" && (
                    <div className="space-y-3">
                      {!activities || activities.length === 0 ? (
                        <p className="text-sm text-muted-foreground">No outreach activity recorded yet.</p>
                      ) : (
                        activities.map((a) => (
                          <div key={a.id} className="rounded-lg border border-border px-4 py-3 text-sm">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium capitalize text-foreground">
                                {a.activity_type.replace(/_/g, " ")}
                              </span>
                              <span className="text-[13px] text-muted-foreground">
                                {new Date(a.occurred_at).toLocaleString()}
                              </span>
                            </div>
                            <p className="mt-1 text-muted-foreground">{a.summary}</p>
                          </div>
                        ))
                      )}
                      <div className="pt-2">
                        <Link href="/replies" className="text-sm font-medium text-primary hover:underline">
                          Go to Replies to log an inbound response
                        </Link>
                      </div>
                    </div>
                  )}
                </CardContent>
              </>
            )}
          </Card>
        </div>
      </div>
    </AppShell>
  );
}
