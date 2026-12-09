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

function init() {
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
