"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { ROLE_HOME } from "@/components/dashboard/DashboardShell";
import { useAuthStore } from "@/store/auth";

export default function RootPage() {
  const router = useRouter();
  const hydrate = useAuthStore((s) => s.hydrate);

  useEffect(() => {
    (async () => {
      await hydrate();
      const u = useAuthStore.getState().user;
      router.replace(!u ? "/login" : u.must_change_password ? "/change-password" : ROLE_HOME[u.role] ?? "/login");
    })();
  }, [hydrate, router]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-bg">
      <p className="text-sm text-muted">Loading MediTwin AI…</p>
    </main>
  );
}
