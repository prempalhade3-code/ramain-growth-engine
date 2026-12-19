"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Compass, Download, ExternalLink, FileUp, Play, Plus, Search } from "lucide-react";
import { apiFetch, downloadCsv } from "@/lib/api";
import type { Company, PaginatedResponse } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select, Textarea } from "@/components/ui/input";

const INSURANCE_CATEGORIES: Array<[string, string]> = [
  ["pc_carrier", "P&C Insurance Carrier"],
  ["mga", "Managing General Agent (MGA)"],
  ["tpa", "Third-Party Administrator (TPA)"],
  ["insurance_brokerage", "Insurance Brokerage"],
  ["claims_management", "Claims Management"],
  ["other", "Other / Non-Target"],
];

const CATEGORY_LABEL_MAP: Record<string, string> = Object.fromEntries(INSURANCE_CATEGORIES);

const INDUSTRIES = [
  "Insurance",
  "Financial Services",
  "Pharma & Healthcare Operations",
  "Enterprise Operations",
  "Other",
];

type DiscoveryTab = "texas_tdi" | "wikidata" | "sec_edgar" | "url" | "csv" | "manual" | "apollo";

function relevanceTone(rel?: string): "success" | "warning" | "danger" | "outline" {
  if (rel === "relevant") return "success";
  if (rel === "not_relevant") return "danger";
  return "warning";
}

function relevanceLabel(rel?: string): string {
  if (rel === "relevant") return "Relevant";
  if (rel === "not_relevant") return "Not Relevant";
  return "Needs Review";
}

