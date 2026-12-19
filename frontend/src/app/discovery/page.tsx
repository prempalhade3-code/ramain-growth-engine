"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Compass, Download, ExternalLink, FileUp, Play, Plus, Search } from "lucide-react";
import { apiFetch, downloadCsv } from "@/lib/api";
import type { Company, PaginatedResponse } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Tabs } from "@/components/ui/tabs";

const INSURANCE_CATEGORIES: Array<[string, string]> = [
  ["pc_carrier", "P&C Insurance Carrier"],
  ["mga", "Managing General Agent (MGA)"],
  ["tpa", "Third-Party Administrator (TPA)"],
  ["insurance_brokerage", "Insurance Brokerage"],
  ["claims_management", "Claims Management"],
  ["other", "Other"],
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

function formatSourceLabel(src: string): string {
  const map: Record<string, string> = {
    texas_tdi: "Texas TDI",
    sec_edgar: "SEC EDGAR",
    wikidata: "Wikidata",
    apollo: "Apollo",
    clay: "Clay",
    csv_import: "CSV Import",
    url_import: "URL Import",
    manual: "Manual",
  };
  return map[src] || src.replace(/_/g, " ");
}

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

  const [urlsText, setUrlsText] = useState("");
  const [importIndustry, setImportIndustry] = useState("Insurance");
  const [importCategory, setImportCategory] = useState("pc_carrier");
  const [importCountry, setImportCountry] = useState("United States");
  const [autoResearch] = useState(false);

  const [manualName, setManualName] = useState("");
  const [manualWebsite, setManualWebsite] = useState("");
  const [manualSize, setManualSize] = useState("51-200");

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
      source_url: org.discovery_source_url ? String(org.discovery_source_url) : org.filing_url ? String(org.filing_url) : undefined,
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
    onError: () => setErrorMsg("Unable to process CSV file. Check the required columns and try again."),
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
      setFeedback(`Added ${comp.name}.`);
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
      setFeedback("Company research queued.");
      qc.invalidateQueries({ queryKey: ["companies"] });
    },
    onError: () => setErrorMsg("Could not queue research for this company."),
  });

  const externalImportOne = useMutation({
    mutationFn: ({ org, idx, src }: { org: Record<string, unknown>; idx: number; src: string }) => {
      const payload = buildImportPayload(org, idx, src);
      if (!payload.website && !(payload.external_id && payload.source_url)) {
        throw new Error("Add a verified website URL or select a record with a regulatory source URL.");
      }
      return apiFetch<Company>("/companies", { method: "POST", body: JSON.stringify(payload) });
    },
    onSuccess: (comp, vars) => {
      setErrorMsg(null);
      setFeedback(`Imported ${comp.name}.`);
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
        { method: "POST", body: JSON.stringify({ items, trigger_research: autoResearch }) }
      );
    },
    onSuccess: (res) => {
      setErrorMsg(res.errors.length ? res.errors.join("; ") : null);
      setFeedback(`Imported ${res.imported_count} companies (${res.duplicate_count} duplicates skipped).`);
      setExternalResults((prev) => prev.map((r, i) => (selectedIndexes.includes(i) ? { ...r, already_imported: true } : r)));
      setSelectedIndexes([]);
      qc.invalidateQueries({ queryKey: ["companies"] });
      qc.invalidateQueries({ queryKey: ["discovery-history"] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const deleteCompanyMutation = useMutation({
    mutationFn: (id: string) => apiFetch(`/companies/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setFeedback("Company removed.");
      qc.invalidateQueries({ queryKey: ["companies"] });
    },
    onError: () => setErrorMsg("Could not remove company."),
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
    onError: (err: Error) => setErrorMsg(err.message || "Search source is currently unavailable."),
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
      subtitle="Search public registries, import websites or CSV lists, and review discovered companies"
      actions={
        <Button size="sm" variant="outline" onClick={handleExportCsv}>
          <Download className="h-4 w-4" />
          Export CSV
        </Button>
      }
    >
      <div className="space-y-8">
        {feedback && <Banner tone="success" message={feedback} onDismiss={() => setFeedback(null)} />}
        {errorMsg && <Banner tone="error" message={errorMsg} onDismiss={() => setErrorMsg(null)} />}

        {/* Discovery Controls Card */}
        <Card>
          <CardHeader>
            <CardTitle>Find or Import Companies</CardTitle>
            <CardDescription>Choose a source, set your criteria, and import selected companies into your workspace.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-6">
            <Tabs
              value={activeTab}
              onChange={(val) => setActiveTab(val)}
              tabs={[
                { value: "texas_tdi", label: "Texas TDI" },
                { value: "wikidata", label: "Wikidata" },
                { value: "sec_edgar", label: "SEC EDGAR" },
                { value: "apollo", label: "Apollo" },
                { value: "url", label: "Batch URLs" },
                { value: "csv", label: "CSV Upload" },
                { value: "manual", label: "Single Company" },
              ]}
            />

            {/* Shared Criteria */}
            <div className="grid gap-4 sm:grid-cols-3">
              <div className="space-y-1.5">
                <label htmlFor="disc-category" className="block text-sm font-medium text-foreground">
                  Insurance category
                </label>
                <Select id="disc-category" value={importCategory} onChange={(e) => setImportCategory(e.target.value)}>
                  {INSURANCE_CATEGORIES.filter(([k]) => k !== "other").map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </Select>
              </div>
              <div className="space-y-1.5">
                <label htmlFor="disc-industry" className="block text-sm font-medium text-foreground">
                  Industry
                </label>
                <Select id="disc-industry" value={importIndustry} onChange={(e) => setImportIndustry(e.target.value)}>
                  {INDUSTRIES.map((ind) => (
                    <option key={ind} value={ind}>
                      {ind}
                    </option>
                  ))}
                </Select>
              </div>
              <div className="space-y-1.5">
                <label htmlFor="disc-country" className="block text-sm font-medium text-foreground">
                  Geography
                </label>
                <Input id="disc-country" value={importCountry} onChange={(e) => setImportCountry(e.target.value)} />
              </div>
            </div>

            {isExternalTab && (
              <div className="space-y-5">
                {(activeTab === "sec_edgar" || activeTab === "apollo") && (
                  <div className="grid gap-4 sm:grid-cols-3">
                    <div className="space-y-1.5 sm:col-span-2">
                      <label htmlFor="disc-keywords" className="block text-sm font-medium text-foreground">
                        Keywords (optional)
                      </label>
                      <Input
                        id="disc-keywords"
                        value={searchKeywords}
                        onChange={(e) => setSearchKeywords(e.target.value)}
                        placeholder="e.g. casualty, underwriting, claims"
                      />
                    </div>
                    {activeTab === "apollo" && (
                      <div className="space-y-1.5">
                        <label htmlFor="disc-domain" className="block text-sm font-medium text-foreground">
                          Domain filter (optional)
                        </label>
                        <Input
                          id="disc-domain"
                          placeholder="example.com"
                          value={searchDomain}
                          onChange={(e) => setSearchDomain(e.target.value)}
                        />
                      </div>
                    )}
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-4">
                  {activeTab === "apollo" && (
                    <Select className="w-44" value={searchEmployeeRange} onChange={(e) => setSearchEmployeeRange(e.target.value)}>
                      <option value="">Any company size</option>
                      <option value="1,50">1–50 employees</option>
                      <option value="51,200">51–200 employees</option>
                      <option value="201,500">201–500 employees</option>
                      <option value="501,1000">501–1,000 employees</option>
                      <option value="1001,5000">1,001–5,000 employees</option>
                      <option value="5001,100000">5,000+ employees</option>
                    </Select>
                  )}
                  {activeTab === "texas_tdi" && (
                    <label className="flex items-center gap-2 text-sm text-muted-foreground">
                      <input
                        type="checkbox"
                        checked={resolveWebsites}
                        onChange={(e) => setResolveWebsites(e.target.checked)}
                      />
                      Look up official websites via Wikidata
                    </label>
                  )}
                  <Button
                    onClick={() => externalSearchMutation.mutate({ source: activeTab, targetPage: 1 })}
                    disabled={externalSearchMutation.isPending}
                  >
                    <Search className="h-4 w-4" />
                    {externalSearchMutation.isPending ? "Searching..." : "Discover Companies"}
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

                {activeTab === "apollo" && (
                  <p className="text-[13px] text-muted-foreground">
                    Apollo availability depends on your plan permissions. Credit-consuming enrichment never runs during search.
                  </p>
                )}

                {externalResults.length > 0 && (
                  <div className="space-y-4 rounded-lg border border-border bg-muted/20 p-5">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <span className="text-sm font-semibold text-foreground">
                        Search results ({externalResults.length}
                        {searchPagination?.total_entries ? ` of ${searchPagination.total_entries}` : ""})
                      </span>
                      <div className="flex items-center gap-2.5 text-sm">
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={searchPage <= 1 || externalSearchMutation.isPending}
                          onClick={() => externalSearchMutation.mutate({ source: searchSource, targetPage: searchPage - 1 })}
                        >
                          Previous
                        </Button>
                        <span className="text-muted-foreground">Page {searchPage}</span>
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
                    <div className="divide-y divide-border rounded-md border border-border bg-card">
                      {externalResults.map((org, idx) => {
                        const cat = String(org.insurance_category || "");
                        const rel = String(org.relevance_classification || "needs_review");
                        const srcUrl = String(org.discovery_source_url || org.filing_url || "");
                        return (
                          <div key={idx} className="flex flex-wrap items-center justify-between gap-4 p-4">
                            <div className="flex items-start gap-3">
                              <input
                                type="checkbox"
                                className="mt-1"
                                disabled={Boolean(org.already_imported)}
                                checked={selectedIndexes.includes(idx)}
                                onChange={(e) =>
                                  setSelectedIndexes((prev) =>
                                    e.target.checked ? [...prev, idx] : prev.filter((i) => i !== idx)
                                  )
                                }
                              />
                              <div className="space-y-1">
                                <div className="flex flex-wrap items-center gap-2">
                                  <span className="text-sm font-semibold text-foreground">{String(org.name)}</span>
                                  <Badge tone="outline">{CATEGORY_LABEL_MAP[cat] || cat || "Uncategorized"}</Badge>
                                  <Badge tone={relevanceTone(rel)}>{relevanceLabel(rel)}</Badge>
                                  {org.already_imported ? <Badge tone="default">Imported</Badge> : null}
                                </div>
                                <div className="text-[13px] text-muted-foreground">
                                  {org.location ? `${String(org.location)} · ` : ""}
                                  {org.website ? (
                                    <a href={String(org.website)} target="_blank" rel="noreferrer" className="text-primary hover:underline">
                                      {String(org.website)}
                                    </a>
                                  ) : (
                                    <span>Website not yet verified</span>
                                  )}
                                  {srcUrl && (
                                    <a href={srcUrl} target="_blank" rel="noreferrer" className="ml-3 text-primary hover:underline">
                                      Source
                                    </a>
                                  )}
                                </div>
                                {!org.website && !org.already_imported && (
                                  <Input
                                    className="mt-2 h-9 w-72"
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
              <div className="space-y-4">
                <div className="space-y-2">
                  <label htmlFor="batch-urls" className="block text-sm font-medium text-foreground">
                    Company website URLs (one per line)
                  </label>
                  <Textarea
                    id="batch-urls"
                    className="min-h-[140px]"
                    placeholder={"https://company-one.com\nhttps://company-two.com"}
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
              <div className="space-y-4">
                <p className="text-sm text-muted-foreground">
                  Upload a CSV containing columns such as <code className="text-foreground">name</code>,{" "}
                  <code className="text-foreground">website</code>,{" "}
                  <code className="text-foreground">insurance_category</code>, and{" "}
                  <code className="text-foreground">country</code>.
                </p>
                <label className="flex cursor-pointer items-center justify-center gap-2.5 rounded-lg border border-dashed border-border bg-muted/30 p-8 text-sm font-medium text-foreground transition-colors hover:bg-muted/60">
                  <FileUp className="h-5 w-5 text-muted-foreground" />
                  <span>{csvUploadMutation.isPending ? "Uploading CSV..." : "Choose CSV file to upload"}</span>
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
              <div className="grid gap-4 sm:grid-cols-3">
                <div className="space-y-2">
                  <label htmlFor="manual-name" className="block text-sm font-medium text-foreground">
                    Company name
                  </label>
                  <Input
                    id="manual-name"
                    placeholder="Enter company name"
                    value={manualName}
                    onChange={(e) => setManualName(e.target.value)}
                  />
                </div>
                <div className="space-y-2">
                  <label htmlFor="manual-site" className="block text-sm font-medium text-foreground">
                    Website URL
                  </label>
                  <Input
                    id="manual-site"
                    placeholder="https://example.com"
                    value={manualWebsite}
                    onChange={(e) => setManualWebsite(e.target.value)}
                  />
                </div>
                <div className="space-y-2">
                  <label htmlFor="manual-size" className="block text-sm font-medium text-foreground">
                    Company size
                  </label>
                  <Select id="manual-size" value={manualSize} onChange={(e) => setManualSize(e.target.value)}>
                    <option value="1-50">1–50</option>
                    <option value="51-200">51–200</option>
                    <option value="201-500">201–500</option>
                    <option value="501-1000">501–1,000</option>
                    <option value="1001+">1,001+</option>
                  </Select>
                </div>
                <div className="sm:col-span-3 pt-1">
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

        {/* Source Summary Strip */}
        {history && history.length > 0 && (
          <div className="flex flex-wrap gap-3">
            {history.map((item) => (
              <div
                key={item.source}
                className="flex items-center gap-2.5 rounded-md border border-border bg-card px-4 py-2 text-sm"
              >
                <span className="text-muted-foreground">{formatSourceLabel(item.source)}</span>
                <span className="font-semibold text-foreground">{item.count}</span>
              </div>
            ))}
          </div>
        )}

        {/* Discovered Companies Table */}
        <Card>
          <CardHeader>
            <div className="space-y-4">
              <div>
                <CardTitle>Discovered Companies ({companiesPage?.total ?? 0})</CardTitle>
                <CardDescription>Filter by category, relevance, or incomplete records.</CardDescription>
              </div>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 lg:items-center">
                <Input
                  placeholder="Search company name"
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                />
                <Select
                  value={categoryFilter}
                  onChange={(e) => {
                    setCategoryFilter(e.target.value);
                    setPage(1);
                  }}
                >
                  <option value="">All categories</option>
                  {INSURANCE_CATEGORIES.map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </Select>
                <Select
                  value={relevanceFilter}
                  onChange={(e) => {
                    setRelevanceFilter(e.target.value);
                    setPage(1);
                  }}
                >
                  <option value="">All relevance</option>
                  <option value="relevant">Relevant</option>
                  <option value="needs_review">Needs Review</option>
                  <option value="not_relevant">Not Relevant</option>
                </Select>
                <label className="flex items-center gap-2 text-sm text-muted-foreground">
                  <input
                    type="checkbox"
                    checked={incompleteOnly}
                    onChange={(e) => {
                      setIncompleteOnly(e.target.checked);
                      setPage(1);
                    }}
                  />
                  Incomplete records only
                </label>
              </div>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {isLoading ? (
              <p className="p-6 text-sm text-muted-foreground">Loading companies...</p>
            ) : !companiesPage || companiesPage.items.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  icon={Compass}
                  title="No companies found"
                  description="No companies found. Try changing your search criteria."
                />
              </div>
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full text-left">
                    <thead className="border-b border-border bg-muted/40">
                      <tr>
                        <th className="px-6 py-3.5">Company</th>
                        <th className="px-4 py-3.5">Website</th>
                        <th className="px-4 py-3.5">Industry</th>
                        <th className="px-4 py-3.5">Location</th>
                        <th className="px-4 py-3.5">Source</th>
                        <th className="px-4 py-3.5">Status</th>
                        <th className="px-6 py-3.5 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {companiesPage.items.map((comp) => (
                        <tr key={comp.id} className="hover:bg-muted/30">
                          <td className="px-6 py-4">
                            <Link href={`/companies/${comp.id}`} className="font-medium text-foreground hover:text-primary">
                              {comp.name}
                            </Link>
                          </td>
                          <td className="px-4 py-4 text-muted-foreground">
                            {comp.website ? (
                              <a
                                href={comp.website}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 text-primary hover:underline"
                              >
                                {comp.domain}
                                <ExternalLink className="h-3.5 w-3.5" />
                              </a>
                            ) : (
                              <span>Unverified</span>
                            )}
                          </td>
                          <td className="px-4 py-4 text-muted-foreground">
                            {CATEGORY_LABEL_MAP[comp.insurance_category || ""] || comp.industry}
                          </td>
                          <td className="px-4 py-4 text-muted-foreground">{comp.location || comp.country}</td>
                          <td className="px-4 py-4">
                            <Badge tone="outline">
                              <span>{formatSourceLabel(comp.discovery_source)}</span>
                            </Badge>
                          </td>
                          <td className="px-4 py-4">
                            <Badge tone={relevanceTone(comp.relevance_classification)}>
                              {relevanceLabel(comp.relevance_classification)}
                            </Badge>
                          </td>
                          <td className="px-6 py-4 text-right">
                            <div className="flex justify-end gap-2">
                              {comp.website && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() => researchMutation.mutate(comp.id)}
                                  disabled={researchMutation.isPending}
                                >
                                  <Play className="h-3.5 w-3.5" />
                                  Research
                                </Button>
                              )}
                              <Link href={`/companies/${comp.id}`}>
                                <Button size="sm" variant="secondary">
                                  View Details
                                </Button>
                              </Link>
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => {
                                  if (window.confirm(`Remove "${comp.name}" from workspace?`)) {
                                    deleteCompanyMutation.mutate(comp.id);
                                  }
                                }}
                                disabled={deleteCompanyMutation.isPending}
                              >
                                Remove
                              </Button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="flex items-center justify-between border-t border-border px-6 py-4 text-sm text-muted-foreground">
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
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
