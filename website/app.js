const plans = {
  free: { name: "Free", monthly: 0, yearly: 0 },
  plus: { name: "Plus", monthly: 12, yearly: 9 },
  pro: { name: "Pro", monthly: 24, yearly: 18 },
};
const storageKey = "jobfit.website.plan.v1";
const dialog = document.querySelector("#plan-dialog");
const selectionStatus = document.querySelector("#selection-status");
const clearPlan = document.querySelector("#clear-plan");
let saved = readSelection();
let billing = saved?.billing ?? "monthly";
let pendingPlan = null;

function readSelection() {
  try {
    const item = JSON.parse(localStorage.getItem(storageKey));
    return item && Object.hasOwn(plans, item.plan) && ["monthly", "yearly"].includes(item.billing) ? item : null;
  } catch {
    return null;
  }
}

function persistSelection(value) {
  try {
    if (value) localStorage.setItem(storageKey, JSON.stringify(value));
    else localStorage.removeItem(storageKey);
    return true;
  } catch {
    return false;
  }
}

function renderPrices() {
  for (const card of document.querySelectorAll("[data-plan]")) {
    const plan = plans[card.dataset.plan];
    card.querySelector(".plan-price strong").textContent = "$" + plan[billing];
    card.querySelector(".plan-cycle").textContent = plan.monthly === 0 ? "Free in Demo Mode"
      : billing === "yearly" ? "$" + plan.yearly * 12 + " billed yearly · USD" : "Billed monthly · USD";
  }
  document.querySelector(`input[name="billing"][value="${billing}"]`).checked = true;
}

function renderSelection(persisted = true) {
  selectionStatus.textContent = saved
    ? `${plans[saved.plan].name} · ${plans[saved.plan].monthly === 0 ? "Free" : saved.billing + " billing"} ${persisted ? "saved on this device." : "selected for this session."}`
    : "Preview only. Saving a plan creates no account or payment.";
  clearPlan.hidden = !saved;
}

document.querySelector(".billing").addEventListener("change", (event) => {
  billing = event.target.value;
  renderPrices();
});

for (const button of document.querySelectorAll("[data-choice]")) {
  button.addEventListener("click", () => {
    pendingPlan = { plan: button.dataset.choice, billing };
    const plan = plans[pendingPlan.plan];
    document.querySelector("#dialog-title").textContent = plan.name + " plan";
    document.querySelector("#dialog-price").textContent = plan.monthly === 0 ? "Free · Demo Mode"
      : billing === "yearly" ? `USD $${plan.yearly * 12} per year` : `USD $${plan.monthly} per month`;
    dialog.returnValue = "";
    dialog.showModal();
  });
}

dialog.addEventListener("close", () => {
  if (dialog.returnValue === "confirm" && pendingPlan) {
    saved = pendingPlan;
    renderSelection(persistSelection(saved));
  }
  pendingPlan = null;
});

clearPlan.addEventListener("click", () => {
  saved = null;
  persistSelection(null);
  renderSelection();
});

renderPrices();
renderSelection();

const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
function selectTab(tab, focus = false) {
  for (const candidate of tabs) {
    const active = candidate === tab;
    candidate.setAttribute("aria-selected", String(active));
    candidate.tabIndex = active ? 0 : -1;
    document.getElementById(candidate.getAttribute("aria-controls")).hidden = !active;
  }
  if (focus) tab.focus();
}
for (const tab of tabs) {
  tab.addEventListener("click", () => selectTab(tab));
  tab.addEventListener("keydown", (event) => {
    if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const index = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
      : (tabs.indexOf(tab) + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
    selectTab(tabs[index], true);
  });
}

const demoQuestions = [
  "How would you validate a SQL join?",
  "How would you investigate a sudden drop in a weekly metric?",
  "Tell me about a time you explained a finding to a stakeholder.",
];
let demoIndex = 0;
document.querySelector("#demo-next").addEventListener("click", () => {
  demoIndex = (demoIndex + 1) % demoQuestions.length;
  document.querySelector("#demo-question").textContent = demoQuestions[demoIndex];
  document.querySelector("#demo-position").textContent = `Question ${demoIndex + 1} of ${demoQuestions.length}`;
  document.querySelector(".mock-feedback").hidden = demoIndex !== 0;
});
