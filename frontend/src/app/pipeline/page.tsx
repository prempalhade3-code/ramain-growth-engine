"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Kanban, Table2 } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { PipelineBoardStage } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select } from "@/components/ui/input";

const CORE_STAGE_KEYS = new Set([
  "discovered",
  "research_pending",
  "research_completed",
  "qualified",
  "decision_maker_identified",
  "outreach_drafted",
  "outreach_approved",
  "contacted",
  "replied",
  "meeting_scheduled",
  "opportunity",
  "won",
  "lost",
]);

export default function SalesPipelinePage() {
  const qc = useQueryClient();
  const [view, setView] = useState<"kanban" | "table">("kanban");
  const [search, setSearch] = useState("");
  const [priority, setPriority] = useState("");
  const [showAllStages, setShowAllStages] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const { data: board, isLoading } = useQuery({
    queryKey: ["pipeline-board", search, priority],
    queryFn: () => {
      const p = new URLSearchParams();
      if (search) p.set("search", search);
      if (priority) p.set("priority", priority);
      return apiFetch<{ stages: PipelineBoardStage[] }>(`/pipeline/board?${p.toString()}`);
    },
  });

  const stageMutation = useMutation({
    mutationFn: ({
      leadId,
      pipelineStage,
      disqualificationReason,
    }: {
      leadId: string;
      pipelineStage: string;
      disqualificationReason?: string;
    }) =>
      apiFetch(`/pipeline/leads/${leadId}/stage`, {
        method: "PATCH",
        body: JSON.stringify({
          pipeline_stage: pipelineStage,
          disqualification_reason: disqualificationReason,
        }),
      }),
    onSuccess: () => {
      setErrMsg(null);
      setNotice("Pipeline stage updated.");
      qc.invalidateQueries({ queryKey: ["pipeline-board"] });
    },
    onError: () => setErrMsg("Could not update pipeline stage."),
  });

  const handleStageChange = (leadId: string, nextStage: string) => {
    if (nextStage === "disqualified") {
      const reason = window.prompt("Reason for disqualifying this company:", "Not a fit for our ICP");
      if (reason === null) return;
      stageMutation.mutate({ leadId, pipelineStage: nextStage, disqualificationReason: reason || "Disqualified" });
      return;
    }
    stageMutation.mutate({ leadId, pipelineStage: nextStage });
  };

  const allStages = board?.stages || [];
  const visibleStages = showAllStages
    ? allStages
    : allStages.filter((s) => CORE_STAGE_KEYS.has(s.key) || s.items.length > 0);
  const allItems = allStages.flatMap((s) => s.items.map((item) => ({ ...item, stageLabel: s.label })));

  return (
    <AppShell
      title="Sales Pipeline"
      subtitle="Move qualified companies smoothly from discovery through closed deals"
      actions={
        <div className="flex items-center gap-2">
          <Button variant={view === "kanban" ? "primary" : "outline"} size="sm" onClick={() => setView("kanban")}>
            <Kanban className="h-4 w-4" />
            Kanban
          </Button>
          <Button variant={view === "table" ? "primary" : "outline"} size="sm" onClick={() => setView("table")}>
            <Table2 className="h-4 w-4" />
            Table
          </Button>
        </div>
      }
    >
      <div className="space-y-6">
        {notice && <Banner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
        {errMsg && <Banner tone="error" message={errMsg} onDismiss={() => setErrMsg(null)} />}

        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <Input
              className="w-64"
              placeholder="Search companies"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="Search pipeline"
            />
            <Select
              className="w-44"
              value={priority}
              onChange={(e) => setPriority(e.target.value)}
              aria-label="Filter by priority"
            >
              <option value="">All priorities</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </Select>
          </div>
          {view === "kanban" && allStages.length > 13 && (
            <label className="flex items-center gap-2 text-sm text-muted-foreground">
              <input
                type="checkbox"
                checked={showAllStages}
                onChange={(e) => setShowAllStages(e.target.checked)}
              />
              Show additional stages ({allStages.length})
            </label>
          )}
        </div>

        {isLoading || !board ? (
          <p className="text-sm text-muted-foreground">Loading sales pipeline...</p>
        ) : allItems.length === 0 ? (
          <EmptyState
            icon={Kanban}
            title="No companies in pipeline"
            description="No companies match your filters. Try adjusting search or discover companies first."
          />
        ) : view === "kanban" ? (
          <div className="flex gap-4 overflow-x-auto pb-6">
            {visibleStages.map((stage) => (
              <div
                key={stage.key}
                className="flex min-w-[268px] flex-1 flex-col rounded-lg border border-border bg-muted/50 p-3.5"
              >
                <div className="mb-3.5 flex items-center justify-between gap-2 px-1">
                  <span className="text-sm font-semibold text-foreground">{stage.label}</span>
                  <span className="rounded-full bg-card px-2 py-0.5 text-xs font-medium text-muted-foreground border border-border">
                    {stage.items.length}
                  </span>
                </div>
                <div className="space-y-3">
                  {stage.items.length === 0 ? (
                    <div className="rounded-md border border-dashed border-border/80 bg-card/50 px-4 py-6 text-center text-[13px] text-muted-foreground">
                      No companies
                    </div>
                  ) : (
                    stage.items.map((item) => (
                      <Card key={item.lead_id}>
                        <CardContent className="space-y-3 p-4">
                          <div className="flex items-start justify-between gap-2">
                            <Link
                              href={`/companies/${item.company_id}`}
                              className="text-sm font-semibold leading-snug text-foreground hover:text-primary"
                            >
                              {item.company_name}
                            </Link>
                            <Badge
                              tone={
                                item.priority === "high"
                                  ? "success"
                                  : item.priority === "medium"
                                    ? "warning"
                                    : "outline"
                              }
                            >
                              {item.score}
                            </Badge>
                          </div>
                          <div className="text-[13px] text-muted-foreground">{item.industry}</div>
                          {item.next_follow_up_at && (
                            <div className="text-xs text-muted-foreground">
                              Follow-up: {new Date(item.next_follow_up_at).toLocaleDateString()}
                            </div>
                          )}
                          <Select
                            className="h-9"
                            aria-label={`Move ${item.company_name} stage`}
                            value={item.pipeline_stage}
                            onChange={(e) => handleStageChange(item.lead_id, e.target.value)}
                          >
                            {allStages.map((s) => (
                              <option key={s.key} value={s.key}>
                                {s.label}
                              </option>
                            ))}
                          </Select>
                        </CardContent>
                      </Card>
                    ))
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <Card>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="border-b border-border bg-muted/40">
                    <tr>
                      <th className="px-6 py-3.5">Company</th>
                      <th className="px-4 py-3.5">Industry</th>
                      <th className="px-4 py-3.5">Score</th>
                      <th className="px-4 py-3.5">Priority</th>
                      <th className="px-6 py-3.5">Current stage</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {allItems.map((item) => (
                      <tr key={item.lead_id} className="hover:bg-muted/30">
                        <td className="px-6 py-4 font-medium">
                          <Link href={`/companies/${item.company_id}`} className="text-foreground hover:text-primary">
                            {item.company_name}
                          </Link>
                        </td>
                        <td className="px-4 py-4 text-muted-foreground">{item.industry}</td>
                        <td className="px-4 py-4 font-semibold text-foreground">{item.score}</td>
                        <td className="px-4 py-4">
                          <Badge tone={item.priority === "high" ? "success" : item.priority === "medium" ? "warning" : "outline"}>
                            <span className="capitalize">{item.priority}</span>
                          </Badge>
                        </td>
                        <td className="px-6 py-4">
                          <Select
                            className="h-9 w-56"
                            aria-label={`Stage for ${item.company_name}`}
                            value={item.pipeline_stage}
                            onChange={(e) => handleStageChange(item.lead_id, e.target.value)}
                          >
                            {allStages.map((s) => (
                              <option key={s.key} value={s.key}>
                                {s.label}
                              </option>
                            ))}
                          </Select>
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
