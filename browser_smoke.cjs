// Windows smoke test for both MediPilot roles. Requires Node.js 22+ and Microsoft Edge.
const assert = require("node:assert/strict");
const { spawn, spawnSync } = require("node:child_process");
const { existsSync, mkdtempSync, realpathSync, rmSync } = require("node:fs");
const { createServer } = require("node:net");
const { tmpdir } = require("node:os");
const path = require("node:path");

const root = realpathSync(tmpdir());
const directory = mkdtempSync(path.join(root, "medipilot-roles-"));
const python = process.env.MEDIPILOT_PYTHON || path.join(".venv", "Scripts", "python.exe");
const edge = process.env.MEDIPILOT_EDGE || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const env = { ...process.env, MEDIPILOT_DB_PATH: path.join(directory, "hospital.db"),
  MEDIPILOT_AUTH_PATH: path.join(directory, "staff.db") };
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function freePort() {
  return new Promise((resolve, reject) => {
    const server = createServer();
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const port = server.address().port;
      server.close(() => resolve(port));
    });
  });
}

async function waitFor(check, label) {
  for (let attempt = 0; attempt < 75; attempt++) {
    try {
      const found = await check();
      if (found) return found;
    } catch {
      // The browser and Streamlit can briefly be unavailable during reruns.
    }
    await pause(200);
  }
  throw new Error("Timed out waiting for " + label);
}

