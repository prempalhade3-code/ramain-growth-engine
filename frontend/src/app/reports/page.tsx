"use client";

import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { apiFetch, downloadCsv } from "@/lib/api";
import type { DashboardMetrics } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

interface ReportsSummary {
  source_performance: Array<{ source: string; companies: number; qualified: number; avg_score: number }>;
  industry_performance: Array<{ industry: string; companies: number; qualified: number; meetings: number; won: number }>;
}

const EXPORTS = [
  {
    title: "Companies CSV",
    description: "All active companies with websites, categories, locations, and discovery sources.",
    endpoint: "/reports/export/companies.csv",
    filename: "ramain_companies_report.csv",
  },
  {
    title: "Qualified Leads CSV",
    description: "Lead pipeline stages, scores, priority levels, and approval statuses.",
    endpoint: "/reports/export/leads.csv",
    filename: "ramain_leads_report.csv",
  },
  {
    title: "Acquisition Funnel CSV",
    description: "Funnel transitions with explicit counts, denominators, and N/A handling.",
    endpoint: "/analytics/funnel.csv",
    filename: "ramain_funnel_analytics.csv",
  },
  {
    title: "Outreach CSV",
    description: "Outreach drafts showing approval status, mock vs actual send status, and reply sentiment.",
    endpoint: "/reports/export/outreach.csv",
    filename: "ramain_outreach_report.csv",
  },
  {
    title: "Clay Enrichment CSV",
    description: "Active companies with research scores, fit tiers, and workflows ready for Clay upload.",
    endpoint: "/integrations/clay/export-csv?min_score=0",
    filename: "ramain_clay_enrichment_export.csv",
  },
];

function fmtRate(v?: number | null): string {
  return v === null || v === undefined ? "N/A" : `${v}%`;
}

export default function ReportsPage() {
  const { data: dashboard } = useQuery({
    queryKey: ["dashboard-reports"],
    queryFn: () => apiFetch<DashboardMetrics>("/analytics/dashboard"),
  });

  const { data: summary } = useQuery({
    queryKey: ["reports-summary"],
    queryFn: () => apiFetch<ReportsSummary>("/reports/summary"),
  });

  return (
    <AppShell
      title="Reports"
      subtitle="Export workspace datasets and review source and industry performance"
    >
      <div className="space-y-8">
        {/* Conversion Snapshot */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            ["Research to Qualified", fmtRate(dashboard?.conversion_rates.research_to_qualified_pct)],
            ["Sent to Reply", fmtRate(dashboard?.conversion_rates.sent_to_reply_pct)],
            ["Reply to Meeting", fmtRate(dashboard?.conversion_rates.reply_to_meeting_pct)],
            ["Meeting to Won", fmtRate(dashboard?.conversion_rates.meeting_to_won_pct)],
          ].map(([label, val]) => (
            <Card key={label}>
              <CardContent className="p-6">
                <div className="text-sm font-medium text-muted-foreground">{label}</div>
                <div className="mt-2.5 text-3xl font-semibold text-foreground">{val}</div>
              </CardContent>
            </Card>
          ))}
        </div>

        {/* CSV Exports */}
        <Card>
          <CardHeader>
            <CardTitle>CSV Exports</CardTitle>
            <CardDescription>Download live records from your workspace for reporting or external enrichment.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4 md:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-5">
            {EXPORTS.map((exp) => (
              <div
                key={exp.filename}
                className="flex flex-col justify-between gap-4 rounded-lg border border-border bg-card p-5"
              >
                <div className="space-y-1.5">
                  <div className="text-[15px] font-semibold text-foreground">{exp.title}</div>
                  <p className="text-sm leading-relaxed text-muted-foreground">{exp.description}</p>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  className="w-fit"
                  onClick={() => downloadCsv(exp.endpoint, exp.filename)}
                >
                  <Download className="h-4 w-4" />
                  Export CSV
                </Button>
              </div>
            ))}
          </CardContent>
        </Card>

        {/* Source & Industry Tables */}
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Source Performance</CardTitle>
              <CardDescription>Companies and average lead score by discovery source.</CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="border-b border-border bg-muted/40">
                    <tr>
                      <th className="px-6 py-3.5">Source</th>
                      <th className="px-4 py-3.5">Companies</th>
                      <th className="px-4 py-3.5">Qualified</th>
                      <th className="px-6 py-3.5 text-right">Avg Score</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {(summary?.source_performance || []).length === 0 ? (
                      <tr>
                        <td colSpan={4} className="px-6 py-6 text-center text-muted-foreground">
                          No source data yet.
                        </td>
                      </tr>
                    ) : (
                      summary?.source_performance.map((s) => (
                        <tr key={s.source} className="hover:bg-muted/30">
                          <td className="px-6 py-4 font-medium capitalize text-foreground">
                            {s.source.replace(/_/g, " ")}
                          </td>
                          <td className="px-4 py-4 text-muted-foreground">{s.companies}</td>
                          <td className="px-4 py-4 text-muted-foreground">{s.qualified}</td>
                          <td className="px-6 py-4 text-right font-medium text-foreground">{s.avg_score}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Industry Performance</CardTitle>
              <CardDescription>Pipeline outcomes segmented by industry.</CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="border-b border-border bg-muted/40">
                    <tr>
                      <th className="px-6 py-3.5">Industry</th>
                      <th className="px-4 py-3.5">Companies</th>
                      <th className="px-4 py-3.5">Qualified</th>
                      <th className="px-4 py-3.5">Meetings</th>
                      <th className="px-6 py-3.5 text-right">Won</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {(summary?.industry_performance || []).length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-6 py-6 text-center text-muted-foreground">
                          No industry data yet.
                        </td>
                      </tr>
                    ) : (
                      summary?.industry_performance.map((ind) => (
                        <tr key={ind.industry} className="hover:bg-muted/30">
                          <td className="px-6 py-4 font-medium text-foreground">{ind.industry}</td>
                          <td className="px-4 py-4 text-muted-foreground">{ind.companies}</td>
                          <td className="px-4 py-4 text-muted-foreground">{ind.qualified}</td>
                          <td className="px-4 py-4 text-muted-foreground">{ind.meetings}</td>
                          <td className="px-6 py-4 text-right font-medium text-foreground">{ind.won}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </AppShell>
  );
}
