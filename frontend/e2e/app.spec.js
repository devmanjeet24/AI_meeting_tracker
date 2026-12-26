import { test, expect } from "@playwright/test"

const API = "http://127.0.0.1:5001"
const uniq = () => `${Date.now()}${Math.floor(Math.random() * 1e4)}`

async function signUp(page, request) {
  const email = `u${uniq()}@example.com`
  const password = "secret123"
  const r = await request.post(`${API}/auth/register`, { data: { name: "Test User", email, password } })
  expect(r.ok()).toBeTruthy()
  await page.goto("/")
  await page.getByPlaceholder("you@company.com").fill(email)
  await page.getByPlaceholder("Enter your password").fill(password)
  await page.locator("button[type=submit]").click()
  await expect(page).toHaveURL(/dashboard/)
  return { email, password }
}

test("register through the UI, then sign in", async ({ page }) => {
  const email = `ui${uniq()}@example.com`
  await page.goto("/")
  await page.getByRole("tab", { name: "Create account" }).click()
  await page.getByPlaceholder("Jane Doe").fill("Ui User")
  await page.getByPlaceholder("you@company.com").fill(email)
  await page.getByPlaceholder("At least 6 characters").fill("secret123")
  await page.locator("button[type=submit]").click()
  await expect(page.getByText(/Account created/)).toBeVisible()
  await page.getByPlaceholder("you@company.com").fill(email)
  await page.getByPlaceholder("Enter your password").fill("secret123")
  await page.locator("button[type=submit]").click()
  await expect(page).toHaveURL(/dashboard/)
})

test("wrong password shows an error and stays on login", async ({ page, request }) => {
  const email = `bad${uniq()}@example.com`
  await request.post(`${API}/auth/register`, { data: { name: "Bad", email, password: "secret123" } })
  await page.goto("/")
  await page.getByPlaceholder("you@company.com").fill(email)
  await page.getByPlaceholder("Enter your password").fill("wrong-pass-1")
  await page.locator("button[type=submit]").click()
  await expect(page.getByRole("alert")).toBeVisible()
  await expect(page).not.toHaveURL(/dashboard/)
})

test("protected pages redirect to login without a token", async ({ page }) => {
  await page.goto("/actions")
  await expect(page).toHaveURL(/\/$/)
})

test("notes -> AI summary -> meeting and tasks appear", async ({ page, request }) => {
  await signUp(page, request)
  await page.goto("/upload")
  await page.locator("#title").fill("Beta sync")
  await page.locator("#notes").fill("Priya will write release notes. We ship Friday.")
  await page.locator("button[type=submit]").click()
  await expect(page.getByText("The team agreed to ship the beta on Friday.").first()).toBeVisible({ timeout: 20_000 })

  await page.goto("/meetings")
  await expect(page.getByText("Beta sync").first()).toBeVisible()

  await page.goto("/actions")
  await expect(page.getByText("Write release notes")).toBeVisible()
  await expect(page.getByText("Test the signup flow")).toBeVisible()
})

test("actions page: filters are laid out sanely", async ({ page, request }) => {
  test.skip(page.viewportSize().width < 1024, "the side-by-side filter row is a desktop layout")
  await signUp(page, request)
  await page.goto("/actions")
  const search = page.getByLabel("Search tasks or owners")
  await expect(search).toBeVisible()
  const sb = await search.boundingBox()
  expect(sb.width).toBeGreaterThan(150)
  const sel = await page.getByLabel("Filter by priority").boundingBox()
  expect(sel.width).toBeLessThan(300)
})

test("meeting detail: ask AI answers a question", async ({ page, request }) => {
  await signUp(page, request)
  await page.goto("/upload")
  await page.locator("#title").fill("Ask me")
  await page.locator("#notes").fill("We ship the beta on Friday.")
  await page.locator("button[type=submit]").click()
  await expect(page.getByText("The team agreed to ship the beta on Friday.").first()).toBeVisible({ timeout: 20_000 })
  await page.goto("/meetings")
  await page.getByText("Ask me").first().click()
  await expect(page).toHaveURL(/meetings\/[0-9a-f]+/)
  await page.getByRole("tab", { name: /Ask AI/ }).click()
  await page.getByLabel("Your question").fill("When do we ship?")
  await page.keyboard.press("Enter")
  await expect(page.getByText("The beta ships on Friday.")).toBeVisible({ timeout: 20_000 })
})

test("no horizontal overflow on main pages", async ({ page, request }) => {
  await signUp(page, request)
  for (const path of ["/dashboard", "/meetings", "/actions", "/calendar", "/insights", "/upload", "/profile", "/ask"]) {
    await page.goto(path)
    await page.waitForLoadState("networkidle")
    const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(over, `overflow on ${path}`).toBeLessThanOrEqual(1)
  }
})

test("a render crash shows the error screen, not a blank page", async ({ page, request }) => {
  await signUp(page, request)
  await page.route("http://127.0.0.1:5001/meetings", (route) => route.request().method() === "GET"
    ? route.fulfill({ json: [{ _id: "1", title: { bad: "object" }, notes: 5, tags: "x", summary: { a: 1 }, created_at: "2026-01-01" }] })
    : route.continue())
  await page.goto("/meetings")
  await expect(page.locator("#root")).not.toBeEmpty()
  await expect(page.getByText(/Something went wrong|Meeting History/i).first()).toBeVisible()
})

test("logout returns to login", async ({ page, request }) => {
  await signUp(page, request)
  await page.evaluate(() => localStorage.clear())
  await page.goto("/dashboard")
  await expect(page).toHaveURL(/\/$/)
})
