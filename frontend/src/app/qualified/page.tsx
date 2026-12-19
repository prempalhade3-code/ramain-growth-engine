"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Tabs } from "@/components/ui/tabs";
import { apiFetch } from "@/lib/api";

interface ProspectRow {
  id: string;
  name: string;
  domain: string;
  insurance_category: string | null;
  domain_verification_status: string;
  research_score: number | null;
  account_fit_score: number | null;
  buying_intent_score: number | null;
  research_completeness_pct: number;
  priority_tier: string;
  qualification_decision: string;
  qualification_reason: string | null;
  next_recommended_action: string | null;
}

const TIER_TONE: Record<string, "success" | "info" | "warning" | "default" | "danger"> = {
  tier_1: "success",
  tier_2: "info",
  tier_3: "warning",
  research_needed: "default",
  disqualified: "danger",
};

function tierLabel(tier: string): string {
  const map: Record<string, string> = {
    tier_1: "Tier 1",
    tier_2: "Tier 2",
    tier_3: "Tier 3",
    research_needed: "Research Needed",
    disqualified: "Disqualified",
  };
  return map[tier] || tier.replace(/_/g, " ");
}

function categoryLabel(cat: string | null): string {
  if (!cat) return "—";
  const map: Record<string, string> = {
    pc_carrier: "P&C Carrier",
    mga: "MGA",
    tpa: "TPA",
    insurance_brokerage: "Insurance Brokerage",
    claims_management: "Claims Management",
    other: "Other",
  };
  return map[cat] || cat.replace(/_/g, " ");
}

export default function QualifiedCompaniesPage() {
  const qc = useQueryClient();
  const [tierFilter, setTierFilter] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: prospects, isLoading } = useQuery({
    queryKey: ["qualified-prospects", tierFilter],
    queryFn: () =>
      apiFetch<ProspectRow[]>(
        tierFilter ? `/qualification/prospects?tier=${encodeURIComponent(tierFilter)}` : "/qualification/prospects"
      ),
  });

  const evalAllMut = useMutation({
    mutationFn: () =>
      apiFetch<{ evaluated: number; tier_counts: Record<string, number> }>("/qualification/evaluate-all", {
        method: "POST",
      }),
    onSuccess: (res) => {
      setErrorMsg(null);
      setStatusMsg(`Evaluated ${res.evaluated} companies successfully.`);
      qc.invalidateQueries({ queryKey: ["qualified-prospects"] });
    },
    onError: () => setErrorMsg("Unable to evaluate companies right now. Please try again."),
  });

  const evalOneMut = useMutation({
    mutationFn: (companyId: string) =>
      apiFetch(`/qualification/companies/${companyId}/evaluate`, { method: "POST" }),
    onSuccess: () => {
      setErrorMsg(null);
      setStatusMsg("Company qualification recalculated.");
      qc.invalidateQueries({ queryKey: ["qualified-prospects"] });
    },
    onError: () => setErrorMsg("Could not re-evaluate this company."),
  });

  return (
    <AppShell
      title="Qualified Companies"
      subtitle="Review company qualification scores separately from contact verification"
      actions={
        <Button size="sm" onClick={() => evalAllMut.mutate()} disabled={evalAllMut.isPending}>
          <RefreshCw className="h-4 w-4" />
          {evalAllMut.isPending ? "Evaluating..." : "Evaluate All Companies"}
        </Button>
      }
    >
      <div className="space-y-6">
        {statusMsg && <Banner tone="success" message={statusMsg} onDismiss={() => setStatusMsg(null)} />}
        {errorMsg && <Banner tone="error" message={errorMsg} onDismiss={() => setErrorMsg(null)} />}

        <Banner
          tone="info"
          message="Company qualification reflects observed operational research and account fit. It does not confirm that a decision-maker or email address has been verified."
        />

        <Tabs
          value={tierFilter}
          onChange={setTierFilter}
          tabs={[
            { value: "", label: "All Tiers" },
            { value: "tier_1", label: "Tier 1" },
            { value: "tier_2", label: "Tier 2" },
            { value: "tier_3", label: "Tier 3" },
            { value: "research_needed", label: "Research Needed" },
            { value: "disqualified", label: "Disqualified" },
          ]}
        />

        <Card>
          <CardHeader>
            <CardTitle>Qualification Overview ({prospects?.length ?? 0})</CardTitle>
            <CardDescription>
              Scores explain why each company is prioritized and what evidence is still needed.
            </CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            {isLoading ? (
              <p className="p-6 text-sm text-muted-foreground">Loading qualification records...</p>
            ) : !prospects || prospects.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  icon={CheckCircle2}
                  title="No qualified companies found"
                  description="Discover and research companies, then run Evaluate All Companies to review fit scores."
                  action={
                    <Link href="/discovery">
                      <Button variant="outline">Discover Companies</Button>
                    </Link>
                  }
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="border-b border-border bg-muted/40">
                    <tr>
                      <th className="px-6 py-3.5">Company</th>
                      <th className="px-4 py-3.5">Category</th>
                      <th className="px-4 py-3.5">Tier</th>
                      <th className="px-4 py-3.5">Account Fit</th>
                      <th className="px-4 py-3.5">Research Fit</th>
                      <th className="px-4 py-3.5">Completeness</th>
                      <th className="px-4 py-3.5">Rationale</th>
                      <th className="px-6 py-3.5 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {prospects.map((p) => (
                      <tr key={p.id} className="hover:bg-muted/30">
                        <td className="px-6 py-4 align-top">
                          <Link href={`/companies/${p.id}`} className="font-medium text-foreground hover:text-primary">
                            {p.name}
                          </Link>
                          <div className="mt-0.5 text-[13px] text-muted-foreground">{p.domain}</div>
                        </td>
                        <td className="px-4 py-4 align-top text-muted-foreground">
                          {categoryLabel(p.insurance_category)}
                        </td>
                        <td className="px-4 py-4 align-top">
                          <Badge tone={TIER_TONE[p.priority_tier] || "default"}>
                            {tierLabel(p.priority_tier)}
                          </Badge>
                        </td>
                        <td className="px-4 py-4 align-top font-medium text-foreground">
                          {p.account_fit_score ?? "—"}
                        </td>
                        <td className="px-4 py-4 align-top text-muted-foreground">
                          {p.research_score ?? "—"}
                        </td>
                        <td className="px-4 py-4 align-top text-muted-foreground">
                          {p.research_completeness_pct}%
                        </td>
                        <td className="min-w-[260px] max-w-[560px] px-4 py-4 align-top text-[13px] text-muted-foreground">
                          <p className="line-clamp-2">{p.qualification_reason || "Pending evaluation."}</p>
                          {p.next_recommended_action && (
                            <p className="mt-1 text-foreground/80">Next: {p.next_recommended_action}</p>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-6 py-4 align-top text-right">
                          <div className="flex justify-end gap-2">
                            <Button
                              size="sm"
                              variant="outline"
                              className="whitespace-nowrap"
                              disabled={evalOneMut.isPending}
                              onClick={() => evalOneMut.mutate(p.id)}
                            >
                              Re-evaluate
                            </Button>
                            <Link href={`/companies/${p.id}`}>
                              <Button size="sm" variant="ghost" className="whitespace-nowrap">
                                View Details
                              </Button>
                            </Link>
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
    </AppShell>
  );
}
