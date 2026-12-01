"use client";

import clsx from "clsx";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ReactNode, useEffect, useState } from "react";
import { Wordmark } from "@/components/brand/Logo";
import { ThemeToggle } from "@/components/theme/ThemeToggle";
import { Icon, type IconName } from "@/components/ui/Icons";
import { Skeleton } from "@/components/ui/Feedback";
import { useAuthStore } from "@/store/auth";
import type { UserRole } from "@/lib/api";

export const ROLE_HOME: Record<UserRole, string> = {
  patient: "/patient", nurse: "/nurse", reception: "/reception", lab_tech: "/lab", radiology_tech: "/radiology", admin: "/admin", doctor: "/login",
};
const ROLE_LABEL: Record<UserRole, string> = {
  patient: "Patient", nurse: "Nurse", reception: "Reception", lab_tech: "Lab technician", radiology_tech: "Radiology technician", admin: "Administrator", doctor: "Retired role",
};

export interface NavItem { id: string; label: string; icon: IconName; href?: string }

const DEFAULT_NAV: Partial<Record<UserRole, NavItem[]>> = {
  nurse: [{ id: "board", label: "Ward board", icon: "activity", href: "/nurse" }],
  lab_tech: [{ id: "worklist", label: "Worklist", icon: "flask", href: "/lab" }],
  radiology_tech: [{ id: "worklist", label: "Worklist", icon: "scan", href: "/radiology" }],
};

interface Props {
  allowedRoles: UserRole[];
  title: string;
  subtitle?: string;
  children: ReactNode;
  /** Sidebar items. Pages with in-page views pass `nav` + `active` + `onNav`; others get a role default. */
  nav?: NavItem[];
  active?: string;
  onNav?: (id: string) => void;
}

const initials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]!.toUpperCase()).join("");

export function DashboardShell({ allowedRoles, title, subtitle, children, nav, active, onNav }: Props) {
  const router = useRouter();
  const { user, hydrate, logout } = useAuthStore();
  const [today, setToday] = useState("");

  useEffect(() => {
    setToday(new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" }));
    (async () => {
      await hydrate();
      const current = useAuthStore.getState().user;
      if (!current) router.replace("/login");
      else if (current.must_change_password) router.replace("/change-password");
      else if (current.mfa_setup_required) router.replace("/mfa-setup");
      else if (!allowedRoles.includes(current.role)) router.replace(ROLE_HOME[current.role] ?? "/login");
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (!user) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-bg">
        <div className="w-64 space-y-3"><Skeleton className="h-5 w-32" /><Skeleton className="h-3 w-48" /><Skeleton className="h-3 w-40" /></div>
      </main>
    );
  }

  const items = nav ?? DEFAULT_NAV[user.role] ?? [];
  const current = active ?? items[0]?.id;

  const renderItem = (it: NavItem, mobile = false) => {
    const isActive = it.id === current;
    const cls = clsx(
      "group relative flex items-center gap-3 rounded-control text-sm font-medium transition-colors",
      mobile ? "shrink-0 px-3 py-2" : "px-3 py-2.5",
      isActive ? "bg-raised text-ink" : "text-muted hover:bg-raised/60 hover:text-ink"
    );
    const inner = (
      <>
        {isActive && !mobile && <span className="absolute inset-y-2 left-0 w-[3px] rounded-r-full bg-signal" />}
        <Icon name={it.icon} size={18} className={isActive ? "text-signal" : ""} />
        {it.label}
      </>
    );
    return it.href ? (
      <Link key={it.id} href={it.href} className={cls} aria-current={isActive ? "page" : undefined}>{inner}</Link>
    ) : (
      <button key={it.id} onClick={() => onNav?.(it.id)} className={cls} aria-current={isActive ? "page" : undefined}>{inner}</button>
    );
  };

  const doLogout = async () => { await logout(); router.replace("/login"); };

  return (
    <div className="min-h-screen bg-bg lg:flex">
      {/* Desktop sidebar */}
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-line bg-surface px-5 py-6 lg:flex">
        <Wordmark className="px-1 text-ink" />
        <p className="mt-1.5 px-1 text-xs text-muted">{user.organization_name ?? "AI assists. People decide."}</p>
        <nav className="mt-8 flex flex-col gap-1" aria-label="Main">{items.map((it) => renderItem(it))}</nav>
        <div className="mt-auto rounded-panel border border-line bg-bg p-3">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-signal/15 text-[13px] font-semibold text-signal">{initials(user.full_name)}</span>
            <div className="min-w-0">
              <p className="truncate text-sm font-medium text-ink">{user.full_name}</p>
              <p className="truncate text-xs text-muted">{ROLE_LABEL[user.role]}</p>
            </div>
          </div>
          <Link href="/account" className="mt-3 flex w-full items-center gap-2 rounded-control px-2 py-1.5 text-[13px] text-muted transition-colors hover:bg-raised hover:text-ink"><Icon name="lock" size={16} /> Account and security</Link>
          <button onClick={doLogout} className="mt-1 flex w-full items-center gap-2 rounded-control px-2 py-1.5 text-[13px] text-muted transition-colors hover:bg-raised hover:text-ink">
            <Icon name="logout" size={16} /> Sign out
          </button>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        {/* Mobile header */}
        <header className="border-b border-line bg-surface px-4 py-3 lg:hidden">
          <div className="flex items-center justify-between">
            <Wordmark className="text-ink" />
            <div className="flex items-center gap-2"><ThemeToggle />
              <button onClick={doLogout} aria-label="Sign out" className="flex h-9 w-9 items-center justify-center rounded-control border border-line text-muted"><Icon name="logout" size={17} /></button></div>
          </div>
          {items.length > 0 && <nav className="-mx-1 mt-3 flex gap-1 overflow-x-auto px-1" aria-label="Main">{items.map((it) => renderItem(it, true))}</nav>}
        </header>

        <div className="mx-auto w-full max-w-[1180px] px-4 py-6 sm:px-8 sm:py-9">
          <div className="mb-7 flex items-start justify-between gap-4">
            <div>
              <h1 className="text-[26px] font-semibold leading-tight tracking-tight text-ink">{title}</h1>
              {subtitle ? <p className="mt-1 text-sm text-muted">{subtitle}</p> : today ? <p className="mt-1 text-sm text-muted">{today}</p> : null}
            </div>
            <div className="hidden lg:block"><ThemeToggle /></div>
          </div>
          {children}
        </div>
      </div>
    </div>
  );
}
