"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { AuthShell } from "@/components/brand/AuthShell";
import { MfaSetup } from "@/components/account/MfaSetup";
import { ROLE_HOME } from "@/components/dashboard/DashboardShell";
import { useAuthStore } from "@/store/auth";

export default function MfaSetupPage() {
  const router = useRouter();
  const { hydrate, refreshUser } = useAuthStore();
  useEffect(() => { hydrate().then(() => { if (!useAuthStore.getState().user) router.replace("/login"); }); }, [hydrate, router]);

  return (
    <AuthShell title="Turn on two-step verification" subtitle="Your lab requires a second step for staff accounts. It takes two minutes.">
      <MfaSetup onDone={async () => { await refreshUser(); const u = useAuthStore.getState().user; router.replace(u ? ROLE_HOME[u.role] : "/login"); }} />
    </AuthShell>
  );
}
