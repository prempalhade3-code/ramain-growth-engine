"use client";

import React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowRight, Building2, CalendarCheck, Mail, Sparkles, Target, TrendingUp, Users } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { DashboardMetrics } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";

const CHART_COLORS = ["#4f46e5", "#0ea5e9", "#10b981", "#f59e0b", "#64748b"];

export default function DashboardPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => apiFetch<DashboardMetrics>("/analytics/dashboard"),
  });

  const kpis = data
    ? [
        { label: "Companies Discovered", value: data.total_companies, icon: Building2 },
        { label: "Qualified Leads", value: data.qualified_leads, icon: Target },
        { label: "High-Priority Prospects", value: data.high_priority_prospects, icon: Sparkles },
        { label: "Decision-Makers", value: data.decision_makers_identified, icon: Users },
        { label: "Outreach Drafts", value: data.outreach_drafts, icon: Mail },
        { label: "Emails Sent (Manual)", value: data.emails_sent, icon: Mail },
        { label: "Replies", value: data.replies, icon: TrendingUp },
        { label: "Positive Replies", value: data.positive_replies, icon: TrendingUp },
        { label: "Meetings Booked", value: data.meetings, icon: CalendarCheck },
        { label: "Opportunities", value: data.opportunities, icon: Target },
        { label: "Won Customers", value: data.won_customers, icon: Sparkles },
      ]
    : [];

  return (
    <AppShell
      title="Acquisition Dashboard"
      subtitle="Live customer discovery, problem intelligence, outreach, and pipeline metrics"
      actions={
        <>
          <Link href="/discovery">
            <Button size="sm">
              Discover Companies
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </Link>
          <Link href="/reports">
            <Button variant="outline" size="sm">
              Export Reports
            </Button>
          </Link>
        </>
      }
    >
      {isLoading && <div className="text-sm text-muted-foreground">Loading live metrics...</div>}
      {error && (
        <div className="rounded-md border border-rose-200 bg-rose-50 p-4 text-xs text-rose-700">
          Failed to load dashboard metrics: {(error as Error).message}
        </div>
      )}

      {data && (
        <div className="space-y-6">
          {/* KPI Grid */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
            {kpis.map((item) => {
              const Icon = item.icon;
              return (
                <Card key={item.label}>
                  <CardContent className="p-4">
                    <div className="flex items-center justify-between text-muted-foreground">
                      <span className="text-[11px] font-medium">{item.label}</span>
                      <Icon className="h-3.5 w-3.5" />
                    </div>
                    <div className="mt-2 text-2xl font-bold tracking-tight text-foreground">{item.value}</div>
                  </CardContent>
                </Card>
              );
            })}
          </div>

          {/* Conversion Rates Strip */}
          <Card>
            <CardContent className="flex flex-wrap items-center justify-between gap-4 p-4">
              <div>
                <div className="text-xs font-medium text-muted-foreground">Research → Qualified</div>
                <div className="text-lg font-semibold">{data.conversion_rates.research_to_qualified_pct ?? 0}%</div>
              </div>
              <div>
                <div className="text-xs font-medium text-muted-foreground">Sent → Reply</div>
                <div className="text-lg font-semibold">{data.conversion_rates.sent_to_reply_pct ?? 0}%</div>
              </div>
              <div>
                <div className="text-xs font-medium text-muted-foreground">Reply → Meeting</div>
                <div className="text-lg font-semibold">{data.conversion_rates.reply_to_meeting_pct ?? 0}%</div>
              </div>
              <div>
                <div className="text-xs font-medium text-muted-foreground">Meeting → Won</div>
                <div className="text-lg font-semibold">{data.conversion_rates.meeting_to_won_pct ?? 0}%</div>
              </div>
            </CardContent>
          </Card>

          {data.total_companies === 0 ? (
            <EmptyState
              icon={Building2}
              title="No prospects in database yet"
              description="Import company websites or upload a CSV in Company Discovery to populate your live acquisition funnel."
              action={
                <Link href="/discovery">
                  <Button size="sm">Start Discovering Companies</Button>
                </Link>
              }
            />
          ) : (
            <div className="grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle>Lead Generation Over Time</CardTitle>
                  <CardDescription>Companies discovered vs qualified by date</CardDescription>
                </CardHeader>
                <CardContent className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={data.lead_generation_over_time}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Line type="monotone" dataKey="discovered" stroke="#4f46e5" strokeWidth={2} name="Discovered" />
                      <Line type="monotone" dataKey="qualified" stroke="#10b981" strokeWidth={2} name="Qualified" />
                    </LineChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Qualification Funnel</CardTitle>
                  <CardDescription>Progression from discovery to closed customers</CardDescription>
                </CardHeader>
                <CardContent className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.qualification_funnel}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="stage" tick={{ fontSize: 11 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Outreach Performance</CardTitle>
                  <CardDescription>Drafts, human approvals, manual sends, and replies</CardDescription>
                </CardHeader>
                <CardContent className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.outreach_performance}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="metric" tick={{ fontSize: 11 }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#0ea5e9" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Industry Distribution</CardTitle>
                  <CardDescription>Discovered accounts segmented by target vertical</CardDescription>
                </CardHeader>
                <CardContent className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={data.industry_distribution}
                        dataKey="count"
                        nameKey="industry"
                        cx="50%"
                        cy="50%"
                        outerRadius={80}
                        label
                      >
                        {data.industry_distribution.map((_, index) => (
                          <Cell key={index} fill={CHART_COLORS[index % CHART_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip />
                    </PieChart>
                  </ResponsiveContainer>
                </CardContent>
              </Card>
            </div>
          )}
        </div>
      )}
    </AppShell>
  );
}