export default function DiscoveryPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [relevanceFilter, setRelevanceFilter] = useState("");
  const [incompleteOnly, setIncompleteOnly] = useState(false);
  const [activeTab, setActiveTab] = useState<DiscoveryTab>("texas_tdi");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Import defaults
  const [urlsText, setUrlsText] = useState("");
  const [importIndustry, setImportIndustry] = useState("Insurance");
  const [importCategory, setImportCategory] = useState("pc_carrier");
  const [importCountry, setImportCountry] = useState("United States");
  const [autoResearch, setAutoResearch] = useState(false);

  // Manual company
  const [manualName, setManualName] = useState("");
  const [manualWebsite, setManualWebsite] = useState("");
  const [manualSize, setManualSize] = useState("51-200");

  // External discovery (Texas TDI / Wikidata / SEC EDGAR / Apollo)
  const [searchKeywords, setSearchKeywords] = useState("");
  const [searchDomain, setSearchDomain] = useState("");
  const [searchEmployeeRange, setSearchEmployeeRange] = useState("");
  const [resolveWebsites, setResolveWebsites] = useState(true);
  const [searchPage, setSearchPage] = useState(1);
  const [searchPagination, setSearchPagination] = useState<{ total_entries?: number; total_pages?: number; page?: number } | null>(null);
  const [searchSource, setSearchSource] = useState<"texas_tdi" | "wikidata" | "sec_edgar" | "apollo">("texas_tdi");
  const [externalResults, setExternalResults] = useState<Array<Record<string, unknown>>>([]);
  const [selectedIndexes, setSelectedIndexes] = useState<number[]>([]);
  const [customWebsites, setCustomWebsites] = useState<Record<number, string>>({});
  const [page, setPage] = useState(1);

  const { data: companiesPage, isLoading } = useQuery({
    queryKey: ["companies", search, categoryFilter, relevanceFilter, incompleteOnly, page],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), page_size: "25" });
      if (search) params.set("search", search);
      if (categoryFilter) params.set("insurance_category", categoryFilter);
      if (relevanceFilter) params.set("relevance_classification", relevanceFilter);
      if (incompleteOnly) params.set("incomplete_only", "true");
      return apiFetch<PaginatedResponse<Company>>(`/companies?${params.toString()}`);
    },
  });

  const { data: history } = useQuery({
    queryKey: ["discovery-history"],
    queryFn: () => apiFetch<Array<{ source: string; count: number; last_discovered_at?: string }>>("/discovery/history"),
  });

  const buildImportPayload = (org: Record<string, unknown>, idx: number, src: string) => {
    const customSite = (customWebsites[idx] || "").trim();
    const rawSite = customSite || (org.website ? String(org.website).trim() : "");
    return {
      name: String(org.name || org.domain || ""),
      website: rawSite || undefined,
      industry: String(org.industry || importIndustry),
      sub_industry: org.sub_industry ? String(org.sub_industry) : undefined,
      insurance_category: org.insurance_category ? String(org.insurance_category) : importCategory,
      business_type: org.business_type ? String(org.business_type) : undefined,
      us_presence: org.us_presence ? String(org.us_presence) : undefined,
      relevance_classification: org.relevance_classification ? String(org.relevance_classification) : undefined,
      relevance_reason: org.relevance_reason ? String(org.relevance_reason) : undefined,
      discovery_evidence: org.discovery_evidence ? String(org.discovery_evidence) : undefined,
      scale_indicator: org.scale_indicator ? String(org.scale_indicator) : undefined,
      external_id: org.external_id ? String(org.external_id) : undefined,
      country: String(org.country || importCountry),
      location: org.location ? String(org.location) : undefined,
      description: org.description ? String(org.description) : undefined,
      employee_count: typeof org.employee_count === "number" ? org.employee_count : undefined,
      apollo_org_id: org.apollo_org_id ? String(org.apollo_org_id) : undefined,
      source_url: org.discovery_source_url ? String(org.discovery_source_url) : (org.filing_url ? String(org.filing_url) : undefined),
      discovery_source: src,
    };
  };

  const batchImportMutation = useMutation({
    mutationFn: () => {
      const lines = urlsText.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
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
          insurance_category: importCategory,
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
      qc.invalidateQueries({ queryKey: ["discovery-history"] });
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

  const externalImportOne = useMutation({
    mutationFn: ({ org, idx, src }: { org: Record<string, unknown>; idx: number; src: string }) => {
      const payload = buildImportPayload(org, idx, src);
      if (!payload.website && !(payload.external_id && payload.source_url)) {
        throw new Error("Company lacks both a verified website and a regulatory ID/source URL.");
      }
      return apiFetch<Company>("/companies", { method: "POST", body: JSON.stringify(payload) });
    },
    onSuccess: (comp, vars) => {
      setErrorMsg(null);
      setFeedback(`Imported ${comp.name} from ${vars.src.replace("_", " ").toUpperCase()}.`);
      setExternalResults((prev) => prev.map((r, i) => (i === vars.idx ? { ...r, already_imported: true } : r)));
      setSelectedIndexes((prev) => prev.filter((i) => i !== vars.idx));
      qc.invalidateQueries({ queryKey: ["companies"] });
      qc.invalidateQueries({ queryKey: ["discovery-history"] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const bulkImportMutation = useMutation({
    mutationFn: (src: string) => {
      const items = selectedIndexes
        .map((idx) => {
          const org = externalResults[idx];
          if (!org || org.already_imported) return null;
          return buildImportPayload(org, idx, src);
        })
        .filter((x): x is NonNullable<typeof x> => Boolean(x));
      if (items.length === 0) throw new Error("Select at least one company to import.");
      return apiFetch<{ imported_count: number; duplicate_count: number; error_count: number; errors: string[] }>(
        "/companies/bulk-import",
        {
          method: "POST",
          body: JSON.stringify({ items, trigger_research: autoResearch }),
        }
      );
    },
    onSuccess: (res) => {
      setErrorMsg(res.errors.length ? res.errors.join("; ") : null);
      setFeedback(`Bulk import complete: ${res.imported_count} imported, ${res.duplicate_count} duplicates merged/skipped.`);
      setExternalResults((prev) =>
        prev.map((r, i) => (selectedIndexes.includes(i) ? { ...r, already_imported: true } : r))
      );
      setSelectedIndexes([]);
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

  const externalSearchMutation = useMutation({
    mutationFn: ({ source, targetPage }: { source: "texas_tdi" | "wikidata" | "sec_edgar" | "apollo"; targetPage: number }) =>
      apiFetch<{
        source: string;
        results: Array<Record<string, unknown>>;
        pagination?: { total_entries?: number; total_pages?: number; page?: number };
        message: string;
      }>("/discovery/search", {
        method: "POST",
        body: JSON.stringify({
          source,
          industry: importIndustry,
          insurance_category: importCategory,
          country: importCountry,
          keywords: searchKeywords.split(",").map((k) => k.trim()).filter(Boolean),
          domain: searchDomain.trim() || undefined,
          employee_range: searchEmployeeRange || undefined,
          resolve_websites: source === "texas_tdi" ? resolveWebsites : false,
          page: targetPage,
          per_page: source === "wikidata" ? 25 : 15,
        }),
      }),
    onSuccess: (res, vars) => {
      setErrorMsg(null);
      setSearchSource(vars.source);
      setSearchPage(vars.targetPage);
      setExternalResults(res.results || []);
      setSearchPagination(res.pagination || null);
      setSelectedIndexes([]);
      setCustomWebsites({});
      setFeedback(res.message);
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const handleExportCsv = () => {
    const params = new URLSearchParams();
    if (search) params.set("search", search);
    if (categoryFilter) params.set("insurance_category", categoryFilter);
    if (relevanceFilter) params.set("relevance_classification", relevanceFilter);
    const qs = params.toString();
    downloadCsv(`/reports/export/companies.csv${qs ? `?${qs}` : ""}`, "ramain_discovered_companies.csv");
  };

  const isExternalTab = activeTab === "texas_tdi" || activeTab === "wikidata" || activeTab === "sec_edgar" || activeTab === "apollo";

  return (
    <AppShell
      title="Company Discovery"
      subtitle="Discover real US insurance companies across 5 target categories with source URLs, deduplication, and relevance classification"
      actions={
        <Button size="sm" variant="outline" onClick={handleExportCsv}>
          <Download className="h-3.5 w-3.5" />
          Export CSV
        </Button>
      }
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

        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>Discover &amp; Import US Insurance Companies</CardTitle>
                  <CardDescription>
                    Industry relevance is kept separate from buying intent. Duplicate domains, IDs, and legal names merge automatically.
                  </CardDescription>
                </div>
                <div className="flex flex-wrap gap-1">
                  {(
                    [
                      ["texas_tdi", "Texas TDI (Free)"],
                      ["wikidata", "Wikidata (Free)"],
                      ["sec_edgar", "SEC EDGAR (Free)"],
                      ["url", "Batch URLs"],
                      ["csv", "CSV Upload"],
                      ["manual", "Single Company"],
                      ["apollo", "Apollo API"],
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
              <div className="grid gap-3 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-xs font-medium">Target Insurance Category</label>
                  <Select value={importCategory} onChange={(e) => setImportCategory(e.target.value)}>
                    {INSURANCE_CATEGORIES.filter(([k]) => k !== "other").map(([key, label]) => (
                      <option key={key} value={key}>
                        {label}
                      </option>
                    ))}
                  </Select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium">Industry</label>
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

              {isExternalTab && (
                <div className="space-y-3">
                  <div className="grid gap-3 sm:grid-cols-3">
                    {(activeTab === "sec_edgar" || activeTab === "apollo") && (
                      <div className="sm:col-span-2">
                        <label className="mb-1 block text-xs font-medium">Keywords (optional, comma-separated)</label>
                        <Input value={searchKeywords} onChange={(e) => setSearchKeywords(e.target.value)} placeholder="casualty, underwriting, claims" />
                      </div>
                    )}
                    {activeTab === "apollo" && (
                      <div>
                        <label className="mb-1 block text-xs font-medium">Domain filter</label>
                        <Input placeholder="example.com" value={searchDomain} onChange={(e) => setSearchDomain(e.target.value)} />
                      </div>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    {activeTab === "apollo" && (
                      <Select className="w-40" value={searchEmployeeRange} onChange={(e) => setSearchEmployeeRange(e.target.value)}>
                        <option value="">Any size</option>
                        <option value="1,50">1–50</option>
                        <option value="51,200">51–200</option>
                        <option value="201,500">201–500</option>
                        <option value="501,1000">501–1,000</option>
                        <option value="1001,5000">1,001–5,000</option>
                        <option value="5001,100000">5,000+</option>
                      </Select>
                    )}
                    {activeTab === "texas_tdi" && (
                      <label className="flex items-center gap-2 text-xs text-muted-foreground">
                        <input
                          type="checkbox"
                          checked={resolveWebsites}
                          onChange={(e) => setResolveWebsites(e.target.checked)}
                        />
                        Verify official websites via Wikidata (CC0)
                      </label>
                    )}
                    <Button
                      onClick={() => externalSearchMutation.mutate({ source: activeTab, targetPage: 1 })}
                      disabled={externalSearchMutation.isPending}
                    >
                      <Search className="h-4 w-4" />
                      {externalSearchMutation.isPending
                        ? "Discovering..."
                        : activeTab === "texas_tdi"
                          ? "Search Texas TDI Registry"
                          : activeTab === "wikidata"
                            ? "Search Wikidata Open Data"
                            : activeTab === "sec_edgar"
                              ? "Search SEC 10-K Filers"
                              : "Search Apollo API"}
                    </Button>
                    {selectedIndexes.length > 0 && (
                      <Button
                        variant="outline"
                        onClick={() => bulkImportMutation.mutate(searchSource)}
                        disabled={bulkImportMutation.isPending}
                      >
                        Import Selected ({selectedIndexes.length})
                      </Button>
                    )}
                  </div>
                  {activeTab === "texas_tdi" && (
                    <p className="text-[11px] text-muted-foreground">
                      Official Texas Department of Insurance Socrata Open Data API (free, zero API key): P&amp;C policy counts (<code>pa9u-9s9w</code>), active carrier appointments for brokerages (<code>avjc-7u2m</code>), and licensed MGA/Adjuster entities (<code>3yqc-fcdt</code>).
                    </p>
                  )}
                  {activeTab === "wikidata" && (
                    <p className="text-[11px] text-muted-foreground">
                      CC0 structured public data (<code>query.wikidata.org</code>) returning US insurance entities with verified official websites (<code>P856</code>), headquarters, and employee counts.
                    </p>
                  )}
                  {activeTab === "sec_edgar" && (
                    <p className="text-[11px] text-muted-foreground">
                      Official free US SEC EDGAR 10-K filings API (filtered to US state locations). Regulatory IDs can be imported even if corporate websites are not listed in the filing.
                    </p>
                  )}
                  {externalResults.length > 0 && (
                    <div className="space-y-2 rounded-md border border-border p-3">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-medium">
                          {searchSource.replace("_", " ").toUpperCase()} Results ({externalResults.length}
                          {searchPagination?.total_entries ? ` of ${searchPagination.total_entries}` : ""})
                        </span>
                        <div className="flex items-center gap-2">
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={searchPage <= 1 || externalSearchMutation.isPending}
                            onClick={() => externalSearchMutation.mutate({ source: searchSource, targetPage: searchPage - 1 })}
                          >
                            Prev
                          </Button>
                          <span className="text-[11px] text-muted-foreground">Page {searchPage}</span>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={
                              externalSearchMutation.isPending ||
                              (searchPagination?.total_pages != null && searchPage >= searchPagination.total_pages)
                            }
                            onClick={() => externalSearchMutation.mutate({ source: searchSource, targetPage: searchPage + 1 })}
                          >
                            Next
                          </Button>
                        </div>
                      </div>
                      <div className="divide-y divide-border/70">
                        {externalResults.map((org, idx) => {
                          const cat = String(org.insurance_category || "");
                          const rel = String(org.relevance_classification || "needs_review");
                          const srcUrl = String(org.discovery_source_url || org.filing_url || "");
                          return (
                            <div key={idx} className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs">
                              <div className="flex items-start gap-2">
                                <input
                                  type="checkbox"
                                  className="mt-0.5"
                                  disabled={Boolean(org.already_imported)}
                                  checked={selectedIndexes.includes(idx)}
                                  onChange={(e) =>
                                    setSelectedIndexes((prev) =>
                                      e.target.checked ? [...prev, idx] : prev.filter((i) => i !== idx)
                                    )
                                  }
                                />
                                <div>
                                  <div className="flex flex-wrap items-center gap-1.5 font-medium">
                                    <span>{String(org.name)}</span>
                                    <Badge tone="outline">{CATEGORY_LABEL_MAP[cat] || cat || "Uncategorized"}</Badge>
                                    <Badge tone={relevanceTone(rel)}>{relevanceLabel(rel)}</Badge>
                                    {org.already_imported ? <Badge tone="outline">Duplicate</Badge> : null}
                                  </div>
                                  <div className="mt-0.5 text-[11px] text-muted-foreground">
                                    {org.location ? `${String(org.location)} · ` : ""}
                                    {org.scale_indicator ? `${String(org.scale_indicator)} · ` : ""}
                                    {org.external_id ? `${String(org.external_id)} · ` : ""}
                                    {org.website ? (
                                      <a href={String(org.website)} target="_blank" rel="noreferrer" className="text-primary underline">
                                        {String(org.website)}
                                      </a>
                                    ) : (
                                      <span className="text-amber-700">Website unverified</span>
                                    )}
                                    {srcUrl ? (
                                      <a href={srcUrl} target="_blank" rel="noreferrer" className="ml-2 text-primary underline">
                                        Source
                                      </a>
                                    ) : null}
                                  </div>
                                  {!org.website && !org.already_imported && (
                                    <Input
                                      className="mt-1 h-7 w-64 text-[11px]"
                                      placeholder="Optional verified URL (https://...)"
                                      value={customWebsites[idx] || ""}
                                      onChange={(e) =>
                                        setCustomWebsites((prev) => ({ ...prev, [idx]: e.target.value }))
                                      }
                                    />
                                  )}
                                </div>
                              </div>
                              <Button
                                size="sm"
                                variant={org.already_imported ? "secondary" : "outline"}
                                disabled={Boolean(org.already_imported) || externalImportOne.isPending}
                                onClick={() => externalImportOne.mutate({ org, idx, src: searchSource })}
                              >
                                {org.already_imported ? "Imported" : "Import"}
                              </Button>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              )}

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
                    <code>insurance_category</code>, <code>country</code>, <code>location</code>, <code>source_url</code>.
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
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Discovery History</CardTitle>
              <CardDescription>Companies grouped by discovery source</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {!history || history.length === 0 ? (
                <p className="text-xs text-muted-foreground">No imports recorded yet.</p>
              ) : (
                history.map((item) => (
                  <div key={item.source} className="flex items-center justify-between rounded-md border border-border px-3 py-2">
                    <div>
                      <div className="text-xs font-medium capitalize">{item.source.replace(/_/g, " ")}</div>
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

        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle>Discovered Companies ({companiesPage?.total ?? 0})</CardTitle>
                <CardDescription>Filter by insurance category, discovery relevance, or incomplete records</CardDescription>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  className="w-48"
                  placeholder="Search company name..."
                  value={search}
                  onChange={(e) => { setSearch(e.target.value); setPage(1); }}
                />
                <Select
                  className="w-52"
                  value={categoryFilter}
                  onChange={(e) => { setCategoryFilter(e.target.value); setPage(1); }}
                >
                  <option value="">All Insurance Categories</option>
                  {INSURANCE_CATEGORIES.map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </Select>
                <Select
                  className="w-40"
                  value={relevanceFilter}
                  onChange={(e) => { setRelevanceFilter(e.target.value); setPage(1); }}
                >
                  <option value="">All Relevance</option>
                  <option value="relevant">Relevant</option>
                  <option value="needs_review">Needs Review</option>
                  <option value="not_relevant">Not Relevant</option>
                </Select>
                <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <input
                    type="checkbox"
                    checked={incompleteOnly}
                    onChange={(e) => { setIncompleteOnly(e.target.checked); setPage(1); }}
                  />
                  Incomplete only
                </label>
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
                description="Run a free Texas TDI, Wikidata, or SEC EDGAR search above to discover real US insurance companies."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground">
                    <tr>
                      <th className="py-2.5 pr-4 font-medium">Company &amp; Website</th>
                      <th className="py-2.5 pr-4 font-medium">Category</th>
                      <th className="py-2.5 pr-4 font-medium">US Location</th>
                      <th className="py-2.5 pr-4 font-medium">Relevance</th>
                      <th className="py-2.5 pr-4 font-medium">Source &amp; Scale</th>
                      <th className="py-2.5 text-right font-medium">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/70">
                    {companiesPage.items.map((comp) => (
                      <tr key={comp.id} className="hover:bg-muted/30">
                        <td className="py-2.5 pr-4">
                          <div className="flex items-center gap-1.5">
                            <Link href={`/companies/${comp.id}`} className="font-medium text-foreground hover:text-primary">
                              {comp.name}
                            </Link>
                            {comp.is_incomplete && (
                              <span
                                className="inline-flex items-center gap-0.5 rounded bg-amber-50 px-1.5 py-0.5 text-[10px] text-amber-800"
                                title={`Missing: ${(comp.missing_fields || []).join(", ")}`}
                              >
                                <AlertCircle className="h-2.5 w-2.5" /> Incomplete
                              </span>
                            )}
                          </div>
                          <div className="flex items-center gap-1 text-[11px] text-muted-foreground">
                            {comp.website ? (
                              <>
                                <span>{comp.domain}</span>
                                <a href={comp.website} target="_blank" rel="noreferrer">
                                  <ExternalLink className="h-3 w-3" />
                                </a>
                              </>
                            ) : (
                              <span className="text-amber-700">Website unverified ({comp.external_id || "pending"})</span>
                            )}
                          </div>
                        </td>
                        <td className="py-2.5 pr-4">
                          <Badge tone="outline">
                            {CATEGORY_LABEL_MAP[comp.insurance_category || ""] || comp.insurance_category || comp.industry}
                          </Badge>
                        </td>
                        <td className="py-2.5 pr-4">
                          <div>{comp.location || comp.country}</div>
                          <div className="text-[10px] text-muted-foreground">{comp.us_presence || "unknown"}</div>
                        </td>
                        <td className="py-2.5 pr-4 max-w-[200px]">
                          <Badge tone={relevanceTone(comp.relevance_classification)}>
                            {relevanceLabel(comp.relevance_classification)}
                          </Badge>
                          {comp.relevance_reason && (
                            <div className="mt-0.5 line-clamp-2 text-[10px] text-muted-foreground">{comp.relevance_reason}</div>
                          )}
                        </td>
                        <td className="py-2.5 pr-4">
                          <div className="flex items-center gap-1.5">
                            <Badge tone="info">{comp.discovery_source.replace(/_/g, " ")}</Badge>
                            {comp.discovery_source_url && (
                              <a href={comp.discovery_source_url} target="_blank" rel="noreferrer" className="text-primary underline text-[11px]">
                                URL
                              </a>
                            )}
                          </div>
                          {comp.scale_indicator && (
                            <div className="mt-0.5 text-[10px] text-muted-foreground">{comp.scale_indicator}</div>
                          )}
                        </td>
                        <td className="py-2.5 text-right">
                          <div className="flex justify-end gap-1.5">
                            {comp.website && (
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => researchMutation.mutate(comp.id)}
                                disabled={researchMutation.isPending}
                              >
                                <Play className="h-3 w-3" />
                                Research
                              </Button>
                            )}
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
