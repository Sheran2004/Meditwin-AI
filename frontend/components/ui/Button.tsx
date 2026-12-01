import clsx from "clsx";
import { ButtonHTMLAttributes } from "react";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "ghost" | "subtle" | "danger";
  size?: "md" | "sm";
  isLoading?: boolean;
}

export function Button({ variant = "primary", size = "md", isLoading, className, children, disabled, ...props }: ButtonProps) {
  return (
    <button
      className={clsx(
        "inline-flex select-none items-center justify-center gap-2 rounded-control font-medium transition-[background,box-shadow,color,border-color] duration-150 disabled:cursor-not-allowed disabled:opacity-50",
        size === "md" ? "h-10 px-4 text-sm" : "h-8 px-3 text-[13px]",
        variant === "primary" && "bg-signal text-signal-on shadow-sm hover:bg-signal-strong hover:text-signal-on active:translate-y-px",
        variant === "ghost" && "border border-line bg-surface text-ink hover:bg-raised",
        variant === "subtle" && "text-muted hover:bg-raised hover:text-ink",
        variant === "danger" && "border border-crit/40 text-crit hover:bg-crit/10",
        className
      )}
      disabled={disabled || isLoading}
      {...props}
    >
      {isLoading && (
        <svg className="h-4 w-4 animate-spin" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.25" strokeWidth="3" />
          <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
        </svg>
      )}
      {children}
    </button>
  );
}
