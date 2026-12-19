import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { Building2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { ApiError } from "@/lib/api";

describe("UI Components & API Helpers", () => {
  it("renders Button and handles click", () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Run Research</Button>);
    const btn = screen.getByRole("button", { name: "Run Research" });
    btn.click();
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("renders Badge with tone styling", () => {
    render(<Badge tone="success">High Priority</Badge>);
    expect(screen.getByText("High Priority")).toBeInTheDocument();
  });

  it("renders EmptyState with description and CTA", () => {
    render(
      <EmptyState
        icon={Building2}
        title="No prospects yet"
        description="Import company websites to start."
        action={<Button>Import</Button>}
      />
    );
    expect(screen.getByText("No prospects yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Import" })).toBeInTheDocument();
  });

  it("constructs ApiError with HTTP status", () => {
    const err = new ApiError("Unauthorized", 401);
    expect(err.message).toBe("Unauthorized");
    expect(err.status).toBe(401);
  });
});
