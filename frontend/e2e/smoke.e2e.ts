import { expect, test, type Page } from "@playwright/test";

// The main flow in a real browser: an employee requests access, the approver approves,
// and the employee sees it granted (S2 through the UI). Seed ids: 1 Alice, 2 Bob.
const ALICE = 1;
const BOB = 2;

async function actAs(page: Page, userId: number, path: string) {
  await page.goto(`${path}${path.includes("?") ? "&" : "?"}as=${userId}`);
}

test("employee requests, approver approves, access is granted", async ({ page }) => {
  const reason = `Smoke test ${Date.now()}: reviewing the quarterly finance dashboards`;

  // The UI says plainly that Okta is simulated here.
  await actAs(page, ALICE, "/catalog");
  await expect(page.getByText("Okta simulated").filter({ visible: true }).first()).toBeVisible();

  // Alice asks for Finance Readers with a reason.
  await page.getByRole("link", { name: "Request Finance Readers" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Why do you need it?").fill(reason);
  await dialog.getByRole("button", { name: "Submit request" }).click();
  await expect(page).toHaveURL(/\/requests\/\d+$/);
  const requestId = page.url().split("/").pop();
  await expect(page.getByText("Pending").filter({ visible: true }).first()).toBeVisible();

  // Bob approves it from his queue.
  await actAs(page, BOB, "/inbox");
  const card = page.locator("li, article").filter({ hasText: reason }).first();
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText(`Approved request ${requestId}`)).toBeVisible();

  // Alice sees it granted, with the history.
  await actAs(page, ALICE, `/requests/${requestId}`);
  await expect(page.getByText("Granted").filter({ visible: true }).first()).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("heading", { name: "Timetable" })).toBeVisible();
});

test("a denial needs a note, and the API rejects a bad identity cleanly", async ({ page, request }) => {
  // Bob denies Erin's seeded pending request, with a note.
  await actAs(page, BOB, "/inbox");
  const card = page.locator("li, article").filter({ hasText: "approve travel costs" }).first();
  await card.getByRole("button", { name: "Deny" }).click();
  await card.getByRole("textbox").fill("Travel costs go through the team lead first.");
  await card.getByRole("button", { name: /Deny/ }).last().click();
  await expect(page.getByText(/Denied request \d+/)).toBeVisible();

  // Hardening, seen from outside: error shape, request id, no 500 for a huge id.
  const response = await request.get("/api/v1/users/me", {
    headers: { "X-Demo-User-Id": "9".repeat(30) },
  });
  expect(response.status()).toBe(401);
  expect((await response.json()).error.code).toBe("invalid_identity");
  expect(response.headers()["x-request-id"]).toBeTruthy();
});
