"use client";

import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BarChart3, Download } from "lucide-react";
import { apiFetch, downloadCsv } from "@/lib/api";
import { AppShell } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";

interface FunnelAnalytics {
  counts: Record<string, number | null>;
  conversions: Array<{ stage: string; numerator: number; denominator: number; rate_pct: number | null }>;
  by_category: Record<string, { companies: number; researched: number; qualified: number }>;
  by_department: Record<string, { contacts: number; verified: number }>;
}

export default function AnalyticsPage() {
  const { data: funnel, isLoading } = useQuery({
    queryKey: ["analytics-funnel"],
    queryFn: () => apiFetch<FunnelAnalytics>("/analytics/funnel"),
  });

  const c = funnel?.counts;
  const chartData = c
    ? [
        { stage: "Discovered", count: Number(c.total_companies ?? 0) },
        { stage: "Researched", count: Number(c.researched_companies ?? 0) },
        { stage: "Qualified", count: Number(c.qualified_prospects ?? 0) },
        { stage: "Contacts", count: Number(c.total_contacts ?? 0) },
        { stage: "Drafts", count: Number(c.outreach_drafts ?? 0) },
        { stage: "Replies", count: Number(c.replies_received ?? 0) },
        { stage: "Meetings", count: Number(c.meetings_booked ?? 0) },
        { stage: "Won", count: Number(c.won_opportunities ?? 0) },
      ]
    : [];

  return (
    <AppShell
      title="Analytics"
      subtitle="Acquisition funnel and conversion performance from workspace records"
      actions={
        <Button
          size="sm"
          variant="outline"
          onClick={() => downloadCsv("/analytics/funnel.csv", "ramain_funnel_analytics.csv")}
        >
          <Download className="h-4 w-4" />
          Export Funnel CSV
        </Button>
      }
    >
      {isLoading ? (
        <p className="text-sm text-muted-foreground">Loading analytics...</p>
      ) : !funnel ? (
        <EmptyState
          icon={BarChart3}
          title="No analytics data available"
          description="Discover companies and run research to begin tracking acquisition metrics."
        />
      ) : (
        <div className="space-y-8">
          {/* Summary KPI Grid */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              ["Companies Discovered", c?.total_companies ?? 0],
              ["Companies Researched", c?.researched_companies ?? 0],
              ["Qualified Companies", c?.qualified_prospects ?? 0],
              ["Contacts Identified", c?.total_contacts ?? 0],
              ["Outreach Drafts", c?.outreach_drafts ?? 0],
              ["Mock Emails", c?.mock_emails_sent ?? 0],
              ["Actually Sent Emails", c?.actual_emails_sent ?? 0],
              ["Meetings Scheduled", c?.meetings_booked ?? 0],
            ].map(([label, val]) => (
              <Card key={String(label)}>
                <CardContent className="p-6">
                  <div className="text-sm font-medium text-muted-foreground">{label}</div>
                  <div className="mt-2.5 text-3xl font-semibold tracking-tight text-foreground">{val}</div>
                </CardContent>
              </Card>
            ))}
          </div>

          {/* Funnel Chart & Conversion Table side-by-side on wide screens */}
          <div className="grid gap-6 xl:grid-cols-12">
          <Card className="xl:col-span-7">
            <CardHeader>
              <CardTitle>Stage Volumes</CardTitle>
              <CardDescription>Total workspace counts at each stage of customer acquisition.</CardDescription>
            </CardHeader>
            <CardContent className="h-[360px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 10, right: 16, left: 0, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                  <XAxis dataKey="stage" tick={{ fontSize: 13, fill: "#475569" }} axisLine={false} tickLine={false} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 13, fill: "#475569" }} axisLine={false} tickLine={false} />
                  <Tooltip contentStyle={{ borderRadius: 8, borderColor: "#e2e8f0", fontSize: 13 }} />
                  <Bar dataKey="count" fill="#2f4bc4" radius={[4, 4, 0, 0]} maxBarSize={52} />
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>

          {/* Conversion Table */}
          <Card className="xl:col-span-5">
            <CardHeader>
              <CardTitle>Acquisition Funnel Conversions</CardTitle>
              <CardDescription>
                Each numerator counts only companies that progressed from the prior stage. Zero denominators display N/A.
              </CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="border-b border-border bg-muted/40">
                    <tr>
                      <th className="px-6 py-3.5">Transition</th>
                      <th className="px-4 py-3.5">Count / Denominator</th>
                      <th className="px-6 py-3.5 text-right">Conversion Rate</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {funnel.conversions.map((row) => (
                      <tr key={row.stage} className="hover:bg-muted/30">
                        <td className="px-6 py-4 font-medium text-foreground">{row.stage}</td>
                        <td className="px-4 py-4 text-muted-foreground">
                          {row.numerator} / {row.denominator}
                        </td>
                        <td className="px-6 py-4 text-right font-semibold text-foreground">
                          {row.rate_pct !== null && row.denominator > 0 ? `${row.rate_pct}%` : "N/A"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
          </div>
        </div>
      )}
    </AppShell>
  );
}