async function connectBrowser(port, url) {
  const tab = await waitFor(async () => {
    const response = await fetch("http://127.0.0.1:" + port + "/json/list");
    return (await response.json()).find((item) => item.type === "page" && item.url.startsWith(url));
  }, "Edge tab");
  const ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = reject;
  });
  let sequence = 0;
  const pending = new Map();
  ws.onmessage = ({ data }) => {
    const reply = JSON.parse(data);
    const handler = pending.get(reply.id);
    if (handler) {
      pending.delete(reply.id);
      handler(reply);
    }
  };
  function call(method, params = {}) {
    const id = ++sequence;
    return new Promise((resolve, reject) => {
      const timeout = setTimeout(() => {
        pending.delete(id);
        reject(new Error("Browser command timed out: " + method));
      }, 8000);
      pending.set(id, (reply) => {
        clearTimeout(timeout);
        if (reply.error) reject(new Error(reply.error.message));
        else resolve(reply.result);
      });
      ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async function run(expression) {
    const data = await call("Runtime.evaluate", { expression, returnByValue: true });
    if (data.exceptionDetails) throw new Error(data.exceptionDetails.exception.description);
    return data.result.value;
  }
  const seen = (label) => waitFor(
    () => run("document.body.innerText.includes(" + JSON.stringify(label) + ")"), label);
  const click = (label, selector = "button") => waitFor(() => run(
    "(() => { const label = " + JSON.stringify(label) +
    "; const element = [...document.querySelectorAll(" + JSON.stringify(selector) +
    ")].find(node => node.innerText.trim() === label || node.innerText.trim().endsWith(' ' + label) || node.innerText.trim().endsWith('\\n' + label));" +
    " if (!element || element.disabled) return false; element.click(); return true; })()"
  ), label);
  async function fill(index, value) {
    await waitFor(() => run("document.querySelectorAll('[data-testid=stForm] input').length > " + index), "sign-in form field");
    await run("(() => { const field = document.querySelectorAll('[data-testid=stForm] input')[" +
      index + "]; field.focus(); field.select(); })()");
    await call("Input.insertText", { text: value });
    await run("document.activeElement.blur()");
  }
  return { seen, click, fill, run, call, close: () => ws.close() };
}

async function main() {
  let server, edgeProcess, browser;
  try {
    assert.ok(existsSync(edge), "Set MEDIPILOT_EDGE to the Microsoft Edge executable");
    const setup = spawnSync(python, ["-B", "-"], {
            env, input: "import os\nfrom agent import HospitalAgent\nfrom demo import load_demo\nfrom staff_auth import create_account\n" +
        "assert create_account('demo-staff', 'browser staff passphrase')\n" +
        "assert load_demo(HospitalAgent(os.environ['MEDIPILOT_DB_PATH']))['ok']\n",
      encoding: "utf8",
    });
    assert.equal(setup.status, 0, setup.stderr || String(setup.error));

    const appPort = await freePort();
    const edgePort = await freePort();
    const url = "http://127.0.0.1:" + appPort;
    server = spawn(python, ["-B", "-m", "streamlit", "run", "app.py",
      "--server.headless", "true", "--server.port", String(appPort)], { env, windowsHide: true });
    server.stderr.on("data", (data) => process.stderr.write(data));
    await waitFor(async () => (await fetch(url + "/_stcore/health")).ok, "Streamlit health");
    edgeProcess = spawn(edge, ["--headless=new", "--disable-gpu", "--no-first-run",
      "--remote-debugging-port=" + edgePort, "--user-data-dir=" + path.join(directory, "edge"), url],
    { windowsHide: true, stdio: "ignore" });
    browser = await connectBrowser(edgePort, url);
    const { seen, click, fill, run } = browser;
    async function press(expression, label) {
      const [x, y] = await waitFor(() => run(
        "(() => { const node = " + expression + "; if (!node) return null;" +
        " node.scrollIntoView({block: 'center', behavior: 'instant'}); const rect = node.getBoundingClientRect(); return [rect.x + rect.width / 2, rect.y + rect.height / 2]; })()"
      ), label);
      await browser.call("Input.dispatchMouseEvent", {type: "mousePressed", x, y, button: "left", clickCount: 1});
      await browser.call("Input.dispatchMouseEvent", {type: "mouseReleased", x, y, button: "left", clickCount: 1});
    }

    async function chooseStaffRole(role) {
      await seen("Staff role");
      const current = await run("document.querySelector('input[aria-label=\"Staff role\"]')?.value");
      if (current === role) return;
      await press("document.querySelector('[data-testid=stSelectbox] button[aria-haspopup=listbox]')", "Staff role dropdown");
      await press("[...document.querySelectorAll('[role=option]')].find(node => node.innerText.trim() === " +
        JSON.stringify(role) + ")", role);
      await waitFor(() => run("document.querySelector('input[aria-label=\"Staff role\"]')?.value === " +
        JSON.stringify(role)), role + " selected");
    }

    async function submitStaffLogin(role, username, password, alreadyStaff = false) {
      if (!alreadyStaff) await click("Medical Staff");
      await chooseStaffRole(role);
      const formKey = "_"+ role.toLowerCase() + "_False-Sign-in";
      await waitFor(() => run("[...document.querySelectorAll('.stElementContainer')].some(node => " +
        "node.className.includes(" + JSON.stringify(formKey) + ") && node.querySelector('button'))"),
      role + " sign-in form");
      await fill(0, username);
      await fill(1, password);
      await click("Sign in");
    }

    async function signInStaff(role, username, password, alreadyStaff = false) {
      await submitStaffLogin(role, username, password, alreadyStaff);
      await seen(role + " Dashboard");
    }

    const adminPassword = "browser staff passphrase";
    const clinicalPassword = "browser clinical passphrase";
    await seen("Welcome back");
    await click("Medical Staff");
    await chooseStaffRole("Administrator");
    await click("Sign in as Demo Administrator");
    await seen("Demo mode");
    await seen("T003");
    await seen("Administrator Dashboard");
    await click("Sign out");
    await seen("Welcome back");
    await click("Medical Staff");
    await chooseStaffRole("Administrator");
    await click("Create an account");
    await seen("Medical Staff registration");
    await seen("Ask the authorized local operator");
    assert.equal(await run("document.querySelectorAll('[data-testid=stForm] input').length"), 0);
    await click("Back to sign in");
    await seen("Welcome back");
    await signInStaff("Administrator", "A0001", adminPassword, true);
    assert.equal(await run("document.body.innerText.includes('Load fictional demo')"), false);
    await seen("T003");
    await click("Agent Simulation Lab", "label");
    await seen("Initial environment");
    await click("Next event");
    await seen("Inference trace from this event");
    await click("Sign out");

    await seen("Welcome back");
    await click("Medical Staff");
    const applications = [
      ["Doctor", "D0001", "Specialization", "demo-doctor"],
      ["Nurse", "N0001", "Department", "demo-nurse"],
      ["Nurse", "N0002", "Department", "denied-nurse"],
    ];
    for (const [role, assignedId, field, username] of applications) {
      await chooseStaffRole(role);
      await click("Create an account");
      await seen(role + " registration");
      await seen(field);
      const inputs = ["Demo " + role, "General Medicine", username, clinicalPassword, clinicalPassword];
      for (let i = 0; i < inputs.length; i++) await fill(i, inputs[i]);
      await click("Request " + role.toLowerCase() + " account");
      await seen("Your staff ID is " + assignedId);
      await click("Back to sign in");
      await seen("Welcome back");
      await fill(0, username);
      await fill(1, clinicalPassword);
      await click("Sign in");
      await seen("Sign-in unsuccessful.");
    }

    await browser.call("Page.reload", {ignoreCache: true});
    await waitFor(() => run("document.readyState === 'complete' && document.body.innerText.includes('Welcome back') && !document.body.innerText.includes('Staff role')"), "new sign-in session");
    await signInStaff("Administrator", "demo-staff", adminPassword);
    await click("Staff approvals", "label");
    await click("Approve staff account");
    await seen("Staff account approved.");
    await waitFor(() => run("document.querySelector('input[aria-label=\"Pending staff account\"]')?.value.includes('N0001')"),
      "remaining nurse application");
    await click("Approve staff account");
    await waitFor(() => run("document.querySelector('input[aria-label=\"Pending staff account\"]')?.value.includes('N0002')"),
      "application selected for rejection");
    await click("Reject staff account");
    await seen("Staff application rejected.");
    await seen("No staff accounts are waiting");
    await click("Sign out");

    for (const role of ["Doctor", "Nurse"]) {
      await seen("Welcome back");
      await signInStaff(role, role === "Doctor" ? "D0001" : "N0001", clinicalPassword);
      if (role === "Doctor") {
        await click("Mark Myself Available");
        await seen("Mark Myself Unavailable");
        await click("Mark Myself Unavailable");
        await seen("Mark Myself Available");
      } else {
        assert.equal(await run("document.body.innerText.includes('My Availability')"), false);
      }
      assert.equal(await run("document.body.innerText.includes('Staff approvals')"), false);
      await click("Sign out");
    }

    await browser.call("Page.reload", {ignoreCache: true});
    await waitFor(() => run("document.readyState === 'complete' && document.body.innerText.includes('Welcome back') && !document.body.innerText.includes('Staff role')"), "new rejected-account sign-in session");
    await submitStaffLogin("Nurse", "denied-nurse", clinicalPassword);
    await seen("Sign-in unsuccessful.");
    assert.equal(await run("document.body.innerText.includes('Nurse Dashboard')"), false);
    await browser.call("Page.reload", {ignoreCache: true});
    await waitFor(() => run("document.readyState === 'complete' && document.body.innerText.includes('Welcome back') && !document.body.innerText.includes('Staff role')"), "new patient sign-in session");

    await seen("Welcome back");
    await click("Create an account");
    await seen("Create your patient account");
    await seen("Academic prototype");
    await seen("Return to sign-in");
    await browser.call("Emulation.setDeviceMetricsOverride", {width: 390, height: 680, deviceScaleFactor: 1, mobile: false});
    await pause(250);
    const layout = await run(`(() => {
      const card = document.querySelector(".st-key-access_shell");
      const brand = card.querySelector(".st-key-access_brand");
      const form = card.querySelector(".st-key-patient_signup");
      const footer = card.querySelector(".st-key-access_footer");
      footer.scrollIntoView({block: "end"});
      return [card.offsetWidth <= innerWidth, brand.getBoundingClientRect().bottom <= form.getBoundingClientRect().top,
              footer.getBoundingClientRect().bottom <= innerHeight + 1];
    })()`);
    assert.deepEqual(layout, [true, true, true]);
    await browser.call("Emulation.clearDeviceMetricsOverride");
    await click("Create patient account");
    await seen("Enter your full name.");
    await seen("Enter your date of birth.");
    await seen("Enter your contact number.");

    async function fillPatientText(index, value) {
      await run("(() => { const input = document.querySelectorAll('.st-key-patient_signup [data-testid=stTextInput] input')[" +
        index + "]; input.focus(); input.select(); })()");
      await browser.call("Input.insertText", {text: value});
      await run("document.activeElement.blur()");
    }
    await fillPatientText(0, "Synthetic Browser Patient");
    for (const [part, digits] of [["year", "2000"], ["month", "06"], ["day", "15"]]) {
      await run("document.querySelector('[data-testid=stDateInput] [data-type=" + part + "]').focus()");
      for (const digit of digits) await browser.call("Input.insertText", {text: digit});
    }
    await waitFor(() => run("document.querySelector('[data-testid=stDateInput] input[type=date]')?.value === '2000-06-15'"),
      "synthetic date of birth");
    await fillPatientText(1, "+94 70 000 0000");
    await fillPatientText(2, "demo-patient");
    await fillPatientText(3, "browser patient passphrase");
    await fillPatientText(4, "browser patient passphrase");
    await click("Create patient account");
    await seen("Your patient ID is P0005");
    assert.equal(await run("document.body.innerText.includes('Agent Control Center')"), false);
    await click("Clinic Appointments");
    await seen("no clinic referral or follow-up ready for scheduling");
    assert.equal(await run("document.body.innerText.includes('Find a Doctor')"), false);
    await click("AI Assistant");
    await click("How long is my wait?");
    await seen("when hospital staff check you in");
    assert.equal(await run("document.body.innerText.includes('T005')"), false);
    await click("Sign out");

    await seen("Welcome back");
    await signInStaff("Nurse", "N0001", clinicalPassword);
    await click("Patient & Queue", "label");
    await seen("Confirm hospital check-in");
    await press("[...document.querySelectorAll('[data-testid=stCheckbox] label')].find(node => node.innerText.includes('I confirm the patient has arrived'))", "registered patient arrival confirmation");
    await waitFor(() => run("document.querySelector('[data-testid=stCheckbox] input')?.checked"), "confirmed hospital arrival");
    await click("Confirm hospital check-in");
    await seen("Patient P0005 checked in. Token T005 issued.");
    await click("Sign out");

    // The AppTest covers the staff referral form. Seed the referral for this browser flow.
    const referral = spawnSync(python, ["-B", "-"], {
      env,
      input: "import os\nfrom agent import HospitalAgent\n" +
        "agent = HospitalAgent(os.environ['MEDIPILOT_DB_PATH'])\n" +
        "patient = next(p for p in agent.snapshot()['patients'] if p['assigned_id'] == 'P0005')\n" +
        "assert agent.dispatch('authorize_clinic', patient_id=patient['id'], specialty='General Medicine')['ok']\n",
      encoding: "utf8",
    });
    assert.equal(referral.status, 0, referral.stderr || String(referral.error));

    await seen("Welcome back");
    await fill(0, "P0005");
    await fill(1, "browser patient passphrase");
    await click("Sign in");
    await seen("T005");
    await click("AI Assistant");
    await click("How long is my wait?");
    await seen("Your token is T005");
    await click("Clinic Appointments");
    await click("Check clinic slots");
    await seen("Eligible clinic slots");
    await click("Confirm clinic request");
    await seen("Request sent to Hospital Staff");
    await click("Sign out");

    await seen("Welcome back");
    await signInStaff("Administrator", "demo-staff", adminPassword);
    await click("Appointments", "label");
    await seen("Patient appointment requests");
    await click("Approve and book");
    await seen("Appointment confirmed.");
    await click("Sign out");

    await seen("Welcome back");
    await fill(0, "demo-patient");
    await fill(1, "browser patient passphrase");
    await click("Sign in");
    await seen("T005");
    await click("Clinic Appointments");
    await seen("Booking history");
    await seen("Requests");
    await click("AI Assistant");
    await click("What is my next booking?");
    await seen("Your next booking is APT");
    await click("My Queue");
    await seen("My Queue");
    await seen("Your queue token");
    await click("Notifications");
    await seen("Mark all as read");
    await click("Mark all as read");
    await waitFor(() => run("![...document.querySelectorAll('button')].some(node => node.innerText.trim() === 'Mark all as read')"), "read notifications");
    await click("My Profile");
    await seen("Permanent Patient ID");
    await fill(0, "Updated Synthetic Patient");
    await click("Save profile");
    await seen("Profile updated.");
    await seen("Updated Synthetic Patient");
    await click("Sign out");
    await seen("Welcome back");
    console.log("Browser smoke passed for Administrator, Doctor, Nurse and Patient.");
  } finally {
    if (browser) browser.close();
    if (edgeProcess) edgeProcess.kill();
    if (server) server.kill();
    await pause(400);
    const resolved = realpathSync(directory);
    if (path.dirname(resolved) === root && path.basename(resolved).startsWith("medipilot-roles-")) {
      try {
        rmSync(resolved, { recursive: true, maxRetries: 5, retryDelay: 100 });
      } catch (error) {
        console.warn("Temporary browser data could not be removed:", error.message);
      }
    }
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

