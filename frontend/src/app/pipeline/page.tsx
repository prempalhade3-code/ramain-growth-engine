"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Kanban, Table2 } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { PipelineBoardStage } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";

export default function PipelinePage() {
  const qc = useQueryClient();
  const [view, setView] = useState<"kanban" | "table">("kanban");
  const [search, setSearch] = useState("");
  const [priority, setPriority] = useState("");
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
      qc.invalidateQueries({ queryKey: ["pipeline-board"] });
    },
    onError: (e: Error) => setErrMsg(e.message),
  });

  const handleStageChange = (leadId: string, nextStage: string) => {
    if (nextStage === "disqualified") {
      const reason = window.prompt("Reason for disqualifying this prospect:", "Not a fit for RamAIn ICP");
      if (reason === null) return;
      stageMutation.mutate({ leadId, pipelineStage: nextStage, disqualificationReason: reason || "Disqualified" });
      return;
    }
    stageMutation.mutate({ leadId, pipelineStage: nextStage });
  };

  const allItems = board?.stages.flatMap((s) => s.items.map((item) => ({ ...item, stageLabel: s.label }))) || [];

  return (
    <AppShell
      title="CRM Sales Pipeline"
      subtitle="Track every prospect across all 14 operational & sales stages"
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Input
            className="w-48"
            placeholder="Search pipeline..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Select className="w-36" value={priority} onChange={(e) => setPriority(e.target.value)}>
            <option value="">All Priorities</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </Select>
          <Button variant={view === "kanban" ? "primary" : "outline"} size="sm" onClick={() => setView("kanban")}>
            <Kanban className="h-3.5 w-3.5" />
            Kanban
          </Button>
          <Button variant={view === "table" ? "primary" : "outline"} size="sm" onClick={() => setView("table")}>
            <Table2 className="h-3.5 w-3.5" />
            Table
          </Button>
        </div>
      }
    >
      {errMsg && (
        <div className="mb-4 rounded-md border border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-700">{errMsg}</div>
      )}
      {isLoading || !board ? (
        <p className="text-xs text-muted-foreground">Loading pipeline...</p>
      ) : view === "kanban" ? (
        <div className="flex gap-3 overflow-x-auto pb-4">
          {board.stages.map((stage) => (
            <div key={stage.key} className="w-64 shrink-0 rounded-lg border border-border bg-muted/40 p-2.5">
              <div className="mb-2.5 flex items-center justify-between px-1">
                <span className="text-xs font-semibold text-foreground">{stage.label}</span>
                <Badge tone="outline">{stage.items.length}</Badge>
              </div>
              <div className="space-y-2">
                {stage.items.length === 0 ? (
                  <div className="rounded border border-dashed border-border p-3 text-center text-[11px] text-muted-foreground">
                    Empty
                  </div>
                ) : (
                  stage.items.map((item) => (
                    <Card key={item.lead_id}>
                      <CardContent className="space-y-2 p-3 text-xs">
                        <div className="flex items-start justify-between gap-1">
                          <Link href={`/companies/${item.company_id}`} className="font-semibold hover:text-primary">
                            {item.company_name}
                          </Link>
                          <Badge
                            tone={
                              item.priority === "high" ? "success" : item.priority === "medium" ? "warning" : "outline"
                            }
                          >
                            {item.score}
                          </Badge>
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {item.industry} · {item.domain}
                        </div>
                        <Select
                          className="h-7 text-[11px]"
                          value={item.pipeline_stage}
                          onChange={(e) => handleStageChange(item.lead_id, e.target.value)}
                        >
                          {board.stages.map((s) => (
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
          <CardContent className="p-4">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-4 font-medium">Company</th>
                    <th className="py-2 pr-4 font-medium">Industry</th>
                    <th className="py-2 pr-4 font-medium">Score</th>
                    <th className="py-2 pr-4 font-medium">Priority</th>
                    <th className="py-2 pr-4 font-medium">Stage</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {allItems.map((item) => (
                    <tr key={item.lead_id}>
                      <td className="py-2.5 pr-4 font-medium">
                        <Link href={`/companies/${item.company_id}`} className="hover:text-primary">
                          {item.company_name}
                        </Link>
                      </td>
                      <td className="py-2.5 pr-4">{item.industry}</td>
                      <td className="py-2.5 pr-4 font-semibold">{item.score}</td>
                      <td className="py-2.5 pr-4">
                        <Badge tone={item.priority === "high" ? "success" : "outline"}>{item.priority}</Badge>
                      </td>
                      <td className="py-2.5 pr-4">
                        <Select
                          className="h-8 w-52 text-xs"
                          value={item.pipeline_stage}
                          onChange={(e) => handleStageChange(item.lead_id, e.target.value)}
                        >
                          {board.stages.map((s) => (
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
    </AppShell>
  );
}
