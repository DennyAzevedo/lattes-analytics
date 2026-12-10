import { initCharts } from "./charts.js";

// Atualiza a página quando uma importação em andamento termina (sem dependências externas).
const POLL_MS = 3000;

async function pollImportStatus(container) {
  try {
    const response = await fetch("/api/importacao/status", { headers: { Accept: "application/json" } });
    if (!response.ok) return;
    const status = await response.json();
    if (!status.running) {
      window.location.assign("/");
      return;
    }
  } catch {
    // Falha transitória: tenta novamente no próximo ciclo.
  }
  window.setTimeout(() => pollImportStatus(container), POLL_MS);
}

// Impressão pelo mecanismo nativo do navegador (sem inline script, compatível com a CSP).
function initPrint() {
  document.querySelectorAll("[data-print]").forEach((button) => {
    button.addEventListener("click", () => window.print());
  });
}

// Editar os anos seleciona "Período personalizado" (o servidor só usa os anos nesse caso).
function initPeriod() {
  const select = document.querySelector("[data-period-select]");
  if (!select) return;
  document.querySelectorAll("[data-period-year]").forEach((input) => {
    input.addEventListener("input", () => {
      select.value = "personalizado";
    });
  });
}

// Perfis em abas: a navegação de paginação (âncora #tabela-*) reabre a aba que contém a tabela.
function initTabs() {
  const hash = window.location.hash;
  if (!hash || !window.bootstrap) return;
  const target = document.getElementById(hash.slice(1));
  const pane = target && target.closest(".tab-pane");
  if (!pane) return;
  const trigger = document.querySelector(`[data-bs-target="#${pane.id}"]`);
  if (trigger) {
    window.bootstrap.Tab.getOrCreateInstance(trigger).show();
    target.scrollIntoView();
  }
}

function init() {
  initPrint();
  initCharts();
  initTabs();
  initPeriod();
  const container = document.getElementById("import-status");
  const form = document.querySelector("[data-import-form]");
  if (form) {
    form.addEventListener("submit", () => {
      const button = form.querySelector("button");
      if (button) button.disabled = true;
    });
  }
  if (container && container.dataset.running === "true") {
    window.setTimeout(() => pollImportStatus(container), POLL_MS);
  }
}

init();
