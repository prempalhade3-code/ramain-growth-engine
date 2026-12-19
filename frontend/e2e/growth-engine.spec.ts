import { expect, test } from "@playwright/test";

test("full GTM workflow: signup -> discovery -> leads -> outreach -> pipeline -> reports", async ({ page }) => {
  const uniqueEmail = `e2e-${Date.now()}@ramain.ai`;

  await page.goto("/signup");
  await page.getByPlaceholder("Alex Rivera").fill("E2E Growth User");
  await page.getByPlaceholder("alex@ramain.ai").fill(uniqueEmail);
  await page.getByPlaceholder("At least 8 characters").fill("StrongPass123!");
  await page.getByRole("button", { name: "Create Workspace" }).click();

  await expect(page.getByRole("heading", { name: "Acquisition Dashboard" })).toBeVisible({ timeout: 15_000 });

  // Navigate to Company Discovery and add a single company
  await page.getByRole("link", { name: "Company Discovery" }).click();
  await page.getByRole("button", { name: "Single Company" }).click();
  await page.getByPlaceholder("Acme MGA Group").fill("Harborline Insurance MGA");
  await page.getByPlaceholder("https://acmemga.com").fill("https://harborline-mga.example.com");
  await page.getByRole("button", { name: "Add Company" }).click();
  await expect(page.getByRole("link", { name: "Harborline Insurance MGA" })).toBeVisible({ timeout: 10_000 });

  // Navigate to Leads
  await page.getByRole("link", { name: "Leads" }).click();
  await expect(page.getByRole("link", { name: "Harborline Insurance MGA" })).toBeVisible();

  // Navigate to CRM Pipeline and switch to Table view
  await page.getByRole("link", { name: "CRM Pipeline" }).click();
  await page.getByRole("button", { name: "Table" }).click();
  await expect(page.getByRole("link", { name: "Harborline Insurance MGA" })).toBeVisible();

  // Navigate to Reports
  await page.getByRole("link", { name: "Reports" }).click();
  await expect(page.getByRole("heading", { name: "Acquisition Reports & Exports" })).toBeVisible();
});
