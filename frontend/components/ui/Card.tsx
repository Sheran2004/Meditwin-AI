import clsx from "clsx";
import { HTMLAttributes } from "react";

export function Card({ className, children, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={clsx("rounded-panel border border-line bg-surface p-5 shadow-panel sm:p-6", className)} {...props}>
      {children}
    </div>
  );
}
