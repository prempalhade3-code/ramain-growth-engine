"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp, Plus, Search, Trash2, Users } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { Company, Contact, PaginatedResponse } from "@/lib/types";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Select } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";

function sourceLabel(src?: string): string {
  if (!src) return "Manual";
  const map: Record<string, string> = {
    manual: "Manual",
    apollo: "Apollo",
    clay: "Clay",
    website_leadership: "Suggested",
    public_website: "Suggested",
    csv_import: "CSV Import",
  };
  return map[src] || src.replace(/_/g, " ");
}

function isVerifiedStatus(status?: string): boolean {
  return status === "user_verified" || status === "source_verified" || status === "verified";
}

export default function ContactsPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [addOpen, setAddOpen] = useState(false);
  const [apolloOpen, setApolloOpen] = useState(false);
  const [companyId, setCompanyId] = useState("");
  const [fullName, setFullName] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [email, setEmail] = useState("");
  const [workflow, setWorkflow] = useState("");
  const [profileUrl, setProfileUrl] = useState("");
  const [emailVerifiedByUser, setEmailVerifiedByUser] = useState(false);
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
    enabled: Boolean(companyId) && (addOpen || apolloOpen),
    queryFn: () => apiFetch<string[]>(`/contacts/recommend-titles/${companyId}`),
  });

  const resetForm = () => {
    setFullName("");
    setJobTitle("");
    setEmail("");
    setWorkflow("");
    setProfileUrl("");
    setEmailVerifiedByUser(false);
  };

  const createContact = useMutation({
    mutationFn: () =>
      apiFetch<Contact>("/contacts", {
        method: "POST",
        body: JSON.stringify({
          company_id: companyId,
          full_name: fullName.trim(),
          job_title: jobTitle.trim(),
          email: email.trim() || undefined,
          public_profile_url: profileUrl.trim() || undefined,
          associated_workflow: workflow.trim() || undefined,
          data_source: "manual",
          // Never mark an email verified automatically without explicit user verification
          verification_status: email.trim() && emailVerifiedByUser ? "user_verified" : "unverified",
        }),
      }),
    onSuccess: (c) => {
      setErrMsg(null);
      setStatusMsg(`Saved contact ${c.full_name} (${c.job_title}).`);
      resetForm();
      setAddOpen(false);
      qc.invalidateQueries({ queryKey: ["contacts"] });
    },
    onError: (err: Error) => setErrMsg(err.message || "Could not save contact."),
  });

  const apolloSearch = useMutation({
    mutationFn: () =>
      apiFetch<{ message: string; discovered_count?: number; created_count?: number; contacts_saved?: number }>(
        "/integrations/apollo/people-search",
        {
          method: "POST",
          body: JSON.stringify({
            company_id: companyId,
            titles: recommendedTitles || [],
          }),
        }
      ),
    onSuccess: (res) => {
      setErrMsg(null);
      const added = res.created_count ?? res.contacts_saved ?? 0;
      setStatusMsg(`Apollo search completed. ${added} contact(s) saved.`);
      setApolloOpen(false);
      qc.invalidateQueries({ queryKey: ["contacts"] });
    },
    onError: (err: Error) =>
      setErrMsg(
        err.message || "Apollo people search is unavailable with the current account permissions."
      ),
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
      setStatusMsg(`Imported ${res.imported_count} contact(s). Errors: ${res.error_count}.`);
      qc.invalidateQueries({ queryKey: ["contacts"] });
    },
    onError: () => setErrMsg("Unable to import CSV. Confirm the file matches the expected columns."),
  });

  const updateVerification = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      apiFetch(`/contacts/${id}`, { method: "PATCH", body: JSON.stringify({ verification_status: status }) }),
    onSuccess: () => {
      setStatusMsg("Contact verification updated.");
      qc.invalidateQueries({ queryKey: ["contacts"] });
    },
    onError: () => setErrMsg("Could not update verification status."),
  });

  const deleteContact = useMutation({
    mutationFn: (id: string) => apiFetch(`/contacts/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setStatusMsg("Contact removed.");
      qc.invalidateQueries({ queryKey: ["contacts"] });
    },
    onError: () => setErrMsg("Could not remove contact."),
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
      setStatusMsg(`Revealed ${res.revealed_count} contact(s). Credits used: ${res.credits_consumed}.`);
      setSelectedApolloIds([]);
      qc.invalidateQueries({ queryKey: ["contacts"] });
    },
    onError: (err: Error) => setErrMsg(err.message || "Could not reveal selected contacts."),
  });

  return (
    <AppShell
      title="Contacts"
      subtitle="Manage decision-makers, sources, and verification status"
      actions={
        <div className="flex flex-wrap items-center gap-2.5">
          <label className="inline-flex h-9 cursor-pointer items-center gap-2 rounded-md border border-border bg-card px-3.5 text-sm font-medium text-foreground transition-colors hover:bg-accent">
            <FileUp className="h-4 w-4" />
            Import CSV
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
          <Button size="sm" variant="outline" onClick={() => setApolloOpen(true)}>
            <Search className="h-4 w-4" />
            Find via Apollo
          </Button>
          <Button
            size="sm"
            onClick={() => {
              resetForm();
              setAddOpen(true);
            }}
          >
            <Plus className="h-4 w-4" />
            Add Contact
          </Button>
        </div>
      }
    >
      <div className="space-y-6">
        {statusMsg && <Banner tone="success" message={statusMsg} onDismiss={() => setStatusMsg(null)} />}
        {errMsg && <Banner tone="error" message={errMsg} onDismiss={() => setErrMsg(null)} />}

        <div className="flex flex-wrap items-center justify-between gap-4">
          <Input
            className="w-full max-w-sm"
            placeholder="Search by name, title, or email"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search contacts"
          />
          {selectedApolloIds.length > 0 && (
            <Button
              size="sm"
              variant="outline"
              disabled={revealApolloContacts.isPending}
              onClick={() => {
                if (
                  window.confirm(
                    `Reveal emails for ${selectedApolloIds.length} Apollo contact(s)? This consumes Apollo credits.`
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

        <Card>
          <CardHeader>
            <CardTitle>Contacts ({contactsPage?.total ?? 0})</CardTitle>
            <CardDescription>
              Email addresses remain marked unverified until confirmed by a source or manual review.
            </CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            {isLoading ? (
              <p className="p-6 text-sm text-muted-foreground">Loading contacts...</p>
            ) : !contactsPage || contactsPage.items.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  icon={Users}
                  title="No contacts yet"
                  description="Add a contact or import a CSV to start tracking decision-makers."
                  action={
                    <Button
                      onClick={() => {
                        resetForm();
                        setAddOpen(true);
                      }}
                    >
                      <Plus className="h-4 w-4" />
                      Add Contact
                    </Button>
                  }
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="border-b border-border bg-muted/40">
                    <tr>
                      <th className="w-10 px-4 py-3.5" aria-label="Select" />
                      <th className="px-4 py-3.5">Full name</th>
                      <th className="px-4 py-3.5">Job title</th>
                      <th className="px-4 py-3.5">Company</th>
                      <th className="px-4 py-3.5">Business email</th>
                      <th className="px-4 py-3.5">Source</th>
                      <th className="px-4 py-3.5">Verification</th>
                      <th className="px-4 py-3.5">Last updated</th>
                      <th className="px-6 py-3.5 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {contactsPage.items.map((c) => {
                      const verified = isVerifiedStatus(c.verification_status);
                      return (
                        <tr key={c.id} className="hover:bg-muted/30">
                          <td className="px-4 py-4">
                            {c.apollo_person_id ? (
                              <input
                                type="checkbox"
                                aria-label={`Select ${c.full_name}`}
                                checked={selectedApolloIds.includes(c.id)}
                                onChange={(e) =>
                                  setSelectedApolloIds((prev) =>
                                    e.target.checked ? [...prev, c.id] : prev.filter((x) => x !== c.id)
                                  )
                                }
                              />
                            ) : null}
                          </td>
                          <td className="px-4 py-4 font-medium text-foreground">{c.full_name}</td>
                          <td className="px-4 py-4 text-muted-foreground">{c.job_title}</td>
                          <td className="px-4 py-4">
                            <Link href={`/companies/${c.company_id}`} className="text-foreground hover:text-primary">
                              {c.company_name || "View company"}
                            </Link>
                          </td>
                          <td className="px-4 py-4 text-muted-foreground">{c.email || "Not provided"}</td>
                          <td className="px-4 py-4">
                            <Badge tone="outline">{sourceLabel(c.data_source)}</Badge>
                          </td>
                          <td className="px-4 py-4">
                            <Badge tone={verified ? "success" : "warning"}>
                              {verified ? "Verified" : "Unverified"}
                            </Badge>
                          </td>
                          <td className="px-4 py-4 text-muted-foreground">
                            {c.collected_at ? new Date(c.collected_at).toLocaleDateString() : "—"}
                          </td>
                          <td className="px-6 py-4 text-right">
                            <div className="flex justify-end gap-1.5">
                              {c.email && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() =>
                                    updateVerification.mutate({
                                      id: c.id,
                                      status: verified ? "unverified" : "user_verified",
                                    })
                                  }
                                >
                                  {verified ? "Mark Unverified" : "Verify"}
                                </Button>
                              )}
                              <Button
                                size="sm"
                                variant="ghost"
                                aria-label={`Delete ${c.full_name}`}
                                onClick={() => {
                                  if (window.confirm(`Remove contact "${c.full_name}"?`)) {
                                    deleteContact.mutate(c.id);
                                  }
                                }}
                              >
                                <Trash2 className="h-4 w-4 text-muted-foreground hover:text-rose-600" />
                              </Button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Add Contact Modal */}
      <Modal
        open={addOpen}
        onClose={() => setAddOpen(false)}
        title="Add Contact"
        description="Record a decision-maker associated with a company in your workspace."
      >
        <form
          className="space-y-5"
          onSubmit={(e) => {
            e.preventDefault();
            createContact.mutate();
          }}
        >
          <div className="space-y-2">
            <label htmlFor="contact-company" className="block text-sm font-medium text-foreground">
              Company
            </label>
            <Select
              id="contact-company"
              required
              value={companyId}
              onChange={(e) => setCompanyId(e.target.value)}
            >
              <option value="">Select a company</option>
              {companiesPage?.items.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.domain})
                </option>
              ))}
            </Select>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <label htmlFor="contact-name" className="block text-sm font-medium text-foreground">
                Full name
              </label>
              <Input
                id="contact-name"
                required
                placeholder="Enter full name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <label htmlFor="contact-title" className="block text-sm font-medium text-foreground">
                Job title
              </label>
              <Input
                id="contact-title"
                required
                placeholder="e.g. VP of Operations"
                value={jobTitle}
                onChange={(e) => setJobTitle(e.target.value)}
              />
            </div>
          </div>

          {recommendedTitles && recommendedTitles.length > 0 && (
            <div className="space-y-2">
              <span className="text-[13px] font-medium text-muted-foreground">Suggested titles for this company</span>
              <div className="flex flex-wrap gap-2">
                {recommendedTitles.map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setJobTitle(t)}
                    className="rounded-md border border-border bg-secondary px-2.5 py-1 text-[13px] text-foreground hover:bg-accent"
                  >
                    {t}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <label htmlFor="contact-email" className="block text-sm font-medium text-foreground">
                Business email (optional)
              </label>
              <Input
                id="contact-email"
                type="email"
                placeholder="name@company.com"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  if (!e.target.value.trim()) setEmailVerifiedByUser(false);
                }}
              />
            </div>
            <div className="space-y-2">
              <label htmlFor="contact-workflow" className="block text-sm font-medium text-foreground">
                Associated workflow (optional)
              </label>
              <Input
                id="contact-workflow"
                placeholder="e.g. Claims intake"
                value={workflow}
                onChange={(e) => setWorkflow(e.target.value)}
              />
            </div>
          </div>

          <div className="space-y-2">
            <label htmlFor="contact-profile" className="block text-sm font-medium text-foreground">
              Public profile URL (optional)
            </label>
            <Input
              id="contact-profile"
              type="url"
              placeholder="https://company.com/leadership"
              value={profileUrl}
              onChange={(e) => setProfileUrl(e.target.value)}
            />
          </div>

          {email.trim() && (
            <label className="flex items-start gap-2.5 rounded-md border border-border bg-muted/40 p-3.5 text-sm">
              <input
                type="checkbox"
                className="mt-1"
                checked={emailVerifiedByUser}
                onChange={(e) => setEmailVerifiedByUser(e.target.checked)}
              />
              <span className="text-foreground">
                I have confirmed this business email address is accurate. Leave unchecked to save it as unverified.
              </span>
            </label>
          )}

          <div className="flex justify-end gap-2.5 border-t border-border pt-5">
            <Button type="button" variant="outline" onClick={() => setAddOpen(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={!companyId || !fullName.trim() || !jobTitle.trim() || createContact.isPending}
            >
              {createContact.isPending ? "Saving..." : "Save Contact"}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Apollo People Search Modal */}
      <Modal
        open={apolloOpen}
        onClose={() => setApolloOpen(false)}
        title="Find Contacts via Apollo"
        description="Search uses zero-credit preview endpoints when permitted by your Apollo plan. Email reveal always requires confirmation."
        size="md"
      >
        <div className="space-y-5">
          <div className="space-y-2">
            <label htmlFor="apollo-company" className="block text-sm font-medium text-foreground">
              Select company
            </label>
            <Select id="apollo-company" value={companyId} onChange={(e) => setCompanyId(e.target.value)}>
              <option value="">Choose a company</option>
              {companiesPage?.items.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.domain})
                </option>
              ))}
            </Select>
          </div>
          <Banner
            tone="info"
            message="If your Apollo plan restricts people search, use Add Contact or Import CSV instead. No credits are spent without explicit confirmation."
          />
          <div className="flex justify-end gap-2.5 border-t border-border pt-4">
            <Button variant="outline" onClick={() => setApolloOpen(false)}>
              Cancel
            </Button>
            <Button disabled={!companyId || apolloSearch.isPending} onClick={() => apolloSearch.mutate()}>
              {apolloSearch.isPending ? "Searching..." : "Search Apollo"}
            </Button>
          </div>
        </div>
      </Modal>
    </AppShell>
  );
}
