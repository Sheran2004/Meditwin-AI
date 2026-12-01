import clsx from "clsx";
import { InputHTMLAttributes } from "react";

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  error?: string;
}

export const fieldClass =
  "h-10 w-full rounded-control border border-line bg-surface px-3 text-sm text-ink outline-none transition-[border-color,box-shadow] placeholder:text-muted/70 focus:border-signal focus:ring-2 focus:ring-signal/20 disabled:opacity-60";

export function Input({ label, error, className, id, ...props }: InputProps) {
  const inputId = id ?? label.toLowerCase().replace(/\s+/g, "-");
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={inputId} className="text-[13px] font-medium text-ink/80">{label}</label>
      <input id={inputId} className={clsx(fieldClass, error && "border-crit focus:border-crit focus:ring-crit/20", className)} {...props} />
      {error && <span className="text-xs text-crit">{error}</span>}
    </div>
  );
}
