import { expect, test } from "@playwright/test";

test("full GTM workflow: signup -> discovery -> leads -> pipeline -> reports", async ({ page }) => {
  const uniqueEmail = `e2e-${Date.now()}@ramain.ai`;

  await page.goto("/signup");
  await page.getByLabel("Full name").fill("E2E Growth User");
  await page.getByLabel("Work email").fill(uniqueEmail);
  await page.getByLabel("Password").fill("StrongPass123!");
  await page.getByRole("button", { name: "Create Account" }).click();

  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible({ timeout: 15_000 });

  // Navigate to Company Discovery and add a single company
  await page.getByRole("link", { name: "Company Discovery" }).click();
  await page.getByRole("tab", { name: "Single Company" }).click();
  await page.getByLabel("Company name").fill("Harborline Insurance MGA");
  await page.getByLabel("Website URL").fill("https://harborline-mga.example.com");
  await page.getByRole("button", { name: "Add Company" }).click();
  await expect(page.getByRole("link", { name: "Harborline Insurance MGA" })).toBeVisible({ timeout: 10_000 });

  // Navigate to Leads
  await page.getByRole("link", { name: "Leads" }).click();
  await expect(page.getByRole("link", { name: "Harborline Insurance MGA" })).toBeVisible();

  // Navigate to Sales Pipeline and switch to Table view
  await page.getByRole("link", { name: "Sales Pipeline" }).click();
  await page.getByRole("button", { name: "Table" }).click();
  await expect(page.getByRole("link", { name: "Harborline Insurance MGA" })).toBeVisible();

  // Navigate to Reports
  await page.getByRole("link", { name: "Reports" }).click();
  await expect(page.getByRole("heading", { name: "Reports" })).toBeVisible();
});
