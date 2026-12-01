"use client";

import { useEffect, useState } from "react";
import { Icon } from "@/components/ui/Icons";

export function ThemeToggle() {
  // Start as null so we render nothing until mounted — avoids a hydration mismatch.
  const [isDark, setIsDark] = useState<boolean | null>(null);

  useEffect(() => { setIsDark(document.documentElement.classList.contains("dark")); }, []);

  function toggle() {
    const next = !document.documentElement.classList.contains("dark");
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("meditwin_theme", next ? "dark" : "light");
    setIsDark(next);
  }

  if (isDark === null) return <div className="h-9 w-9" />;

  return (
    <button onClick={toggle} aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"} title={isDark ? "Switch to light mode" : "Switch to dark mode"}
      className="flex h-9 w-9 items-center justify-center rounded-control border border-line bg-surface text-muted transition-colors hover:text-ink">
      <Icon name={isDark ? "sun" : "moon"} size={17} />
    </button>
  );
}
