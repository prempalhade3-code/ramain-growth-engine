"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Calendar, Plus } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { apiFetch } from "@/lib/api";

interface MeetingItem {
  id: string;
  company_id: string;
  title: string;
  participants: string[];
  scheduled_at: string;
  timezone: string;
  duration_minutes: number;
  meeting_source: string;
  status: string;
  agenda: string | null;
  outcome: string | null;
  next_steps: string | null;
}

interface CompanyLite {
  id: string;
  name: string;
}

const STATUS_TONE: Record<string, "success" | "danger" | "warning" | "info" | "outline"> = {
  completed: "success",
  confirmed: "info",
  scheduled: "info",
  rescheduled: "warning",
  no_show: "danger",
  cancelled: "danger",
};

export default function MeetingsPage() {
  const qc = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);
  const [companyId, setCompanyId] = useState("");
  const [title, setTitle] = useState("");
  const [scheduledAt, setScheduledAt] = useState("2026-12-22T15:00");
  const [duration, setDuration] = useState("30");
  const [agenda, setAgenda] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const { data: meetings, isLoading } = useQuery({
    queryKey: ["meetings"],
    queryFn: () => apiFetch<MeetingItem[]>("/meetings"),
  });

  const { data: companies } = useQuery({
    queryKey: ["companies-lite"],
    queryFn: () => apiFetch<{ items: CompanyLite[] }>("/companies?page_size=100"),
  });

  const companyMap = Object.fromEntries((companies?.items || []).map((c) => [c.id, c.name]));

  const createMut = useMutation({
    mutationFn: () =>
      apiFetch("/meetings", {
        method: "POST",
        body: JSON.stringify({
          company_id: companyId,
          title: title.trim(),
          scheduled_at: new Date(scheduledAt).toISOString(),
          timezone: "America/New_York",
          duration_minutes: Number(duration) || 30,
          agenda: agenda.trim() || undefined,
          meeting_source: "manual",
        }),
      }),
    onSuccess: () => {
      setErrMsg(null);
      setNotice("Meeting scheduled.");
      setCompanyId("");
      setTitle("");
      setAgenda("");
      setModalOpen(false);
      qc.invalidateQueries({ queryKey: ["meetings"] });
    },
    onError: () => setErrMsg("Unable to schedule meeting. Check all fields and try again."),
  });

  const statusMut = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      apiFetch(`/meetings/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      }),
    onSuccess: () => {
      setNotice("Meeting status updated.");
      qc.invalidateQueries({ queryKey: ["meetings"] });
    },
    onError: () => setErrMsg("Could not update meeting status."),
  });

  return (
    <AppShell
      title="Meetings"
      subtitle="Track discovery calls, agendas, outcomes, and follow-up actions"
      actions={
        <Button size="sm" onClick={() => setModalOpen(true)}>
          <Plus className="h-4 w-4" />
          Schedule Meeting
        </Button>
      }
    >
      <div className="space-y-6">
        {notice && <Banner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
        {errMsg && <Banner tone="error" message={errMsg} onDismiss={() => setErrMsg(null)} />}

        <Banner
          tone="info"
          message="Calendar sync is not connected. Meetings are tracked manually in RamAIn."
        />

        <Card>
          <CardHeader>
            <CardTitle>Scheduled Meetings ({meetings?.length ?? 0})</CardTitle>
            <CardDescription>Update meeting status directly as conversations progress.</CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            {isLoading ? (
              <p className="p-6 text-sm text-muted-foreground">Loading meetings...</p>
            ) : !meetings || meetings.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  icon={Calendar}
                  title="No meetings scheduled yet"
                  description="No meetings scheduled yet."
                  action={
                    <Button onClick={() => setModalOpen(true)}>
                      <Plus className="h-4 w-4" />
                      Schedule Meeting
                    </Button>
                  }
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="border-b border-border bg-muted/40">
                    <tr>
                      <th className="px-6 py-3.5">Meeting title</th>
                      <th className="px-4 py-3.5">Company</th>
                      <th className="px-4 py-3.5">Date &amp; time</th>
                      <th className="px-4 py-3.5">Duration</th>
                      <th className="px-4 py-3.5">Agenda / Outcome</th>
                      <th className="px-6 py-3.5">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {meetings.map((m) => (
                      <tr key={m.id} className="hover:bg-muted/30">
                        <td className="px-6 py-4 align-top">
                          <div className="font-medium text-foreground">{m.title}</div>
                          {m.participants.length > 0 && (
                            <div className="mt-0.5 text-[13px] text-muted-foreground">
                              {m.participants.join(", ")}
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-4 align-top">
                          <Link href={`/companies/${m.company_id}`} className="text-foreground hover:text-primary">
                            {companyMap[m.company_id] || "View company"}
                          </Link>
                        </td>
                        <td className="px-4 py-4 align-top text-muted-foreground">
                          <div>{new Date(m.scheduled_at).toLocaleString()}</div>
                          <div className="text-[13px]">{m.timezone}</div>
                        </td>
                        <td className="px-4 py-4 align-top text-muted-foreground">{m.duration_minutes} min</td>
                        <td className="min-w-[260px] max-w-[500px] px-4 py-4 align-top text-[13px] text-muted-foreground">
                          {m.agenda && <p>{m.agenda}</p>}
                          {m.outcome && <p className="mt-1 text-foreground">Outcome: {m.outcome}</p>}
                          {m.next_steps && <p className="mt-1">Next: {m.next_steps}</p>}
                          {!m.agenda && !m.outcome && !m.next_steps && "—"}
                        </td>
                        <td className="px-6 py-4 align-top">
                          <div className="flex flex-col items-start gap-2">
                            <Badge tone={STATUS_TONE[m.status] || "outline"}>
                              <span className="capitalize">{m.status.replace(/_/g, " ")}</span>
                            </Badge>
                            <Select
                              className="h-9 w-36"
                              aria-label={`Update status for ${m.title}`}
                              value={m.status}
                              onChange={(e) => statusMut.mutate({ id: m.id, status: e.target.value })}
                            >
                              <option value="scheduled">Scheduled</option>
                              <option value="confirmed">Confirmed</option>
                              <option value="completed">Completed</option>
                              <option value="rescheduled">Rescheduled</option>
                              <option value="no_show">No show</option>
                              <option value="cancelled">Cancelled</option>
                            </Select>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Schedule Meeting"
        description="Log a discovery call or follow-up meeting for a company."
      >
        <form
          className="space-y-5"
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
        >
          <div className="space-y-2">
            <label htmlFor="meeting-company" className="block text-sm font-medium text-foreground">
              Company
            </label>
            <Select id="meeting-company" required value={companyId} onChange={(e) => setCompanyId(e.target.value)}>
              <option value="">Select a company</option>
              {(companies?.items || []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </div>
          <div className="space-y-2">
            <label htmlFor="meeting-title" className="block text-sm font-medium text-foreground">
              Meeting title
            </label>
            <Input
              id="meeting-title"
              required
              placeholder="e.g. Discovery call"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <label htmlFor="meeting-time" className="block text-sm font-medium text-foreground">
                Date and time
              </label>
              <Input
                id="meeting-time"
                type="datetime-local"
                required
                value={scheduledAt}
                onChange={(e) => setScheduledAt(e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <label htmlFor="meeting-duration" className="block text-sm font-medium text-foreground">
                Duration (minutes)
              </label>
              <Select id="meeting-duration" value={duration} onChange={(e) => setDuration(e.target.value)}>
                <option value="15">15 minutes</option>
                <option value="30">30 minutes</option>
                <option value="45">45 minutes</option>
                <option value="60">60 minutes</option>
              </Select>
            </div>
          </div>
          <div className="space-y-2">
            <label htmlFor="meeting-agenda" className="block text-sm font-medium text-foreground">
              Agenda (optional)
            </label>
            <Textarea
              id="meeting-agenda"
              placeholder="Key topics or workflows to cover"
              value={agenda}
              onChange={(e) => setAgenda(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2.5 border-t border-border pt-5">
            <Button type="button" variant="outline" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={!companyId || !title.trim() || createMut.isPending}>
              {createMut.isPending ? "Saving..." : "Schedule Meeting"}
            </Button>
          </div>
        </form>
      </Modal>
    </AppShell>
  );
}
