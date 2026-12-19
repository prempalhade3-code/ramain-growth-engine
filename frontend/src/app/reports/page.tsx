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
      title="Acquisition Reports & Exports"
      subtitle="Measure discovery source quality, industry conversion, and outreach performance"
      actions={
        <>
          <Button
            size="sm"
            variant="outline"
            onClick={() => downloadCsv("/reports/export/companies.csv", "ramain_companies_report.csv")}
          >
            <Download className="h-3.5 w-3.5" />
            Export Companies CSV
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => downloadCsv("/reports/export/leads.csv", "ramain_leads_report.csv")}
          >
            <Download className="h-3.5 w-3.5" />
            Export Leads CSV
          </Button>
          <Button
            size="sm"
            onClick={() => downloadCsv("/reports/export/outreach.csv", "ramain_outreach_report.csv")}
          >
            <Download className="h-3.5 w-3.5" />
            Export Outreach CSV
          </Button>
        </>
      }
    >
      <div className="space-y-6">
        <div className="grid gap-4 md:grid-cols-4">
          <Card>
            <CardContent className="p-4">
              <div className="text-xs text-muted-foreground">Research → Qualified</div>
              <div className="mt-1 text-2xl font-bold">{dashboard?.conversion_rates.research_to_qualified_pct ?? 0}%</div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <div className="text-xs text-muted-foreground">Sent → Reply Rate</div>
              <div className="mt-1 text-2xl font-bold">{dashboard?.conversion_rates.sent_to_reply_pct ?? 0}%</div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <div className="text-xs text-muted-foreground">Reply → Meeting</div>
              <div className="mt-1 text-2xl font-bold">{dashboard?.conversion_rates.reply_to_meeting_pct ?? 0}%</div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <div className="text-xs text-muted-foreground">Meeting → Won</div>
              <div className="mt-1 text-2xl font-bold">{dashboard?.conversion_rates.meeting_to_won_pct ?? 0}%</div>
            </CardContent>
          </Card>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Lead Source Performance</CardTitle>
              <CardDescription>Quality and average lead score by discovery source</CardDescription>
            </CardHeader>
            <CardContent>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-4 font-medium">Source</th>
                    <th className="py-2 pr-4 font-medium">Companies</th>
                    <th className="py-2 pr-4 font-medium">Qualified</th>
                    <th className="py-2 font-medium">Avg Score</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {summary?.source_performance.map((s) => (
                    <tr key={s.source}>
                      <td className="py-2 pr-4 font-medium capitalize">{s.source.replace(/_/g, " ")}</td>
                      <td className="py-2 pr-4">{s.companies}</td>
                      <td className="py-2 pr-4">{s.qualified}</td>
                      <td className="py-2">{s.avg_score}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Industry Performance</CardTitle>
              <CardDescription>Conversion outcomes segmented by target vertical</CardDescription>
            </CardHeader>
            <CardContent>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-4 font-medium">Industry</th>
                    <th className="py-2 pr-4 font-medium">Companies</th>
                    <th className="py-2 pr-4 font-medium">Qualified</th>
                    <th className="py-2 pr-4 font-medium">Meetings</th>
                    <th className="py-2 font-medium">Won</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {summary?.industry_performance.map((ind) => (
                    <tr key={ind.industry}>
                      <td className="py-2 pr-4 font-medium">{ind.industry}</td>
                      <td className="py-2 pr-4">{ind.companies}</td>
                      <td className="py-2 pr-4">{ind.qualified}</td>
                      <td className="py-2 pr-4">{ind.meetings}</td>
                      <td className="py-2">{ind.won}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </div>
      </div>
    </AppShell>
  );
}
