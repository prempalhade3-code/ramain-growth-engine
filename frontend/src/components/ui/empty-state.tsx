import React from "react";
import { LucideIcon } from "lucide-react";

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon: LucideIcon;
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-border bg-card px-8 py-14 text-center">
      <div className="mb-4 rounded-full bg-muted p-3.5 text-muted-foreground">
        <Icon className="h-6 w-6" />
      </div>
      <h4 className="text-[17px] font-semibold text-foreground">{title}</h4>
      <p className="mt-2 max-w-md text-sm leading-relaxed text-muted-foreground">{description}</p>
      {action && <div className="mt-6">{action}</div>}
    </div>
  );
}
