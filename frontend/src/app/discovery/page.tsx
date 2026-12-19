"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Compass, ExternalLink, FileUp, Play, Plus, Search } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { Company, PaginatedResponse } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select, Textarea } from "@/components/ui/input";

const INDUSTRIES = [
  "Insurance",
  "Financial Services",
  "Pharma & Healthcare Operations",
  "Enterprise Operations",
  "Other",
];

export default function DiscoveryPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [industryFilter, setIndustryFilter] = useState("");
  const [activeTab, setActiveTab] = useState<"url" | "csv" | "manual" | "apollo">("url");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Batch URL import
  const [urlsText, setUrlsText] = useState("");
  const [importIndustry, setImportIndustry] = useState("Insurance");
  const [importCountry, setImportCountry] = useState("United States");
  const [autoResearch, setAutoResearch] = useState(true);

  // Manual company
  const [manualName, setManualName] = useState("");
  const [manualWebsite, setManualWebsite] = useState("");
  const [manualSize, setManualSize] = useState("51-200");

  // Apollo search
  const [apolloKeywords, setApolloKeywords] = useState("insurance,claims,underwriting");
  const [apolloResults, setApolloResults] = useState<Array<Record<string, unknown>>>([]);
  const [page, setPage] = useState(1);

  const { data: companiesPage, isLoading } = useQuery({
    queryKey: ["companies", search, industryFilter, page],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), page_size: "25" });
      if (search) params.set("search", search);
      if (industryFilter) params.set("industry", industryFilter);
      return apiFetch<PaginatedResponse<Company>>(`/companies?${params.toString()}`);
    },
  });

  const { data: history } = useQuery({
    queryKey: ["discovery-history"],
    queryFn: () => apiFetch<Array<{ source: string; count: number; last_discovered_at?: string }>>("/discovery/history"),
  });

  const batchImportMutation = useMutation({
    mutationFn: () => {
      const lines = urlsText
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter(Boolean);
      return apiFetch<{ imported_count: number; duplicate_count: number; error_count: number; errors: string[] }>(
        "/discovery/import-urls",
        {
          method: "POST",
          body: JSON.stringify({
            items: lines.map((url) => ({ url, industry: importIndustry, country: importCountry })),
            trigger_research: autoResearch,
          }),
        }
      );
    },
    onSuccess: (res) => {
      setErrorMsg(res.errors.length ? res.errors.join("; ") : null);
      setFeedback(`Imported ${res.imported_count} companies (${res.duplicate_count} duplicates skipped).`);
      setUrlsText("");
      qc.invalidateQueries({ queryKey: ["companies"] });
      qc.invalidateQueries({ queryKey: ["discovery-history"] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const csvUploadMutation = useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      return apiFetch<{ imported_count: number; duplicate_count: number; error_count: number }>(
        "/discovery/import-csv",
        { method: "POST", body: formData }
      );
    },
    onSuccess: (res) => {
      setErrorMsg(null);
      setFeedback(`CSV processed: ${res.imported_count} imported, ${res.duplicate_count} duplicates, ${res.error_count} errors.`);
      qc.invalidateQueries({ queryKey: ["companies"] });
      qc.invalidateQueries({ queryKey: ["discovery-history"] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const manualCreateMutation = useMutation({
    mutationFn: () =>
      apiFetch<Company>("/companies", {
        method: "POST",
        body: JSON.stringify({
          name: manualName,
          website: manualWebsite,
          industry: importIndustry,
          country: importCountry,
          size_band: manualSize,
          discovery_source: "manual",
        }),
      }),
    onSuccess: (comp) => {
      setErrorMsg(null);
      setFeedback(`Added ${comp.name} (${comp.domain}).`);
      setManualName("");
      setManualWebsite("");
      qc.invalidateQueries({ queryKey: ["companies"] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const researchMutation = useMutation({
    mutationFn: (companyId: string) => apiFetch(`/research/companies/${companyId}/run`, { method: "POST" }),
    onSuccess: () => {
      setFeedback("Public website research job queued.");
      qc.invalidateQueries({ queryKey: ["companies"] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const apolloImportMutation = useMutation({
    mutationFn: (org: Record<string, unknown>) =>
      apiFetch<Company>("/companies", {
        method: "POST",
        body: JSON.stringify({
          name: String(org.name || org.domain || ""),
          website: String(org.website || ""),
          industry: String(org.industry || importIndustry),
          country: String(org.country || importCountry),
          location: org.location ? String(org.location) : undefined,
          description: org.description ? String(org.description) : undefined,
          employee_count: typeof org.employee_count === "number" ? org.employee_count : undefined,
          apollo_org_id: org.apollo_org_id ? String(org.apollo_org_id) : undefined,
          discovery_source: "apollo",
        }),
      }),
    onSuccess: (comp) => {
      setErrorMsg(null);
      setFeedback(`Imported ${comp.name} (${comp.domain}) from Apollo.`);
      setApolloResults((prev) =>
        prev.map((r) => (r.domain === comp.domain ? { ...r, already_imported: true } : r))
      );
      qc.invalidateQueries({ queryKey: ["companies"] });
      qc.invalidateQueries({ queryKey: ["discovery-history"] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const deleteCompanyMutation = useMutation({
    mutationFn: (id: string) => apiFetch(`/companies/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setFeedback("Company removed from workspace.");
      qc.invalidateQueries({ queryKey: ["companies"] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const apolloSearchMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ results: Array<Record<string, unknown>>; message: string }>("/discovery/search", {
        method: "POST",
        body: JSON.stringify({
          source: "apollo",
          industry: importIndustry,
          country: importCountry,
          keywords: apolloKeywords.split(",").map((k) => k.trim()).filter(Boolean),
        }),
      }),
    onSuccess: (res) => {
      setErrorMsg(null);
      setApolloResults(res.results || []);
      setFeedback(res.message);
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  return (
    <AppShell
      title="Company Discovery"
      subtitle="Import company websites, upload CSVs, or query connected sources with automatic domain deduplication"
    >
      <div className="space-y-6">
        {feedback && (
          <div className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">
            {feedback}
          </div>
        )}
        {errorMsg && (
          <div className="rounded-md border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
            {errorMsg}
          </div>
        )}

        {/* Import / Discovery Workbench */}
        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>Discover & Import Prospects</CardTitle>
                  <CardDescription>Choose a discovery method; duplicate domains are skipped automatically.</CardDescription>
                </div>
                <div className="flex gap-1">
                  {(
                    [
                      ["url", "Batch URLs"],
                      ["csv", "CSV Upload"],
                      ["manual", "Single Company"],
                      ["apollo", "Apollo Search"],
                    ] as const
                  ).map(([key, label]) => (
                    <Button
                      key={key}
                      variant={activeTab === key ? "primary" : "outline"}
                      size="sm"
                      onClick={() => setActiveTab(key)}
                    >
                      {label}
                    </Button>
                  ))}
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium">Target Industry</label>
                  <Select value={importIndustry} onChange={(e) => setImportIndustry(e.target.value)}>
                    {INDUSTRIES.map((ind) => (
                      <option key={ind} value={ind}>
                        {ind}
                      </option>
                    ))}
                  </Select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Target Geography</label>
                  <Input value={importCountry} onChange={(e) => setImportCountry(e.target.value)} />
                </div>
              </div>

              {activeTab === "url" && (
                <div className="space-y-3">
                  <div>
                    <label className="mb-1 block text-xs font-medium">Company Website URLs (one per line)</label>
                    <Textarea
                      placeholder={"https://acmeinsurance.com\nhttps://pacificmga.com"}
                      value={urlsText}
                      onChange={(e) => setUrlsText(e.target.value)}
                    />
                  </div>
                  <label className="flex items-center gap-2 text-xs text-muted-foreground">
                    <input
                      type="checkbox"
                      checked={autoResearch}
                      onChange={(e) => setAutoResearch(e.target.checked)}
                    />
                    Automatically run public website research after import
                  </label>
                  <Button
                    onClick={() => batchImportMutation.mutate()}
                    disabled={!urlsText.trim() || batchImportMutation.isPending}
                  >
                    <Plus className="h-4 w-4" />
                    {batchImportMutation.isPending ? "Importing..." : "Import URLs"}
                  </Button>
                </div>
              )}

              {activeTab === "csv" && (
                <div className="space-y-3">
                  <p className="text-xs text-muted-foreground">
                    Upload a CSV with columns: <code>name</code>, <code>website</code> (or <code>domain</code>),{" "}
                    <code>industry</code>, <code>country</code>, <code>location</code>, <code>employee_count</code>.
                  </p>
                  <label className="flex cursor-pointer items-center justify-center gap-2 rounded-md border border-dashed border-border bg-muted/40 p-6 text-xs font-medium hover:bg-muted">
                    <FileUp className="h-4 w-4" />
                    <span>{csvUploadMutation.isPending ? "Uploading CSV..." : "Select .csv file to import"}</span>
                    <input
                      type="file"
                      accept=".csv"
                      className="hidden"
                      onChange={(e) => {
                        const file = e.target.files?.[0];
                        if (file) csvUploadMutation.mutate(file);
                      }}
                    />
                  </label>
                </div>
              )}

              {activeTab === "manual" && (
                <div className="grid gap-3 sm:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-xs font-medium">Company Name</label>
                    <Input placeholder="Acme MGA Group" value={manualName} onChange={(e) => setManualName(e.target.value)} />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Website URL</label>
                    <Input placeholder="https://acmemga.com" value={manualWebsite} onChange={(e) => setManualWebsite(e.target.value)} />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium">Company Size</label>
                    <Select value={manualSize} onChange={(e) => setManualSize(e.target.value)}>
                      <option value="1-50">1-50</option>
                      <option value="51-200">51-200</option>
                      <option value="201-500">201-500</option>
                      <option value="501-1000">501-1000</option>
                      <option value="1001+">1001+</option>
                    </Select>
                  </div>
                  <div className="sm:col-span-3">
                    <Button
                      onClick={() => manualCreateMutation.mutate()}
                      disabled={!manualName.trim() || !manualWebsite.trim() || manualCreateMutation.isPending}
                    >
                      <Plus className="h-4 w-4" />
                      Add Company
                    </Button>
                  </div>
                </div>
              )}

              {activeTab === "apollo" && (
                <div className="space-y-3">
                  <div>
                    <label className="mb-1 block text-xs font-medium">Keywords (comma-separated)</label>
                    <Input value={apolloKeywords} onChange={(e) => setApolloKeywords(e.target.value)} />
                  </div>
                  <Button onClick={() => apolloSearchMutation.mutate()} disabled={apolloSearchMutation.isPending}>
                    <Search className="h-4 w-4" />
                    {apolloSearchMutation.isPending ? "Querying Apollo..." : "Search via Apollo API"}
                  </Button>
                  {apolloResults.length > 0 && (
                    <div className="space-y-2 rounded-md border border-border p-3">
                      <p className="text-xs font-medium">Apollo Results ({apolloResults.length})</p>
                      {apolloResults.map((org, idx) => (
                        <div key={idx} className="flex items-center justify-between text-xs">
                          <span>
                            {String(org.name)} ({String(org.website)})
                          </span>
                          <Button
                            size="sm"
                            variant={org.already_imported ? "secondary" : "outline"}
                            disabled={Boolean(org.already_imported) || apolloImportMutation.isPending}
                            onClick={() => apolloImportMutation.mutate(org)}
                          >
                            {org.already_imported ? "Imported" : "Import"}
                          </Button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Discovery History</CardTitle>
              <CardDescription>Companies grouped by acquisition channel</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {!history || history.length === 0 ? (
                <p className="text-xs text-muted-foreground">No imports recorded yet.</p>
              ) : (
                history.map((item) => (
                  <div key={item.source} className="flex items-center justify-between rounded-md border border-border px-3 py-2">
                    <div>
                      <div className="text-xs font-medium capitalize">{item.source.replace("_", " ")}</div>
                      <div className="text-[11px] text-muted-foreground">
                        {item.last_discovered_at ? new Date(item.last_discovered_at).toLocaleDateString() : "—"}
                      </div>
                    </div>
                    <Badge tone="info">{item.count}</Badge>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>

        {/* Discovered Companies Table */}
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle>Discovered Companies ({companiesPage?.total ?? 0})</CardTitle>
                <CardDescription>Filter, inspect, and launch public operational research</CardDescription>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  className="w-56"
                  placeholder="Search name or domain..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
                <Select
                  className="w-48"
                  value={industryFilter}
                  onChange={(e) => setIndustryFilter(e.target.value)}
                >
                  <option value="">All Industries</option>
                  {INDUSTRIES.map((i) => (
                    <option key={i} value={i}>
                      {i}
                    </option>
                  ))}
                </Select>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <p className="text-xs text-muted-foreground">Loading companies...</p>
            ) : !companiesPage || companiesPage.items.length === 0 ? (
              <EmptyState
                icon={Compass}
                title="No companies found"
                description="Import company websites or upload a CSV above to begin building your prospect database."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground">
                    <tr>
                      <th className="py-2.5 pr-4 font-medium">Company</th>
                      <th className="py-2.5 pr-4 font-medium">Industry</th>
                      <th className="py-2.5 pr-4 font-medium">Country</th>
                      <th className="py-2.5 pr-4 font-medium">Source</th>
                      <th className="py-2.5 pr-4 font-medium">Research</th>
                      <th className="py-2.5 pr-4 font-medium">Score</th>
                      <th className="py-2.5 text-right font-medium">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/70">
                    {companiesPage.items.map((comp) => (
                      <tr key={comp.id} className="hover:bg-muted/30">
                        <td className="py-2.5 pr-4">
                          <Link href={`/companies/${comp.id}`} className="font-medium text-foreground hover:text-primary">
                            {comp.name}
                          </Link>
                          <div className="flex items-center gap-1 text-[11px] text-muted-foreground">
                            <span>{comp.domain}</span>
                            <a href={comp.website} target="_blank" rel="noreferrer">
                              <ExternalLink className="h-3 w-3" />
                            </a>
                          </div>
                        </td>
                        <td className="py-2.5 pr-4">{comp.industry}</td>
                        <td className="py-2.5 pr-4">{comp.country}</td>
                        <td className="py-2.5 pr-4">
                          <Badge tone="outline">{comp.discovery_source}</Badge>
                        </td>
                        <td className="py-2.5 pr-4">
                          <Badge
                            tone={
                              comp.research_status === "completed"
                                ? "success"
                                : comp.research_status === "failed"
                                  ? "danger"
                                  : "warning"
                            }
                          >
                            {comp.research_status}
                          </Badge>
                        </td>
                        <td className="py-2.5 pr-4 font-semibold">{comp.lead_score ?? 0}</td>
                        <td className="py-2.5 text-right">
                          <div className="flex justify-end gap-1.5">
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => researchMutation.mutate(comp.id)}
                              disabled={researchMutation.isPending}
                            >
                              <Play className="h-3 w-3" />
                              Research
                            </Button>
                            <Link href={`/companies/${comp.id}`}>
                              <Button size="sm" variant="secondary">
                                Inspect
                              </Button>
                            </Link>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => deleteCompanyMutation.mutate(comp.id)}
                              disabled={deleteCompanyMutation.isPending}
                            >
                              Delete
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <div className="mt-4 flex items-center justify-between text-xs text-muted-foreground">
                  <span>
                    Page {page} of {Math.max(1, Math.ceil((companiesPage.total || 0) / 25))}
                  </span>
                  <div className="flex gap-2">
                    <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                      Previous
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={page * 25 >= (companiesPage.total || 0)}
                      onClick={() => setPage((p) => p + 1)}
                    >
                      Next
                    </Button>
                  </div>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
