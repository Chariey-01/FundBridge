import { expect, test, type Page } from "@playwright/test";
import { API, account, onboard, review, signInUi, uid } from "./support.ts";

async function signOut(page: Page) {
  const button = page.getByRole("button", { name: "Sign out" });
  if (!(await button.isVisible())) await page.getByRole("button", { name: "Menu" }).click();
  await button.click();
}

test.describe("organizations", () => {
  test("creates an organization, hides member emails, and publishes only after verification", async ({ page, request }) => {
    const creator = await account(request, "creator", "org-creator");
    const member = await account(request, "donor", "org-member");
    const reviewer = await account(request, "reviewer", "org-reviewer");
    const ben = await onboard(request, { name: `Amina ${uid()}` });
    const name = `Kisumu Clinic ${uid()}`;
    const slug = `kisumu-${uid()}`;
    const title = `Clinic roof ${uid()}`;

    await signInUi(page, creator.email);
    await page.goto("/organizations");
    await page.getByLabel("Legal name").fill(`${name} CBO`);
    await page.getByLabel("Public name").fill(name);
    await page.getByLabel("Slug").fill(slug);
    await page.getByLabel("Country").fill("KE");
    await page.getByLabel("What the organization does").fill("A community clinic in Kisumu.");
    await page.getByRole("button", { name: "Create organization" }).click();
    await page.getByRole("link", { name: name }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(name);

    await page.getByLabel("Email").fill(member.email);
    await page.getByLabel("Organization role").selectOption("member");
    await page.getByRole("button", { name: "Save member" }).click();
    await expect(page.getByText("Member saved")).toBeVisible();
    await expect(page.getByTestId("org-member").filter({ hasText: member.email })).toBeVisible();

    const orgId = page.url().split("/").pop()!;
    const denied = await request.post(`${API}/campaigns`, {
      headers: { Authorization: `Bearer ${member.token}` },
      data: {
        beneficiary_id: ben.id, title, slug: `member-${slug}`, category: "health",
        goal_amount: "100.00", goal_currency: "USD", organization_id: orgId,
        description: "A member must not be able to open an organization campaign.",
      },
    });
    expect(denied.status()).toBe(403);

    await signOut(page);
    await signInUi(page, member.email);
    await page.goto(`/organizations/${orgId}`);
    await expect(page.getByRole("heading", { name: "Add a member" })).toHaveCount(0);
    const rows = page.getByTestId("org-member");
    await expect(rows.first()).toBeVisible();
    await expect(rows.filter({ hasText: creator.email })).toHaveCount(0);
    await expect(rows.filter({ hasText: member.email })).toHaveCount(0);

    await signOut(page);
    await signInUi(page, creator.email);
    await page.goto("/creator/new");
    await page.getByLabel("Title").fill(title);
    await page.getByLabel("Category").selectOption("medical");
    await page.getByLabel("Goal").fill("800");
    await page.getByLabel("Story").fill("Replace the leaking clinic roof before the rains.");
    await page.getByLabel("Beneficiary reference").fill(ben.id);
    await page.getByLabel("Organization").selectOption({ label: name });
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect(page.getByTestId("editor-message")).toContainText("Draft saved");
    const campaignId = page.url().split("/").pop()!;
    await page.getByRole("button", { name: "Submit for review" }).click();
    await expect(page.getByTestId("campaign-status")).toHaveText("In review");

    const tooSoon = await request.post(`${API}/campaigns/${campaignId}/review`, {
      headers: { Authorization: `Bearer ${reviewer.token}` },
      data: { decision: "approve" },
    });
    expect(tooSoon.status()).toBe(400);
    expect((await tooSoon.json()).error.code).toBe("ORGANIZATION_NOT_VERIFIED");
    await page.goto("/campaigns");
    await expect(page.locator("a").filter({ hasText: title })).toHaveCount(0);

    await signOut(page);
    await signInUi(page, reviewer.email);
    await page.goto(`/organizations/${orgId}`);
    await page.getByLabel("Internal note").fill("Registry file does not match the scan.");
    await page.getByRole("button", { name: "Verify" }).click();
    await expect(page.getByText("Organization marked verified.")).toBeVisible();
    await expect(page.getByTestId("org-internal-note")).toContainText("Registry file does not match the scan.");

    await review(request, reviewer.token, campaignId, "approve");
    await page.goto("/campaigns");
    await page.locator("a").filter({ hasText: title }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
    await expect(page.getByRole("link", { name })).toBeVisible();
  });
});
