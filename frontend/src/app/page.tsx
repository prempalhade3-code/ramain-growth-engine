"use client";

import React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ArrowRight,
  Building2,
  Calendar,
  CheckCircle2,
  Compass,
  FileSearch,
  Inbox,
  Mail,
  Users,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { DashboardMetrics } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";

interface FunnelSummary {
  counts: {
    total_companies: number;
    researched_companies: number;
    research_needs_review: number;
    qualified_prospects: number;
    total_contacts: number;
    outreach_drafts: number;
    approved_outreach: number;
    emails_sent: number;
    actual_emails_sent?: number;
    mock_emails_sent?: number;
    replies_received: number;
    meetings_booked: number;
    active_opportunities: number;
  };
}

function fmtRate(val?: number | null): string {
  return val === null || val === undefined ? "N/A" : `${val}%`;
}

export default function OverviewPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => apiFetch<DashboardMetrics>("/analytics/dashboard"),
  });

  const { data: funnel } = useQuery({
    queryKey: ["analytics-funnel"],
    queryFn: () => apiFetch<FunnelSummary>("/analytics/funnel"),
  });

  const counts = funnel?.counts;
  const kpis = data
    ? [
        { label: "Companies Discovered", value: counts?.total_companies ?? data.total_companies, href: "/discovery", icon: Compass },
        { label: "Companies Researched", value: counts?.researched_companies ?? 0, href: "/research", icon: FileSearch },
        { label: "Qualified Companies", value: counts?.qualified_prospects ?? data.qualified_leads, href: "/qualified", icon: CheckCircle2 },
        { label: "Contacts Identified", value: counts?.total_contacts ?? data.decision_makers_identified, href: "/contacts", icon: Users },
        { label: "Outreach Drafts", value: counts?.outreach_drafts ?? data.outreach_drafts, href: "/outreach", icon: Mail },
        { label: "Replies Received", value: counts?.replies_received ?? data.replies, href: "/replies", icon: Inbox },
        { label: "Meetings Scheduled", value: counts?.meetings_booked ?? data.meetings, href: "/meetings", icon: Calendar },
        { label: "Active Opportunities", value: counts?.active_opportunities ?? data.opportunities, href: "/pipeline", icon: Building2 },
      ]
    : [];

  const draftsPending = Math.max(0, (counts?.outreach_drafts ?? 0) - (counts?.approved_outreach ?? 0));
  const needsResearch = counts?.research_needs_review ?? 0;

  return (
    <AppShell
      title="Overview"
      subtitle="Summary of company discovery, research progress, and sales activity"
      actions={
        <div className="flex flex-wrap items-center gap-2.5">
          <Link href="/reports">
            <Button variant="outline" size="sm">
              Export Reports
            </Button>
          </Link>
          <Link href="/discovery">
            <Button size="sm">
              Discover Companies
              <ArrowRight className="h-4 w-4" />
            </Button>
          </Link>
        </div>
      }
    >
      <div className="space-y-8">
        {isLoading && <p className="text-sm text-muted-foreground">Loading workspace overview...</p>}
        {error && (
          <Banner
            tone="error"
            message="Unable to load workspace metrics right now. Please refresh or check that the backend service is running."
          />
        )}

        {data && (
          <>
            {/* Key Metrics */}
            <section className="space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {kpis.map((item) => {
                  const Icon = item.icon;
                  return (
                    <Link key={item.label} href={item.href} className="group block">
                      <Card className="h-full transition-colors group-hover:border-primary/40">
                        <CardContent className="p-6">
                          <div className="flex items-center justify-between gap-3">
                            <span className="text-sm font-medium text-muted-foreground">{item.label}</span>
                            <Icon className="h-4 w-4 shrink-0 text-muted-foreground group-hover:text-primary" />
                          </div>
                          <div className="mt-3 text-3xl font-semibold tracking-tight text-foreground">
                            {item.value}
                          </div>
                        </CardContent>
                      </Card>
                    </Link>
                  );
                })}
              </div>
            </section>

            {/* Attention & Quick Actions */}
            <section className="grid gap-6 xl:grid-cols-12">
              <Card className="xl:col-span-8">
                <CardHeader>
                  <CardTitle>Pipeline Conversion Summary</CardTitle>
                  <CardDescription>
                    Stage conversion rates from workspace records (shows N/A when denominator is zero)
                  </CardDescription>
                </CardHeader>
                <CardContent className="grid grid-cols-2 gap-6 sm:grid-cols-4">
                  <div className="space-y-1">
                    <div className="text-sm text-muted-foreground">Research to Qualified</div>
                    <div className="text-2xl font-semibold text-foreground">
                      {fmtRate(data.conversion_rates.research_to_qualified_pct)}
                    </div>
                  </div>
                  <div className="space-y-1">
                    <div className="text-sm text-muted-foreground">Sent to Reply</div>
                    <div className="text-2xl font-semibold text-foreground">
                      {fmtRate(data.conversion_rates.sent_to_reply_pct)}
                    </div>
                  </div>
                  <div className="space-y-1">
                    <div className="text-sm text-muted-foreground">Reply to Meeting</div>
                    <div className="text-2xl font-semibold text-foreground">
                      {fmtRate(data.conversion_rates.reply_to_meeting_pct)}
                    </div>
                  </div>
                  <div className="space-y-1">
                    <div className="text-sm text-muted-foreground">Meeting to Won</div>
                    <div className="text-2xl font-semibold text-foreground">
                      {fmtRate(data.conversion_rates.meeting_to_won_pct)}
                    </div>
                  </div>
                </CardContent>
              </Card>

              <Card className="xl:col-span-4">
                <CardHeader>
                  <CardTitle>Requires Attention</CardTitle>
                  <CardDescription>Suggested next steps</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  <Link
                    href="/research"
                    className="flex items-center justify-between rounded-md border border-border px-4 py-3 text-sm transition-colors hover:bg-accent"
                  >
                    <span className="font-medium text-foreground">Companies to review</span>
                    <span className="font-semibold text-muted-foreground">{needsResearch}</span>
                  </Link>
                  <Link
                    href="/outreach"
                    className="flex items-center justify-between rounded-md border border-border px-4 py-3 text-sm transition-colors hover:bg-accent"
                  >
                    <span className="font-medium text-foreground">Drafts awaiting approval</span>
                    <span className="font-semibold text-muted-foreground">{draftsPending}</span>
                  </Link>
                  <Link
                    href="/replies"
                    className="flex items-center justify-between rounded-md border border-border px-4 py-3 text-sm transition-colors hover:bg-accent"
                  >
                    <span className="font-medium text-foreground">Logged replies</span>
                    <span className="font-semibold text-muted-foreground">{counts?.replies_received ?? 0}</span>
                  </Link>
                </CardContent>
              </Card>
            </section>

            {/* Charts */}
            {data.total_companies === 0 ? (
              <EmptyState
                icon={Building2}
                title="No companies discovered yet"
                description="Start by searching for companies or uploading a CSV in Company Discovery."
                action={
                  <Link href="/discovery">
                    <Button>Discover Companies</Button>
                  </Link>
                }
              />
            ) : (
              <section className="grid gap-6 lg:grid-cols-2">
                <Card>
                  <CardHeader>
                    <CardTitle>Pipeline Funnel</CardTitle>
                    <CardDescription>Active company progression across stages</CardDescription>
                  </CardHeader>
                  <CardContent className="h-80">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={data.qualification_funnel} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                        <XAxis dataKey="stage" tick={{ fontSize: 13, fill: "#475569" }} axisLine={false} tickLine={false} />
                        <YAxis allowDecimals={false} tick={{ fontSize: 13, fill: "#475569" }} axisLine={false} tickLine={false} />
                        <Tooltip contentStyle={{ borderRadius: 8, borderColor: "#e2e8f0", fontSize: 13 }} />
                        <Bar dataKey="count" fill="#2f4bc4" radius={[4, 4, 0, 0]} maxBarSize={44} />
                      </BarChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <CardTitle>Discovery Activity</CardTitle>
                    <CardDescription>Companies discovered and qualified over time</CardDescription>
                  </CardHeader>
                  <CardContent className="h-80">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={data.lead_generation_over_time} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                        <XAxis dataKey="date" tick={{ fontSize: 13, fill: "#475569" }} axisLine={false} tickLine={false} />
                        <YAxis allowDecimals={false} tick={{ fontSize: 13, fill: "#475569" }} axisLine={false} tickLine={false} />
                        <Tooltip contentStyle={{ borderRadius: 8, borderColor: "#e2e8f0", fontSize: 13 }} />
                        <Line type="monotone" dataKey="discovered" stroke="#2f4bc4" strokeWidth={2} name="Discovered" dot={{ r: 3 }} />
                        <Line type="monotone" dataKey="qualified" stroke="#0f766e" strokeWidth={2} name="Qualified" dot={{ r: 3 }} />
                      </LineChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>
              </section>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
