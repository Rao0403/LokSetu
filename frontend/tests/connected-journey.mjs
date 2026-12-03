import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { chromium } from "playwright";

const appUrl = process.env.LOKSETU_BROWSER_URL || "http://127.0.0.1:5173";
const channel = process.env.LOKSETU_BROWSER_CHANNEL;
const replayPath = process.env.LOKSETU_REPLAY_RECORD;
const screenshotDir = process.env.LOKSETU_SCREENSHOT_DIR;
async function capture(page, filename) {
  if (!screenshotDir) return;
  await mkdir(screenshotDir, { recursive: true });
  await page.screenshot({ path: join(screenshotDir, filename), animations: "disabled" });
}
const recording = [];
const browser = await chromium.launch({
  ...(channel ? { channel } : {}), args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
});

try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.route("**/query", (route) => {
    errors.push("Unexpected model request during offline smoke test");
    return route.abort();
  });
  await page.goto(appUrl);
  await page.getByText("Setup required", { exact: true }).waitFor();
  await page.getByRole("link", { name: "mahadbt2.maharashtra.gov.in" }).waitFor();
  assert.equal(await page.getByRole("textbox", { name: "Your question" }).isDisabled(), true);

  await page.getByRole("button", { name: "My cases", exact: true }).click();
  await page.getByRole("button", { name: "Create a new account" }).click();
  await page.getByLabel("Username", { exact: true }).fill("fictional-smoke-citizen");
  await page.getByLabel("Password", { exact: true }).fill("fictional-smoke-passphrase");
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await page.getByRole("heading", { name: "My service cases" }).waitFor();

  await page.getByRole("button", { name: "Find a service", exact: true }).click();
  const goal = page.getByRole("textbox", { name: "What do you want to achieve?" });
  await goal.fill("I need an income certificate in Gujarat");
  await page.getByRole("button", { name: "Find matching services" }).click();
  await page.getByText(/Use the official portal for the state in your goal/).waitFor();
  const matchingGoal = "I need help with college fees and proof of income in Maharashtra";
  await goal.fill(matchingGoal);
  await page.getByRole("button", { name: "Find matching services" }).click();
  const matches = page.getByRole("region", { name: "Matching services" });
  await matches.getByRole("heading", { name: "Maharashtra Income Certificate" }).waitFor();
  const firstMatch = matches.getByRole("article").first();
  assert.match(await firstMatch.getByRole("heading").innerText(), /Post-Matric Scholarship/);
  await firstMatch.getByText("Reviewed guidance", { exact: true }).click();
  await firstMatch.getByRole("link", { name: /Specific scholarship conditions/ }).waitFor();
  await firstMatch.getByRole("button", { name: "Start case", exact: true }).click();
  await page.getByText(matchingGoal, { exact: true }).waitFor();
  const revision = page.locator(".case-heading span");
  await revision.filter({ hasText: "Revision 1" }).waitFor();

  const caseStep = page.getByRole("region", { name: "Current case step" });
  const picker = page.locator(".case-picker");
  async function showDetails() {
    const details = page.getByRole("button", { name: "Case details", exact: true });
    if (await details.getAttribute("aria-expanded") === "false") await details.click();
  }
  async function section(name) {
    await showDetails();
    await page.getByRole("navigation", { name: "Case sections" }).getByRole("link", { name, exact: true }).click();
  }
  async function selectSaved(pattern) {
    await picker.waitFor();
    const toggle = picker.getByRole("button", { name: "Switch case", exact: true });
    if (await toggle.count() && await toggle.getAttribute("aria-expanded") === "false") await toggle.click();
    await picker.getByRole("button", { name: pattern }).click();
  }
  async function showPlanner() {
    await showDetails();
    const summary = page.getByText("More guidance options", { exact: true });
    if (await summary.locator("..").getAttribute("open") === null) await summary.click();
  }
  async function nextStep(title, label, target) {
    await showPlanner();
    await page.getByRole("button", { name: "Get next step" }).click();
    await page.locator(".case-plan").getByText(title, { exact: true }).waitFor();
    assert.equal(await page.getByRole("link", { name: label, exact: true }).getAttribute("href"), target);
  }

  async function mutate(button) {
    const before = await revision.innerText();
    await page.getByRole("button", { name: button, exact: true }).click();
    await page.waitForFunction((previous) => document.querySelector(".case-heading span")?.textContent !== previous, before);
  }

  async function confirmFact(field, value) {
    await section("Your facts");
    await page.getByLabel("Fact", { exact: true }).selectOption(field);
    const input = page.getByLabel("Value", { exact: true });
    if (["studying_above_class_10", "minor_applicant", "medical_purpose"].includes(field)) await input.selectOption(value);
    else await input.fill(value);
    await page.getByLabel("I confirm this statement is accurate", { exact: true }).check();
    await mutate("Save fact");
  }

  const guided = page.getByRole("region", { name: "Guided fact collection" });
  await caseStep.getByRole("heading", { name: "Answer the next case question" }).waitFor();
  assert.equal(await page.locator("#case-documents").isVisible(), false);
  assert.equal(await page.locator("#application-preparation").isVisible(), false);
  await nextStep("Answer the next case question", "Open guided questions", "#guided-facts");
  assert.equal(await page.getByLabel("What would you like to focus on?").count(), 0);
  await page.getByText("How this step was chosen", { exact: true }).click();
  await page.getByText("Specialist check (facts) · completed", { exact: true }).waitFor();
  await page.getByRole("link", { name: "Open guided questions" }).click();
  await page.waitForFunction(() => document.activeElement.id === "guided-facts");
  await page.getByRole("button", { name: "Back to next step" }).click();
  await guided.getByLabel("Which state do you live in?").fill("I live in Karnataka");
  await mutate("Suggest value");
  await caseStep.getByRole("heading", { name: "Review the suggested answer" }).waitFor();
  await nextStep("Review the suggested answer", "Open guided questions", "#guided-facts");
  await guided.getByText(/Karnataka.*Awaiting your confirmation/).waitFor();
  await guided.getByRole("button", { name: "Correct suggestion" }).click();
  await guided.getByLabel("Corrected value").fill("Maharashtra");
  await mutate("Confirm corrected value");
  await guided.getByLabel(/What category should we record/).waitFor();

  for (const [field, value] of Object.entries({
    category: "SC", studying_above_class_10: "true",
    parent_guardian_annual_income: "200000",
  })) await confirmFact(field, value);
  await page.getByRole("button", { name: "Back to next step" }).click();
  await guided.getByLabel(/Which academic year/).fill("2026-27");
  await mutate("Suggest value");
  await mutate("Confirm value");

  const preparation = page.getByRole("region", { name: "Application preparation" });
  await caseStep.getByRole("heading", { name: "Fill in your preparation sheet" }).waitFor();
  await section("Published-condition assessment");
  await page.getByText("published conditions met", { exact: true }).waitFor();
  await page.getByText("official verification required", { exact: true }).waitFor();
  await page.getByRole("link", { name: "Check this academic year on MahaDBT 2.0" }).waitFor();
  await section("Application preparation");
  await preparation.getByText("Confirmed guided reply", { exact: true }).waitFor();
  await preparation.getByRole("link", { name: "Open MahaDBT 2.0 for 2026–27" }).waitFor();
  await section("Document checklist");
  await mutate("Create linked income-certificate case");
  await page.getByRole("button", { name: "Open linked income-certificate case" }).click();
  await page.locator(".case-heading h3").filter({ hasText: /^Maharashtra Income Certificate$/ }).waitFor();
  await section("Application preparation");
  await preparation.getByText("Awaiting your confirmation", { exact: false }).waitFor();
  await preparation.getByRole("link", { name: "View income-certificate service on Aaple Sarkar" }).waitFor();
  await confirmFact("district", "Satara");
  await section("Application preparation");
  await preparation.getByText("Confirmed case fact", { exact: true }).waitFor();
  await selectSaved(/^Case 1.*Post-Matric Scholarship/);
  await page.locator(".case-heading h3").filter({ hasText: /Post-Matric Scholarship/ }).waitFor();
  await page.locator('.case-workspace[aria-busy="false"]').waitFor();
  await section("Application preparation");
  assert.equal(await preparation.count(), 1);
  for (const [label, value] of [
    [/^Applicant name/, "Test Citizen"], [/^Correspondence address/, "Fictional test address"],
    [/^Purpose \(required for review/, "Scholarship preparation"], [/^Course name/, "Test course"],
    [/^Institution name/, "Test institution"],
  ]) await preparation.getByLabel(label).fill(value);

  const downloadButton = page.getByRole("button", { name: "Download preparation sheet" });
  async function review() {
    await page.getByLabel(/^I reviewed the saved fields/).check();
    await mutate("Confirm review");
    await page.getByText("Your review matches the saved facts, documents and evidence.").waitFor();
  }

  await section("Document checklist");
  assert.equal(await preparation.isVisible(), false);
  await section("Application preparation");
  assert.equal(await preparation.getByLabel(/^Applicant name/).inputValue(), "Test Citizen");
  await page.route("**/cases/*/draft", (route) => route.fulfill({ status: 503, json: { detail: "Temporary save failure for smoke test" } }), { times: 1 });
  await preparation.getByRole("button", { name: "Save progress / corrections" }).click();
  await page.getByRole("alert").filter({ hasText: "Temporary save failure for smoke test" }).waitFor();
  assert.equal(await preparation.getByLabel(/^Applicant name/).inputValue(), "Test Citizen");
  await mutate("Save progress / corrections");
  await preparation.getByText("Saved from your entry on this sheet", { exact: true }).first().waitFor();
  await review();
  await nextStep("Verify the requirements for your academic year", "Open application preparation", "#application-preparation");
  await section("Application preparation");
  await mutate("Pause preparation");
  assert.equal(await downloadButton.isDisabled(), true);
  await mutate("Resume preparation");
  assert.equal(await downloadButton.isDisabled(), true);
  await review();
  const [download] = await Promise.all([page.waitForEvent("download"), downloadButton.click()]);
  const packet = JSON.parse(await readFile(await download.path(), "utf-8"));
  assert.equal(packet.submitted_to_government, false);
  assert.ok(packet.official_portals.includes("https://mahadbt2.maharashtra.gov.in/"));
  assert.equal(packet.field_provenance.academic_year.collection, "conversation_confirmed");
  assert.equal(packet.field_provenance.applicant_name.origin, "preparation_entry");
  assert.equal(packet.confirmed_case_fields[0].value, "2026-27");
  assert.equal(packet.handoff.kind, "official_portal_handoff");
  const [preparationPdf] = await Promise.all([page.waitForEvent("download"),
    preparation.getByRole("button", { name: "Download preparation PDF" }).click()]);
  assert.equal((await readFile(await preparationPdf.path())).subarray(0, 5).toString(), "%PDF-");

  await confirmFact("parent_guardian_annual_income", "250001");
  await section("Published-condition assessment");
  await page.getByText("conditions not met", { exact: true }).waitFor();
  await section("Application preparation");
  assert.equal(await downloadButton.isDisabled(), true);
  await section("Application status and corrections");
  await page.getByLabel(/^Application reference/).fill("TEST-SMOKE-REF");
  await page.getByLabel("Status", { exact: true }).selectOption("correction_required");
  await page.getByLabel("When did you observe this?").fill("2026-01-02T18:00");
  await page.getByLabel("Correction request or note").fill("Fictional notice: check institution spelling");
  await mutate("Save as my reported status");
  await page.getByRole("heading", { name: "Status reported by you" }).waitFor();
  await nextStep("Review the correction request", "Open application status", "#case-tracking");

  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/cases/meta", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), model_planning_available: true } });
  });
  let modelFocus;
  await page.route("**/cases/*/plan", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    modelFocus = route.request().postDataJSON().focus;
    // The backend runs without a provider. The test exercises both a mandatory local decision and an eligible fallback.
    const response = await route.fetch();
    await route.fulfill({ response });
  });
  await page.reload();
  await page.getByRole("button", { name: "My cases", exact: true }).click();
  await selectSaved(/^Case 1/);
  await caseStep.getByRole("heading", { name: "Review the correction request" }).waitFor();
  assert.equal(await page.locator("#application-preparation").isVisible(), false);
  await showPlanner();
  await page.getByLabel("What would you like to focus on?").selectOption("preparation");
  await page.getByRole("button", { name: "Get next step", exact: true }).click();
  await page.locator(".case-plan").getByText("Review the correction request", { exact: true }).waitFor();
  assert.equal(modelFocus, "preparation");
  assert.equal(await page.getByRole("button", { name: "Choose a step with OpenAI" }).count(), 0);
  await page.getByText("How this step was chosen", { exact: true }).click();
  await page.getByText("Model choice · skipped", { exact: true }).waitFor();
  await section("Application preparation");
  assert.equal(await page.getByLabel(/^Applicant name/).inputValue(), "Test Citizen");
  await selectSaved(/^Case 2/);
  await page.locator(".case-heading h3").filter({ hasText: /^Maharashtra Income Certificate$/ }).waitFor();
  await confirmFact("minor_applicant", "false");
  await confirmFact("medical_purpose", "false");
  await showPlanner();
  await page.getByLabel("What would you like to focus on?").selectOption("documents");
  await nextStep("Review the district document checklist", "Open the document checklist", "#case-documents");
  await page.getByText("Showing the local recommendation.", { exact: true }).waitFor();
  assert.equal(modelFocus, "documents");
  assert.equal(await page.evaluate(() => localStorage.getItem("loksetu-case-access-v1")), null);
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await page.getByRole("heading", { name: "Sign in to LokSetu" }).waitFor();
  assert.equal(await page.getByRole("heading", { name: "My service cases" }).count(), 0);
  await page.getByLabel("Username", { exact: true }).fill("fictional-smoke-citizen");
  await page.getByLabel("Password", { exact: true }).fill("fictional-smoke-passphrase");
  await page.getByRole("region", { name: "Sign in to LokSetu" }).getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("button", { name: /^Case 1/ }).waitFor();
  await selectSaved(/^Case 2/);
  await section("Case data and privacy");
  await page.getByText("Export or delete this case", { exact: true }).click();
  const [exported] = await Promise.all([
    page.waitForEvent("download"), page.getByRole("button", { name: "Export case data" }).click(),
  ]);
  const caseExport = JSON.parse(await readFile(await exported.path(), "utf-8"));
  assert.equal(caseExport.format, "loksetu-case-export-v1");
  assert.equal(caseExport.case.facts.district.value, "Satara");
  assert.equal(await page.getByRole("button", { name: "Delete case", exact: true }).isDisabled(), true);
  await page.getByLabel("I confirm permanent deletion of this case.").check();
  await page.getByRole("button", { name: "Delete case", exact: true }).click();
  await picker.getByRole("heading", { name: "Resume a case" }).waitFor();
  await picker.getByRole("button", { name: /^Case 2/ }).waitFor({ state: "hidden" });
  await selectSaved(/^Case 1/);
  await section("Document checklist");
  await page.getByRole("button", { name: "Create linked income-certificate case" }).waitFor();
  if (process.env.LOKSETU_SMOKE_PYTHON) {
    execFileSync(process.env.LOKSETU_SMOKE_PYTHON, ["-c", [
      "import sys", "sys.path.insert(0, 'backend')", "from app.db.sqlite import LokSetuStore",
      "from app.evidence.store import EvidenceStore",
      "EvidenceStore(LokSetuStore()).record_check('mahadbt-year-notice', error='Synthetic smoke withdrawal')",
    ].join("\n")]);
    await showDetails();
    await page.getByRole("button", { name: "Refresh case", exact: true }).click();
    const toggle = picker.getByRole("button", { name: "Switch case", exact: true });
    if (await toggle.getAttribute("aria-expanded") === "false") await toggle.click();
    const notice = page.getByRole("button", { name: /^Case 1.*Review update/ });
    await notice.click();
    await page.locator("#case-policy").waitFor();
    await page.locator("#case-policy").getByText(/evidence unavailable/).waitFor();
    await mutate("Acknowledge these updates");
    await notice.waitFor({ state: "hidden" });
    await page.locator("#case-policy").getByText("evidence gaps", { exact: true }).waitFor();
    await section("Application preparation");
    assert.equal(await downloadButton.isDisabled(), true);
  }
  await page.getByRole("button", { name: "Find a service", exact: true }).click();
  await goal.fill("I need PM-KISAN income support in Karnataka");
  await page.getByRole("button", { name: "Find matching services" }).click();
  await matches.getByRole("heading", { name: "PM-KISAN Income Support", exact: true }).waitFor();
  await matches.getByRole("button", { name: "Start case", exact: true }).click();
  await section("Application preparation");
  await preparation.getByRole("link", { name: "Open the official PM-KISAN portal" }).waitFor();
  await preparation.getByLabel(/Registration or verification step to check/).selectOption("Complete e-KYC");
  await mutate("Save progress / corrections");
  await review();
  await selectSaved(/^Case .*PM-KISAN/);
  await section("Application preparation");
  assert.equal(await preparation.getByLabel(/Registration or verification step to check/).inputValue(), "Complete e-KYC");
  await page.getByRole("button", { name: "Find a service", exact: true }).click();
  await goal.fill("I need a caste certificate in Maharashtra");
  await page.getByRole("button", { name: "Find matching services" }).click();
  await matches.getByRole("heading", { name: "Maharashtra Caste Certificate", exact: true }).waitFor();
  await matches.getByRole("button", { name: "Start case", exact: true }).click();
  await section("Application preparation");
  await preparation.getByRole("link", { name: "Open the caste certificate service on Aaple Sarkar" }).waitFor();
  await section("Document checklist");
  const schoolRecord = page.getByRole("checkbox", { name: /School leaving certificate/ });
  await schoolRecord.click();
  await schoolRecord.and(page.locator(":checked")).waitFor();
  await section("Application preparation");
  await preparation.getByLabel(/Next step for this certificate/).selectOption("Compare proofs with the portal");
  await mutate("Save progress / corrections");
  await review();
  await mutate("Pause preparation");
  await selectSaved(/^Case .*Maharashtra Caste Certificate/);
  await section("Application preparation");
  await page.getByText("Preparation paused.", { exact: true }).waitFor();
  for (const kind of ["Income", "Caste"]) {
    await page.getByRole("button", { name: "Find a service", exact: true }).click();
    await goal.fill(`I need a ${kind.toLowerCase()} certificate in Tumkur`);
    await page.getByRole("button", { name: "Find matching services" }).click();
    await matches.getByRole("heading", { name: `Karnataka ${kind} Certificate`, exact: true }).waitFor();
    await matches.getByRole("button", { name: "Start case", exact: true }).click();
    await caseStep.getByRole("heading", { name: "Answer the next case question" }).waitFor();
    if (kind === "Income") {
      await confirmFact("district", "Tumakuru");
    } else {
      await guided.getByText(/Confirmed in Karnataka Income Certificate/).waitFor();
      await mutate("Use this detail");
      await section("Application preparation");
      await preparation.getByText("Confirmed from an earlier case", { exact: true }).waitFor();
    }
    await section("Document checklist");
    await page.locator("#case-documents").getByText(/Selected examples from the Tumakuru district page/).first().waitFor();
    await section("Application preparation");
    await preparation.getByLabel(/Next step for this certificate/).selectOption("Confirm my district checklist");
    await mutate("Save progress / corrections");
    await review();
    await selectSaved(new RegExp(`^Case .*Karnataka ${kind} Certificate`));
    await section("Application preparation");
    assert.equal(await preparation.getByLabel(/Next step for this certificate/).inputValue(), "Confirm my district checklist");
  }
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
  await page.getByRole("button", { name: "My goals", exact: true }).click();
  await page.getByLabel("What is your goal?").fill("I need an income certificate in Maharashtra");
  await page.getByRole("button", { name: "Save goal" }).click();
  const progress = page.getByRole("region", { name: "Goal progress" });
  await progress.getByRole("button", { name: "Create guided case" }).click();
  await progress.getByRole("button", { name: "View guided case" }).click();
  await page.getByRole("button", { name: "My goals", exact: true }).click();
  await progress.getByRole("button", { name: "Pause goal" }).click();
  await progress.getByText("Goal paused", { exact: true }).waitFor();
  await progress.getByRole("button", { name: "Resume goal" }).click();
  await progress.getByText("Goal active", { exact: true }).waitFor();
  await progress.getByLabel("Look for other options").fill("How do I apply for PM-KISAN?");
  await progress.getByRole("button", { name: "Find more options" }).click();
  await progress.getByRole("heading", { name: /PM-KISAN/ }).waitFor();
  if (process.env.LOKSETU_SMOKE_OFFICER_PASSWORD) {
    await page.getByLabel("What is your goal?").fill("I need help with college fees in Maharashtra");
    await page.getByRole("button", { name: "Save goal" }).click();
    await progress.getByRole("button", { name: "Add simulated department journey" }).click();
    const educationGoal = progress.locator(".case-rule").filter({ has: page.getByRole("heading", { name: /Post-Matric Scholarship/ }) });
    const revenueGoal = progress.locator(".case-rule").filter({ has: page.getByRole("heading", { name: "Maharashtra Income Certificate" }) });
    await educationGoal.getByText("Prepare simulated department packet · Waiting for an earlier step", { exact: true }).waitFor();
    recording.push({ id: "goal", title: "Save the college funding goal",
      detail: "The saved goal connects a guided scholarship case with the fictional Revenue prerequisite.",
      observation: "Education waits for the earlier step." });
    const officerContext = await browser.newContext();
    const officer = await officerContext.newPage();
    officer.on("pageerror", (error) => errors.push(error.message));
    await officer.goto(appUrl);
    await officer.getByRole("button", { name: "Sign in", exact: true }).click();
    await officer.getByLabel("Username", { exact: true }).fill("fictional-smoke-officer");
    await officer.getByLabel("Password", { exact: true }).fill(process.env.LOKSETU_SMOKE_OFFICER_PASSWORD);
    await officer.getByRole("button", { name: "Sign in", exact: true }).last().click();
    const queue = officer.getByRole("region", { name: "Simulated officer review" });
    await queue.waitFor();
    await revenueGoal.getByRole("button", { name: "Create guided case" }).click();
    await revenueGoal.getByRole("button", { name: "View guided case" }).click();
    const simulation = page.getByRole("region", { name: "Simulated department application" });
    async function addAndShare(label) {
      const proof = simulation.locator(".case-rule").filter({ has: page.getByRole("heading", { name: label, exact: true }) });
      await proof.getByRole("button", { name: `Add ${label.toLowerCase()}` }).click();
      await proof.getByRole("button", { name: "Confirm document fields" }).click();
      await proof.getByRole("button", { name: `Share ${label.toLowerCase()} with this case` }).click();
    }
    async function sendPacket() {
      await simulation.getByRole("button", { name: "Review fictional packet" }).click();
      await simulation.getByRole("button", { name: "Authorize and send simulated packet" }).click();
      await simulation.getByRole("status").getByText(/Awaiting officer review/).waitFor();
    }
    await addAndShare("Original synthetic income proof");
    await sendPacket();
    const firstReference = (await simulation.getByRole("status").innerText()).match(/SIM-[a-f0-9]{32}/)?.[0];
    assert.ok(firstReference);
    recording.push({ id: "revenue", title: "Authorize the simulated Revenue packet",
      detail: "The citizen confirms document fields, shares them with the case, and authorizes the reviewed packet.",
      observation: "Awaiting officer review." });
    await queue.getByRole("button", { name: "Refresh officer queue" }).click();
    await queue.getByRole("button", { name: "Request replacement proof" }).click();
    await queue.getByText("No simulated applications await review.").waitFor();
    await simulation.getByRole("button", { name: "Refresh simulated status" }).click();
    await simulation.getByRole("status").getByText(/Replace the synthetic income proof/).waitFor();
    await page.getByRole("button", { name: "My goals", exact: true }).click();
    await progress.getByRole("region", { name: "Goal updates" }).getByText(/requested replacement income proof/).waitFor();
    recording.push({ id: "correction", title: "Receive an officer correction",
      detail: "The simulator requests replacement proof. LokSetu brings the correction into the saved goal.",
      observation: "A simulated officer requested replacement income proof." });
    await progress.getByRole("button", { name: "Continue in conversation" }).click();
    await page.getByText("Review the simulated application here", { exact: true }).click();
    await addAndShare("Replacement synthetic income proof");
    const authorizeReplacement = simulation.getByRole("button", { name: "Authorize and send simulated packet" });
    await authorizeReplacement.waitFor({ timeout: 15000 });
    await authorizeReplacement.click();
    await simulation.getByRole("status").getByText(/Awaiting officer review/).waitFor();
    assert.match(await simulation.getByRole("status").innerText(), new RegExp(firstReference));
    recording.push({ id: "replacement", title: "Review and approve the replacement packet",
      detail: "The citizen shares the replacement and approves the updated packet before it is sent.",
      observation: "The application keeps the same simulated reference." });
    await page.getByRole("button", { name: "My goals", exact: true }).click();
    await revenueGoal.getByRole("button", { name: "View guided case" }).click();
    await queue.getByRole("button", { name: "Refresh officer queue" }).click();
    await queue.getByRole("button", { name: "Approve in simulation" }).click();
    await queue.getByText("No simulated applications await review.").waitFor();
    await simulation.getByRole("button", { name: "Refresh simulated status" }).click();
    await section("Simulated department application");
    await simulation.getByText("Synthetic certificate for sandbox use only").waitFor();
    await simulation.getByRole("button", { name: "Save synthetic certificate to My documents" }).click();
    await simulation.getByText("Saved to My documents.").waitFor();
    recording.push({ id: "certificate", title: "Save the synthetic certificate",
      detail: "The simulated officer approves the replacement. The citizen saves the issued certificate to the private vault.",
      observation: "Synthetic certificate for sandbox use only." });
    await page.getByRole("button", { name: "My goals", exact: true }).click();
    await educationGoal.getByRole("button", { name: "Create guided case" }).click();
    await educationGoal.getByRole("button", { name: "View guided case" }).click();
    await addAndShare("Synthetic college enrolment letter");
    const issued = simulation.locator(".case-rule").filter({ has: page.getByRole("heading", { name: "Synthetic Revenue certificate", exact: true }) });
    await issued.getByLabel("Saved proof").selectOption({ index: 1 });
    await issued.getByRole("button", { name: "Confirm document fields" }).click();
    await issued.getByRole("button", { name: "Share synthetic revenue certificate with this case" }).click();
    await sendPacket();
    recording.push({ id: "education", title: "Reuse confirmed fields in Education",
      detail: "The citizen shares the enrolment letter and the confirmed certificate fields, then authorizes Education submission.",
      observation: "Awaiting officer review." });
    await queue.getByRole("button", { name: "Refresh officer queue" }).click();
    await queue.getByRole("button", { name: "Approve in simulation" }).click();
    await queue.getByText("No simulated applications await review.").waitFor();
    await simulation.getByRole("button", { name: "Refresh simulated status" }).click();
    await simulation.getByRole("status").getByText(/Approved in simulation/).waitFor();
    await page.getByRole("button", { name: "My goals", exact: true }).click();
    await progress.getByText("Simulated department journey complete.", { exact: true }).waitFor();
    if (screenshotDir) {
      const viewport = page.viewportSize();
      await page.setViewportSize({ width: 1440, height: 1000 });
      await progress.scrollIntoViewIfNeeded();
      await capture(page, "simulated-journey.png");
      await page.setViewportSize(viewport);
    }
    recording.push({ id: "complete", title: "Observe simulated Education approval",
      detail: "LokSetu reads the simulated approval and updates the goal.",
      observation: "Simulated department journey complete." });
    await officerContext.close();
  }
  await page.unroute("**/query");
  await page.route("**/query/status", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), configured: true, live_search_available: true } });
  });
  let searchRequest;
  const official = "https://example.gov.in/public-service";
  await page.route("**/query", async (route) => {
    searchRequest = route.request().postDataJSON();
    await route.fulfill({ json: { source_mode: "live_official", status: "answered", answer: "Public guidance fixture.",
      answer_blocks: [{ text: "Public guidance fixture.", citation_numbers: [1] }],
      citations: [{ id: official, number: 1, url: official, title: "Official source fixture", retrieved_at: "2026-12-02T00:00:00Z" }] } });
  });
  await page.reload();
  const searchToggle = page.getByRole("checkbox", { name: "Search official websites" });
  await searchToggle.check();
  await page.getByRole("textbox", { name: "Your question" }).fill("Where can I apply for a birth certificate in Delhi?");
  await page.getByRole("button", { name: "Send question" }).click();
  const liveAnswer = page.locator(".query-message.assistant").filter({ hasText: "Public guidance fixture." });
  assert.equal(await liveAnswer.getByRole("link", { name: "Official source fixture" }).getAttribute("href"), official);
  assert.equal(searchRequest.mode, "official");
  assert.equal(searchRequest.case_id, null);
  await page.getByRole("combobox", { name: "Language", exact: true }).selectOption("kn");
  assert.equal(await page.locator("html").getAttribute("lang"), "kn");
  await page.getByRole("button", { name: "ಸೇವೆ ಹುಡುಕಿ" }).click();
  await page.getByLabel("ನೀವು ಏನು ಸಾಧಿಸಲು ಬಯಸುತ್ತೀರಿ?").fill("ಕರ್ನಾಟಕದ ತುಮಕೂರಿನಲ್ಲಿ ಆದಾಯ ಪ್ರಮಾಣಪತ್ರ ಬೇಕು.");
  await page.getByRole("button", { name: "ಹೊಂದುವ ಸೇವೆಗಳನ್ನು ಹುಡುಕಿ" }).click();
  await page.getByRole("heading", { name: "ಕರ್ನಾಟಕ ಆದಾಯ ಪ್ರಮಾಣಪತ್ರ" }).waitFor();
  await page.route("**/voice/status", (route) => route.fulfill({ json: { available: true, maximum_seconds: 20 } }));
  let micRequests = 0;
  await page.route("**/voice/transcribe?locale=mr", (route) => {
    micRequests++;
    assert.equal(route.request().headers()["content-type"], "audio/wav");
    assert.equal(route.request().postDataBuffer().subarray(0, 4).toString(), "RIFF");
    const text = "मला 2025-26 साठी माहिती हवी आहे";
    return route.fulfill({ json: { text, needs_review: true, uncertain: true, detected_languages: [],
      critical_values: [{ field: "year", original: text, value: "2025-26" }] } });
  });
  await page.getByRole("combobox", { name: "ಭಾಷೆ", exact: true }).selectOption("mr");
  await page.reload();
  assert.equal(await page.locator("html").getAttribute("lang"), "mr");
  await page.getByRole("button", { name: "आवाज रेकॉर्ड करा" }).focus();
  await page.keyboard.press("Enter");
  const stopMic = page.getByRole("button", { name: "रेकॉर्डिंग थांबवा" });
  await stopMic.waitFor();
  await page.waitForTimeout(500);
  await stopMic.click();
  assert.equal(micRequests, 0);
  await page.getByRole("button", { name: "रेकॉर्डिंगचे लिप्यंतर करा" }).click();
  await page.getByText("लिप्यंतर अपूर्ण असू शकते. ते बदला किंवा प्रश्न टाइप करा.").waitFor();
  const reviewed = "मला Anika Rao, 2026-27 आणि ₹125,000 यांसाठी माहिती हवी आहे";
  await page.getByRole("textbox", { name: "लिप्यंतर तपासा", exact: true }).fill(reviewed);
  assert.equal(await page.getByRole("button", { name: "तपासलेले लिप्यंतर वापरा" }).isDisabled(), true);
  await page.getByText("Original transcript", { exact: true }).click();
  assert.equal(await page.getByText("मला 2025-26 साठी माहिती हवी आहे", { exact: true }).last().isVisible(), true);
  await page.getByLabel("I checked the names, dates, years and amounts in my text.").check();
  await page.getByRole("button", { name: "तपासलेले लिप्यंतर वापरा" }).click();
  const composer = page.getByRole("textbox", { name: "तुमचा प्रश्न" });
  assert.equal(await composer.inputValue(), reviewed);
  assert.equal(micRequests, 1);
  assert.notEqual(searchRequest.message, reviewed);
  await composer.dispatchEvent("keydown", { key: "Enter", isComposing: true });
  assert.notEqual(searchRequest.message, reviewed);
  await page.getByRole("button", { name: "प्रश्न पाठवा" }).click();
  await liveAnswer.waitFor();
  assert.equal(searchRequest.message, reviewed);
  assert.equal(searchRequest.locale, "mr");
  await page.getByRole("button", { name: "उत्तर ऐका" }).click();
  assert.equal(await liveAnswer.isVisible(), true);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
  await page.getByRole("combobox", { name: "भाषा", exact: true }).selectOption("en");
  await page.getByRole("button", { name: "New conversation" }).click();
  const conversationInput = page.getByRole("textbox", { name: "Your question" });
  async function describe(text) {
    await conversationInput.fill(text);
    await page.getByRole("button", { name: "Send question" }).click();
  }
  await describe("My family is struggling and needs help");
  await page.getByText(/What would make the biggest difference right now/).waitFor();
  await describe("Income certificate");
  await page.getByText("Which state or union territory would you apply in?", { exact: true }).waitFor();
  await describe("Maharashtra");
  const proposedOptions = page.getByRole("region", { name: "Options and proposed plan" });
  await proposedOptions.getByRole("checkbox", { name: "Maharashtra Income Certificate" }).and(page.locator(":checked")).waitFor();
  await proposedOptions.getByRole("heading", { name: "Proposed steps" }).waitFor();
  await proposedOptions.getByRole("button", { name: "Approve selected plan" }).click();
  await proposedOptions.getByRole("button", { name: "Plan approved" }).waitFor();
  const nextAction = page.getByRole("region", { name: "Current next step" });
  if (screenshotDir) {
    const viewport = page.viewportSize();
    await page.setViewportSize({ width: 1440, height: 1000 });
    await nextAction.scrollIntoViewIfNeeded();
    await capture(page, "conversation.png");
    await page.setViewportSize(viewport);
  }
  const guidedQuestion = nextAction.getByRole("region", { name: "Guided fact collection" });
  await guidedQuestion.getByRole("textbox").fill("Mumbai City");
  await guidedQuestion.getByRole("button", { name: "Suggest value" }).click();
  await guidedQuestion.getByRole("button", { name: "Confirm value", exact: true }).click();
  await nextAction.getByRole("heading", { name: "Review the district document checklist", exact: true }).waitFor();
  await page.getByRole("button", { name: "My goals", exact: true }).click();
  await page.getByRole("button", { name: "Continue in conversation" }).click();
  await nextAction.getByRole("heading", { name: "Review the district document checklist", exact: true }).waitFor();
  await nextAction.getByRole("button", { name: "Open this step in the case" }).click();
  await page.locator("#case-documents").and(page.locator(":focus")).waitFor();
  await page.getByRole("button", { name: "Questions", exact: false }).first().click();
  await page.getByText("Attach a document", { exact: true }).click();
  const upload = page.locator(".query-upload");
  await upload.locator('input[type="file"]').setInputFiles({ name: "fictional.png", mimeType: "image/png",
    buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMBA3n8H1sAAAAASUVORK5CYII=", "base64") });
  await upload.getByRole("button", { name: "Store document" }).click();
  await upload.getByLabel("Document title").fill("Fictional smoke proof");
  await upload.getByRole("button", { name: "Confirm document fields" }).click();
  await upload.getByText("Confirmed and saved in My documents.", { exact: true }).waitFor();
  await page.getByRole("button", { name: "New conversation" }).click();
  await describe("I need an income certificate in Karnataka");
  await proposedOptions.getByRole("checkbox", { name: "Karnataka Income Certificate" }).and(page.locator(":checked")).waitFor();
  await proposedOptions.getByRole("button", { name: "Approve selected plan" }).click();
  await guidedQuestion.getByRole("button", { name: "Enter a different answer" }).click();
  await guidedQuestion.getByRole("textbox").fill("Mysuru");
  await guidedQuestion.getByRole("button", { name: "Suggest value" }).click();
  await guidedQuestion.getByRole("button", { name: "Confirm value", exact: true }).click();
  await nextAction.getByRole("button", { name: "Open this step in the case" }).click();
  await section("Your facts");
  await page.locator("#case-facts").getByText("Mysuru", { exact: false }).first().waitFor();
  if (replayPath) {
    assert.equal(recording.length, 7);
    await writeFile(replayPath, JSON.stringify({ format: 1, steps: recording }, null, 2) + "\n");
  } else {
    const replayContext = await browser.newContext({ viewport: { width: 390, height: 840 } });
    const replay = await replayContext.newPage();
    const apiCalls = [];
    await replay.route("**/*", (route) => {
      if (new URL(route.request().url()).port === "8000") {
        apiCalls.push(route.request().url());
        return route.abort();
      }
      return route.continue();
    });
    await replay.goto(appUrl + "/#recorded-replay");
    await replay.getByRole("heading", { name: "Recorded replay" }).waitFor();
    await replay.getByRole("button", { name: "Next step" }).focus();
    await replay.keyboard.press("Enter");
    await replay.getByRole("heading", { name: "Authorize the simulated Revenue packet" }).waitFor();
    await replay.getByRole("button", { name: "Observe simulated Education approval" }).click();
    await replay.getByText("Simulated department journey complete.", { exact: false }).waitFor();
    assert.deepEqual(apiCalls, []);
    assert.equal(await replay.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
    await replayContext.close();

    const outageContext = await browser.newContext();
    const outage = await outageContext.newPage();
    await outage.route("**/ready", (route) => route.fulfill({ json: { state: "degraded", sandbox: "unavailable" } }));
    await outage.goto(appUrl);
    const banner = outage.getByRole("status").filter({ hasText: "The simulated departments are unavailable." });
    await banner.getByRole("link", { name: "Open recorded replay" }).click();
    await outage.getByRole("heading", { name: "Recorded replay" }).waitFor();
    await outageContext.close();
  }
  assert.deepEqual(errors, []);
  console.log("Connected journey passed on desktop and mobile with no live model calls.");
} finally {
  await browser.close();
}
