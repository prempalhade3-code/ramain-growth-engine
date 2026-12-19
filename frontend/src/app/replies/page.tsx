"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Inbox, Plus } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { apiFetch } from "@/lib/api";

interface ReplyItem {
  id: string;
  company_id: string;
  sender_email: string | null;
  subject: string;
  body: string;
  received_at: string;
  ingestion_source: string;
  classification: string;
  classification_confidence: number;
  classification_explanation: string;
  suggested_next_action: string;
  suggested_response: string | null;
  review_status: string;
}

interface CompanyLite {
  id: string;
  name: string;
}

const CLS_TONE: Record<string, "success" | "info" | "warning" | "danger" | "default"> = {
  interested: "success",
  wants_meeting: "success",
  requests_info: "info",
  requests_pricing: "info",
  technical_question: "info",
  referral: "info",
  follow_up_later: "warning",
  out_of_office: "default",
  unsubscribe: "danger",
  not_interested: "danger",
  negative: "danger",
};

export default function RepliesPage() {
  const qc = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [companyId, setCompanyId] = useState("");
  const [senderEmail, setSenderEmail] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const { data: replies, isLoading } = useQuery({
    queryKey: ["replies"],
    queryFn: () => apiFetch<ReplyItem[]>("/replies"),
  });

  const { data: companies } = useQuery({
    queryKey: ["companies-lite"],
    queryFn: () => apiFetch<{ items: CompanyLite[] }>("/companies?page_size=100"),
  });

  const companyNameMap = Object.fromEntries((companies?.items || []).map((c) => [c.id, c.name]));
  const selectedReply = (replies || []).find((r) => r.id === selectedId) || (replies && replies[0]) || null;

  const createMut = useMutation({
    mutationFn: () =>
      apiFetch<{ classification: string; follow_ups_cancelled: number }>("/replies", {
        method: "POST",
        body: JSON.stringify({
          company_id: companyId,
          sender_email: senderEmail.trim() || undefined,
          subject: subject.trim(),
          body: body.trim(),
          ingestion_source: "manual",
        }),
      }),
    onSuccess: (res) => {
      setErrMsg(null);
      setMsg(`Reply logged and classified as ${res.classification.replace(/_/g, " ")}.`);
      setCompanyId("");
      setSenderEmail("");
      setSubject("");
      setBody("");
      setModalOpen(false);
      qc.invalidateQueries({ queryKey: ["replies"] });
    },
    onError: () => setErrMsg("Unable to save this reply. Check all required fields."),
  });

  const reviewMut = useMutation({
    mutationFn: ({ id, review_status }: { id: string; review_status: string }) =>
      apiFetch(`/replies/${id}/review`, {
        method: "PATCH",
        body: JSON.stringify({ review_status }),
      }),
    onSuccess: () => {
      setMsg("Reply review status updated.");
      qc.invalidateQueries({ queryKey: ["replies"] });
    },
    onError: () => setErrMsg("Could not update reply status."),
  });

  return (
    <AppShell
      title="Replies"
      subtitle="Review logged responses, classifications, and recommended follow-up actions"
      actions={
        <Button size="sm" onClick={() => setModalOpen(true)}>
          <Plus className="h-4 w-4" />
          Log Reply
        </Button>
      }
    >
      <div className="space-y-6">
        {msg && <Banner tone="success" message={msg} onDismiss={() => setMsg(null)} />}
        {errMsg && <Banner tone="error" message={errMsg} onDismiss={() => setErrMsg(null)} />}

        <Banner
          tone="info"
          message="Inbox sync is not connected. Add replies manually using Log Reply, or configure an authorized email provider in Integrations."
        />

        {isLoading ? (
          <p className="text-sm text-muted-foreground">Loading replies...</p>
        ) : !replies || replies.length === 0 ? (
          <EmptyState
            icon={Inbox}
            title="No replies recorded yet"
            description="No replies recorded yet. Add a reply manually or connect an authorised email provider."
            action={
              <Button onClick={() => setModalOpen(true)}>
                <Plus className="h-4 w-4" />
                Log Reply
              </Button>
            }
          />
        ) : (
          <div className="grid gap-6 lg:grid-cols-[360px_minmax(0,1fr)] xl:grid-cols-[400px_minmax(0,1fr)]">
            {/* Inbox List */}
            <Card>
              <CardHeader>
                <CardTitle>Inbox ({replies.length})</CardTitle>
                <CardDescription>Select a reply to read details.</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {replies.map((r) => {
                  const active = selectedReply?.id === r.id;
                  return (
                    <button
                      key={r.id}
                      type="button"
                      onClick={() => setSelectedId(r.id)}
                      className={`w-full rounded-lg border p-4 text-left transition-colors ${
                        active ? "border-primary bg-primary/5" : "border-border bg-card hover:bg-muted/40"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-foreground">
                          {companyNameMap[r.company_id] || "Company"}
                        </span>
                        <Badge tone={CLS_TONE[r.classification] || "default"}>
                          <span className="capitalize">{r.classification.replace(/_/g, " ")}</span>
                        </Badge>
                      </div>
                      <p className="mt-1.5 truncate text-sm text-foreground/90">{r.subject}</p>
                      <div className="mt-1.5 flex items-center justify-between text-[13px] text-muted-foreground">
                        <span>{r.sender_email || "Manual entry"}</span>
                        <span>{new Date(r.received_at).toLocaleDateString()}</span>
                      </div>
                    </button>
                  );
                })}
              </CardContent>
            </Card>

            {/* Selected Reply Details */}
            <Card>
              {selectedReply && (
                <>
                  <CardHeader>
                    <div className="flex flex-wrap items-start justify-between gap-4">
                      <div className="space-y-1.5">
                        <CardTitle>{selectedReply.subject}</CardTitle>
                        <CardDescription>
                          {companyNameMap[selectedReply.company_id] || "Company"}
                          {selectedReply.sender_email ? ` · ${selectedReply.sender_email}` : ""} ·{" "}
                          {new Date(selectedReply.received_at).toLocaleString()}
                        </CardDescription>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={CLS_TONE[selectedReply.classification] || "default"}>
                          <span className="capitalize">
                            {selectedReply.classification.replace(/_/g, " ")} (
                            {Math.round(selectedReply.classification_confidence * 100)}%)
                          </span>
                        </Badge>
                        <Badge tone="outline">
                          <span className="capitalize">{selectedReply.review_status.replace(/_/g, " ")}</span>
                        </Badge>
                      </div>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-6">
                    <div className="rounded-lg border border-border bg-card p-5">
                      <div className="mb-2 text-[13px] font-medium text-muted-foreground">Original Reply</div>
                      <p className="whitespace-pre-wrap text-[15px] leading-relaxed text-foreground">
                        {selectedReply.body}
                      </p>
                    </div>

                    <div className="grid gap-4 sm:grid-cols-2">
                      <div className="rounded-lg border border-border bg-muted/40 p-4 space-y-1.5">
                        <div className="text-[13px] font-medium text-muted-foreground">Reason for classification</div>
                        <p className="text-sm leading-relaxed text-foreground">
                          {selectedReply.classification_explanation}
                        </p>
                      </div>
                      <div className="rounded-lg border border-border bg-muted/40 p-4 space-y-1.5">
                        <div className="text-[13px] font-medium text-muted-foreground">Recommended next action</div>
                        <p className="text-sm leading-relaxed text-foreground">
                          {selectedReply.suggested_next_action}
                        </p>
                      </div>
                    </div>

                    {selectedReply.suggested_response && (
                      <div className="rounded-lg border border-border p-4 space-y-1.5">
                        <div className="text-[13px] font-medium text-muted-foreground">
                          Suggested response (requires human review before sending)
                        </div>
                        <p className="whitespace-pre-wrap text-sm leading-relaxed text-foreground">
                          {selectedReply.suggested_response}
                        </p>
                      </div>
                    )}

                    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-5">
                      <div className="flex flex-wrap gap-2.5">
                        <Button
                          variant="outline"
                          onClick={() => reviewMut.mutate({ id: selectedReply.id, review_status: "reviewed" })}
                        >
                          Mark Reviewed
                        </Button>
                        <Button onClick={() => reviewMut.mutate({ id: selectedReply.id, review_status: "actioned" })}>
                          Mark Actioned
                        </Button>
                      </div>
                      <Link
                        href={`/companies/${selectedReply.company_id}`}
                        className="text-sm font-medium text-primary hover:underline"
                      >
                        View Company Details
                      </Link>
                    </div>
                  </CardContent>
                </>
              )}
            </Card>
          </div>
        )}
      </div>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Log Reply"
        description="Manually record a prospect response to classify it and track follow-up status."
      >
        <form
          className="space-y-5"
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
        >
          <div className="space-y-2">
            <label htmlFor="reply-company" className="block text-sm font-medium text-foreground">
              Company
            </label>
            <Select id="reply-company" required value={companyId} onChange={(e) => setCompanyId(e.target.value)}>
              <option value="">Select a company</option>
              {(companies?.items || []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </div>

          <div className="space-y-2">
            <label htmlFor="reply-sender" className="block text-sm font-medium text-foreground">
              Sender email (optional)
            </label>
            <Input
              id="reply-sender"
              type="email"
              placeholder="sender@company.com"
              value={senderEmail}
              onChange={(e) => setSenderEmail(e.target.value)}
            />
          </div>

          <div className="space-y-2">
            <label htmlFor="reply-subject" className="block text-sm font-medium text-foreground">
              Subject
            </label>
            <Input
              id="reply-subject"
              required
              placeholder="Re: Follow-up"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
            />
          </div>

          <div className="space-y-2">
            <label htmlFor="reply-body" className="block text-sm font-medium text-foreground">
              Message body
            </label>
            <Textarea
              id="reply-body"
              required
              className="min-h-[140px]"
              placeholder="Paste the prospect's reply"
              value={body}
              onChange={(e) => setBody(e.target.value)}
            />
          </div>

          <div className="flex justify-end gap-2.5 border-t border-border pt-5">
            <Button type="button" variant="outline" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={!companyId || !subject.trim() || !body.trim() || createMut.isPending}>
              {createMut.isPending ? "Saving..." : "Log Reply"}
            </Button>
          </div>
        </form>
      </Modal>
    </AppShell>
  );
}
