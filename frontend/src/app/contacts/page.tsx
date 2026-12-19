"use client";

import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp, Plus, Search, Trash2, Users } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { Company, Contact, PaginatedResponse } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select } from "@/components/ui/input";

export default function ContactsPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [companyId, setCompanyId] = useState("");
  const [fullName, setFullName] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [email, setEmail] = useState("");
  const [workflow, setWorkflow] = useState("");
  const [profileUrl, setProfileUrl] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const [selectedApolloIds, setSelectedApolloIds] = useState<string[]>([]);

  const { data: contactsPage, isLoading } = useQuery({
    queryKey: ["contacts", search],
    queryFn: () => {
      const p = new URLSearchParams({ page_size: "50" });
      if (search) p.set("search", search);
      return apiFetch<PaginatedResponse<Contact>>(`/contacts?${p.toString()}`);
    },
  });

  const { data: companiesPage } = useQuery({
    queryKey: ["companies-select"],
    queryFn: () => apiFetch<PaginatedResponse<Company>>("/companies?page_size=100"),
  });

  const { data: recommendedTitles } = useQuery({
    queryKey: ["recommended-titles", companyId],
    enabled: Boolean(companyId),
    queryFn: () => apiFetch<string[]>(`/contacts/recommend-titles/${companyId}`),
  });

  const createContact = useMutation({
    mutationFn: () =>
      apiFetch<Contact>("/contacts", {
        method: "POST",
        body: JSON.stringify({
          company_id: companyId,
          full_name: fullName,
          job_title: jobTitle,
          email: email || undefined,
          public_profile_url: profileUrl || undefined,
          associated_workflow: workflow || undefined,
          data_source: "manual",
          verification_status: email ? "user_verified" : "unverified",
        }),
      }),
    onSuccess: (c) => {
      setErrMsg(null);
      setStatusMsg(`Added decision-maker ${c.full_name} (${c.job_title}).`);
      setFullName("");
      setJobTitle("");
      setEmail("");
      setProfileUrl("");
      qc.invalidateQueries({ queryKey: ["contacts"] });
    },
    onError: (err: Error) => setErrMsg(err.message),
  });

  const apolloSearch = useMutation({
    mutationFn: () =>
      apiFetch<{ message: string; contacts_saved: number }>("/integrations/apollo/people-search", {
        method: "POST",
        body: JSON.stringify({
          company_id: companyId,
          titles: recommendedTitles || [],
        }),
      }),
    onSuccess: (res) => {
      setErrMsg(null);
      setStatusMsg(`${res.message} (${res.contacts_saved} saved)`);
      qc.invalidateQueries({ queryKey: ["contacts"] });
    },
    onError: (err: Error) => setErrMsg(err.message),
  });

  const csvUpload = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      return apiFetch<{ imported_count: number; error_count: number }>("/contacts/import-csv", {
        method: "POST",
        body: fd,
      });
    },
    onSuccess: (res) => {
      setErrMsg(null);
      setStatusMsg(`Imported ${res.imported_count} contacts (${res.error_count} errors).`);
      qc.invalidateQueries({ queryKey: ["contacts"] });
    },
    onError: (err: Error) => setErrMsg(err.message),
  });

  const updateVerification = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      apiFetch(`/contacts/${id}`, { method: "PATCH", body: JSON.stringify({ verification_status: status }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["contacts"] }),
    onError: (err: Error) => setErrMsg(err.message),
  });

  const deleteContact = useMutation({
    mutationFn: (id: string) => apiFetch(`/contacts/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["contacts"] }),
    onError: (err: Error) => setErrMsg(err.message),
  });

  const revealApolloContacts = useMutation({
    mutationFn: () =>
      apiFetch<{ message: string; revealed_count: number; credits_consumed: number }>(
        "/integrations/apollo/reveal-contacts",
        {
          method: "POST",
          body: JSON.stringify({
            contact_ids: selectedApolloIds,
            confirm_credit_spend: true,
          }),
        }
      ),
    onSuccess: (res) => {
      setErrMsg(null);
      setStatusMsg(`${res.message} (Credits used: ${res.credits_consumed})`);
      setSelectedApolloIds([]);
      qc.invalidateQueries({ queryKey: ["contacts"] });
    },
    onError: (err: Error) => setErrMsg(err.message),
  });

  return (
    <AppShell
      title="Decision-Makers & Contacts"
      subtitle="Workflow-aligned buyers with explicit source provenance and verification status"
      actions={
        <Input
          className="w-56"
          placeholder="Search contacts or titles..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      }
    >
      <div className="space-y-6">
        {statusMsg && (
          <div className="rounded-md border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">
            {statusMsg}
          </div>
        )}
        {errMsg && (
          <div className="rounded-md border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
            {errMsg}
          </div>
        )}

        <Card>
          <CardHeader>
            <CardTitle>Add or Discover Decision-Maker</CardTitle>
            <CardDescription>
              Select a company to view recommended buyer titles for its detected operational workflows
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-3 md:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs font-medium">Company</label>
                <Select value={companyId} onChange={(e) => setCompanyId(e.target.value)}>
                  <option value="">Select company...</option>
                  {companiesPage?.items.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({c.domain})
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Full Name</label>
                <Input placeholder="Jordan Ellis" value={fullName} onChange={(e) => setFullName(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Job Title</label>
                <Input placeholder="VP of Insurance Operations" value={jobTitle} onChange={(e) => setJobTitle(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Business Email (optional)</label>
                <Input placeholder="jordan@company.com" value={email} onChange={(e) => setEmail(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Associated Workflow</label>
                <Input placeholder="Broker-carrier portal transfer" value={workflow} onChange={(e) => setWorkflow(e.target.value)} />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Public Profile URL</label>
                <Input placeholder="https://company.com/leadership" value={profileUrl} onChange={(e) => setProfileUrl(e.target.value)} />
              </div>
            </div>

            {recommendedTitles && recommendedTitles.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <span className="font-medium text-muted-foreground">Recommended titles:</span>
                {recommendedTitles.map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setJobTitle(t)}
                    className="rounded-md border border-border bg-secondary px-2 py-0.5 text-[11px] hover:bg-accent"
                  >
                    {t}
                  </button>
                ))}
              </div>
            )}

            <div className="flex flex-wrap gap-2">
              <Button
                onClick={() => createContact.mutate()}
                disabled={!companyId || !fullName.trim() || !jobTitle.trim() || createContact.isPending}
              >
                <Plus className="h-4 w-4" />
                Save Contact
              </Button>
              <Button
                variant="outline"
                onClick={() => apolloSearch.mutate()}
                disabled={!companyId || apolloSearch.isPending}
              >
                <Search className="h-4 w-4" />
                Search Apollo Decision-Makers
              </Button>
              <label className="inline-flex h-9 cursor-pointer items-center gap-2 rounded-md border border-border bg-card px-4 text-sm font-medium hover:bg-accent">
                <FileUp className="h-4 w-4" />
                Import Contacts CSV
                <input
                  type="file"
                  accept=".csv"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) csvUpload.mutate(file);
                  }}
                />
              </label>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle>Stored Contacts ({contactsPage?.total ?? 0})</CardTitle>
              {selectedApolloIds.length > 0 && (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={revealApolloContacts.isPending}
                  onClick={() => {
                    if (
                      window.confirm(
                        `Reveal ${selectedApolloIds.length} Apollo contact(s)? This consumes Apollo enrichment credits.`
                      )
                    ) {
                      revealApolloContacts.mutate();
                    }
                  }}
                >
                  Reveal Selected Emails ({selectedApolloIds.length})
                </Button>
              )}
            </div>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <p className="text-xs text-muted-foreground">Loading contacts...</p>
            ) : !contactsPage || contactsPage.items.length === 0 ? (
              <EmptyState
                icon={Users}
                title="No contacts stored yet"
                description="Add decision-makers manually, extract them from public leadership pages, or query Apollo."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground">
                    <tr>
                      <th className="py-2 pr-2 font-medium"></th>
                      <th className="py-2 pr-4 font-medium">Name</th>
                      <th className="py-2 pr-4 font-medium">Title</th>
                      <th className="py-2 pr-4 font-medium">Company</th>
                      <th className="py-2 pr-4 font-medium">Email</th>
                      <th className="py-2 pr-4 font-medium">Workflow &amp; Rationale</th>
                      <th className="py-2 pr-4 font-medium">Source</th>
                      <th className="py-2 pr-4 font-medium">Verification</th>
                      <th className="py-2 text-right font-medium">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/70">
                    {contactsPage.items.map((c) => (
                      <tr key={c.id}>
                        <td className="py-2.5 pr-2">
                          {c.apollo_person_id ? (
                            <input
                              type="checkbox"
                              checked={selectedApolloIds.includes(c.id)}
                              onChange={(e) =>
                                setSelectedApolloIds((prev) =>
                                  e.target.checked ? [...prev, c.id] : prev.filter((x) => x !== c.id)
                                )
                              }
                            />
                          ) : null}
                        </td>
                        <td className="py-2.5 pr-4 font-medium">{c.full_name}</td>
                        <td className="py-2.5 pr-4">{c.job_title}</td>
                        <td className="py-2.5 pr-4">{c.company_name || "—"}</td>
                        <td className="py-2.5 pr-4">{c.email || "—"}</td>
                        <td className="py-2.5 pr-4 max-w-xs">
                          <div>{c.associated_workflow || "—"}</div>
                          {c.relevance_rationale && (
                            <div className="text-[10px] text-muted-foreground">{c.relevance_rationale}</div>
                          )}
                        </td>
                        <td className="py-2.5 pr-4">
                          <Badge tone="outline">{c.data_source}</Badge>
                        </td>
                        <td className="py-2.5 pr-4">
                          <Select
                            className="h-7 w-36 text-[11px]"
                            value={c.verification_status}
                            onChange={(e) => updateVerification.mutate({ id: c.id, status: e.target.value })}
                          >
                            <option value="unverified">unverified</option>
                            <option value="source_verified">source_verified</option>
                            <option value="user_verified">user_verified</option>
                            <option value="bounced">bounced</option>
                          </Select>
                        </td>
                        <td className="py-2.5 text-right">
                          <Button size="sm" variant="ghost" onClick={() => deleteContact.mutate(c.id)}>
                            <Trash2 className="h-3.5 w-3.5 text-rose-600" />
                          </Button>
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
