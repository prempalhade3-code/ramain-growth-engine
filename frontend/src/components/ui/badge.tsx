import * as React from "react";
import { cn } from "@/lib/utils";

type BadgeTone = "default" | "success" | "warning" | "danger" | "info" | "outline";

const TONES: Record<BadgeTone, string> = {
  default: "bg-secondary text-secondary-foreground border-transparent",
  success: "bg-emerald-50 text-emerald-800 border-emerald-200/80",
  warning: "bg-amber-50 text-amber-800 border-amber-200/80",
  danger: "bg-rose-50 text-rose-800 border-rose-200/80",
  info: "bg-indigo-50 text-indigo-800 border-indigo-200/80",
  outline: "border-border text-muted-foreground bg-card",
};

export function Badge({
  tone = "default",
  className,
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & { tone?: BadgeTone }) {
  return (
    <span
      className={cn(
        "inline-flex items-center whitespace-nowrap rounded-md border px-2.5 py-0.5 text-[13px] font-medium leading-snug",
        TONES[tone],
        className
      )}
      {...props}
    />
  );
}
