"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  BarChart3,
  Bell,
  Calendar,
  CheckCircle2,
  Compass,
  FileBarChart2,
  FileSearch,
  Inbox,
  Kanban,
  LayoutDashboard,
  LogOut,
  Mail,
  PanelLeftClose,
  PanelLeftOpen,
  Plug,
  Settings,
  Target,
  Users,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

const NAV_GROUPS: Array<{ section: string; items: NavItem[] }> = [
  {
    section: "Workspace",
    items: [{ href: "/", label: "Overview", icon: LayoutDashboard }],
  },
  {
    section: "Companies",
    items: [
      { href: "/discovery", label: "Company Discovery", icon: Compass },
      { href: "/research", label: "Company Research", icon: FileSearch },
      { href: "/qualified", label: "Qualified Companies", icon: CheckCircle2 },
    ],
  },
  {
    section: "Sales",
    items: [
      { href: "/leads", label: "Leads", icon: Target },
      { href: "/contacts", label: "Contacts", icon: Users },
      { href: "/outreach", label: "Outreach", icon: Mail },
      { href: "/replies", label: "Replies", icon: Inbox },
      { href: "/meetings", label: "Meetings", icon: Calendar },
      { href: "/pipeline", label: "Sales Pipeline", icon: Kanban },
    ],
  },
  {
    section: "Insights",
    items: [
      { href: "/analytics", label: "Analytics", icon: BarChart3 },
      { href: "/reports", label: "Reports", icon: FileBarChart2 },
    ],
  },
  {
    section: "Administration",
    items: [
      { href: "/integrations", label: "Integrations", icon: Plug },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

const FLAT_NAV = NAV_GROUPS.flatMap((g) => g.items);

export function AppShell({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, loading, logout } = useAuth();
  const [notifOpen, setNotifOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);

  const { data: notifications } = useQuery({
    queryKey: ["notifications"],
    enabled: Boolean(user),
    queryFn: () =>
      apiFetch<Array<{ id: string; title: string; message: string; created_at: string; is_read: boolean }>>(
        "/auth/notifications"
      ),
  });

  useEffect(() => {
    if (!loading && !user) {
      router.push("/login");
    }
  }, [loading, user, router]);

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background">
        <div className="text-[15px] text-muted-foreground">Loading RamAIn...</div>
      </div>
    );
  }

  if (!user) return null;

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      {/* Sidebar */}
      <aside
        className={cn(
          "hidden shrink-0 flex-col border-r border-border bg-card transition-[width] duration-150 lg:flex",
          collapsed ? "w-[74px]" : "w-64"
        )}
      >
        <div className="flex h-16 items-center justify-between border-b border-border px-4">
          <Link href="/" className="flex items-center gap-3 overflow-hidden">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary text-sm font-bold text-primary-foreground">
              R
            </div>
            {!collapsed && (
              <span className="truncate text-lg font-semibold tracking-tight text-foreground">
                RamAIn
              </span>
            )}
          </Link>
          <button
            type="button"
            onClick={() => setCollapsed((v) => !v)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground"
          >
            {collapsed ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
          </button>
        </div>

        <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-5" aria-label="Primary Navigation">
          {NAV_GROUPS.map((group) => (
            <div key={group.section} className="space-y-1">
              {!collapsed && (
                <div className="px-3 pb-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  {group.section}
                </div>
              )}
              {group.items.map((item) => {
                const Icon = item.icon;
                const active =
                  item.href === "/"
                    ? pathname === "/"
                    : item.href === "/research"
                      ? pathname === "/research" || pathname.startsWith("/research/") || pathname.startsWith("/companies/")
                      : pathname === item.href || pathname.startsWith(`${item.href}/`);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    title={collapsed ? item.label : undefined}
                    className={cn(
                      "flex items-center gap-3 rounded-md px-3 py-2.5 text-sm font-medium transition-colors",
                      collapsed && "justify-center px-0",
                      active
                        ? "bg-primary/10 text-primary"
                        : "text-muted-foreground hover:bg-accent hover:text-foreground"
                    )}
                  >
                    <Icon className="h-[18px] w-[18px] shrink-0" />
                    {!collapsed && <span className="truncate">{item.label}</span>}
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="border-t border-border p-4">
          {!collapsed && (
            <div className="mb-3 flex items-center gap-3">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-secondary text-sm font-semibold text-foreground">
                {user.full_name.slice(0, 1).toUpperCase()}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-foreground">{user.full_name}</p>
                <p className="truncate text-xs text-muted-foreground">{user.team_name}</p>
              </div>
            </div>
          )}
          <Button
            variant="outline"
            size="sm"
            className={cn("w-full", collapsed ? "justify-center px-0" : "justify-start")}
            onClick={logout}
            title="Sign out"
          >
            <LogOut className="h-4 w-4" />
            {!collapsed && <span>Sign out</span>}
          </Button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-10 flex min-h-[78px] flex-wrap items-center justify-between gap-4 border-b border-border bg-card/95 px-5 py-4 backdrop-blur sm:px-6 lg:px-8">
          <div className="space-y-1">
            <h1 className="text-[28px] font-semibold leading-tight tracking-tight text-foreground">
              {title}
            </h1>
            {subtitle && <p className="text-[14px] text-muted-foreground">{subtitle}</p>}
          </div>

          <div className="relative flex flex-wrap items-center gap-2.5">
            {actions}
            <Button
              variant="outline"
              size="sm"
              aria-label="Notifications"
              onClick={() => setNotifOpen((v) => !v)}
            >
              <Bell className="h-4 w-4" />
              {notifications && notifications.length > 0 && (
                <span className="rounded bg-primary/15 px-1.5 text-xs font-semibold text-primary">
                  {notifications.length}
                </span>
              )}
            </Button>
            {notifOpen && (
              <div className="absolute right-0 top-12 z-30 w-80 rounded-lg border border-border bg-card p-4 shadow-lg">
                <div className="mb-3 flex items-center justify-between text-sm font-semibold">
                  <span>Notifications</span>
                  <button
                    type="button"
                    className="text-xs font-medium text-muted-foreground hover:text-foreground"
                    onClick={() => setNotifOpen(false)}
                  >
                    Close
                  </button>
                </div>
                {!notifications || notifications.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No notifications yet.</p>
                ) : (
                  <div className="max-h-72 space-y-2.5 overflow-y-auto">
                    {notifications.slice(0, 10).map((n) => (
                      <div key={n.id} className="rounded-md border border-border p-3 text-sm">
                        <div className="font-medium text-foreground">{n.title}</div>
                        <div className="mt-0.5 text-xs text-muted-foreground">{n.message}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </header>

        {/* Mobile navigation */}
        <div className="flex gap-1.5 overflow-x-auto border-b border-border bg-card px-4 py-2.5 lg:hidden">
          {FLAT_NAV.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={cn(
                "whitespace-nowrap rounded-md px-3 py-1.5 text-sm font-medium",
                pathname === item.href ? "bg-primary/10 text-primary" : "text-muted-foreground"
              )}
            >
              {item.label}
            </Link>
          ))}
        </div>

        <main className="w-full flex-1 px-5 py-6 sm:px-6 lg:px-8 lg:py-7">{children}</main>
      </div>
    </div>
  );
}
