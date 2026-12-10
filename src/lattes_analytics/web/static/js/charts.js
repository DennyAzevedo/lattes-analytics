// Inicialização dos gráficos (LAT-06.2) com Chart.js local (static/vendor/chartjs).
// Cada <canvas data-chart> traz a especificação gerada no servidor a partir das mesmas linhas
// da tabela correspondente; aqui só há apresentação (cores, eixos, formatação pt-BR).

const PALETTE = {
  primary: "#1f5c99",
  teal: "#13777a",
  neutral: "#b7c0cc",
  warning: "#c98a1b",
  danger: "#b03a3a",
  slate: "#5d7189",
};
// Séries agrupadas: azul, verde-petróleo e tons intermediários (consistentes entre páginas).
const SERIES = ["#1f5c99", "#13777a", "#7fa6cf", "#7dbdb5", "#3d4f66", "#c98a1b"];
const DOUGHNUT = ["#1f5c99", "#13777a", "#7fa6cf", "#7dbdb5", "#3d4f66", "#c98a1b"];
const LABEL_MAX = 42;
const number = new Intl.NumberFormat("pt-BR");
const charts = [];

function short(text) {
  const value = String(text);
  return value.length > LABEL_MAX ? `${value.slice(0, LABEL_MAX - 1)}…` : value;
}

function colorsFor(spec, index) {
  const tone = spec.datasets[index].tone;
  if (tone) return PALETTE[tone];
  const base = spec.datasets.length > 1 ? SERIES[index % SERIES.length] : PALETTE.primary;
  if (spec.datasets.length > 1) return base;
  // Série única: categorias "não informado/indeterminado" em cinza, divergências em âmbar.
  return spec.tones.map((tone) => (tone === "base" ? base : PALETTE[tone]));
}

function sizeBox(box, spec) {
  if (spec.type === "doughnut") {
    box.style.height = "260px";
  } else if (spec.horizontal) {
    const perRow = spec.stacked ? 26 : 18 + 12 * spec.datasets.length;
    box.style.height = `${Math.max(150, spec.labels.length * perRow + 60)}px`;
  } else {
    box.style.height = "280px";
  }
}

function options(spec) {
  const multi = spec.datasets.length > 1;
  const tooltip = {
    callbacks: {
      title: (items) => (items.length ? String(items[0].label) : ""),
      label: (ctx) => {
        const raw = typeof ctx.raw === "number" ? ctx.raw : ctx.parsed;
        return ` ${ctx.dataset.label}: ${number.format(raw)}`;
      },
    },
  };
  const base = {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    devicePixelRatio: Math.max(window.devicePixelRatio || 1, 2),
    locale: "pt-BR",
    plugins: {
      legend: {
        display: multi || spec.type === "doughnut",
        position: "bottom",
        labels: { boxWidth: 12, boxHeight: 12 },
      },
      tooltip,
    },
  };
  if (spec.type === "doughnut") return { ...base, cutout: "58%" };
  const valueAxis = {
    beginAtZero: true, // eixo de valores sempre a partir de zero (não exagera diferenças)
    stacked: spec.stacked,
    ticks: { precision: 0, callback: (v) => number.format(v) },
    grid: { color: "rgba(31, 45, 61, 0.08)" },
  };
  const categoryAxis = {
    stacked: spec.stacked,
    grid: { display: false },
    ticks: {
      autoSkip: !spec.horizontal,
      callback(value) {
        return short(this.getLabelForValue(value));
      },
    },
  };
  return {
    ...base,
    indexAxis: spec.horizontal ? "y" : "x",
    scales: spec.horizontal
      ? { x: valueAxis, y: categoryAxis }
      : { x: categoryAxis, y: valueAxis },
  };
}

function build(canvas) {
  let spec;
  try {
    spec = JSON.parse(canvas.dataset.chart);
  } catch {
    return;
  }
  const box = canvas.parentElement;
  sizeBox(box, spec);
  const doughnut = spec.type === "doughnut";
  const datasets = spec.datasets.map((d, i) => ({
    label: d.label,
    data: d.data,
    backgroundColor: doughnut
      ? spec.tones.map((tone, j) => (tone === "base" ? DOUGHNUT[j % DOUGHNUT.length] : PALETTE[tone]))
      : colorsFor(spec, i),
    borderColor: doughnut ? "#ffffff" : undefined,
    borderWidth: doughnut ? 2 : 0,
    borderRadius: doughnut ? 0 : 3,
    maxBarThickness: 30,
  }));
  if (spec.type === "line") {
    datasets.forEach((d, i) => {
      d.borderColor = colorsFor(spec, i);
      d.backgroundColor = d.borderColor;
      d.borderWidth = 2;
      d.tension = 0;
    });
  }
  charts.push(new window.Chart(canvas, { type: spec.type, data: { labels: spec.labels, datasets }, options: options(spec) }));
}

export function initCharts() {
  const canvases = document.querySelectorAll("canvas[data-chart]");
  if (!canvases.length) return;
  if (!window.Chart) {
    // Sem a biblioteca: a tabela de dados de cada gráfico fica aberta (mesmos valores).
    document.querySelectorAll(".chart-card").forEach((card) => card.classList.add("chart-fallback"));
    document.querySelectorAll(".chart-card details.chart-data").forEach((d) => d.setAttribute("open", ""));
    return;
  }
  const style = getComputedStyle(document.body);
  window.Chart.defaults.font.family = style.fontFamily;
  window.Chart.defaults.font.size = 12;
  window.Chart.defaults.color = "#3b4a5c";
  canvases.forEach(build);
  // Impressão: redimensiona para a largura da página antes de imprimir e volta depois.
  window.addEventListener("beforeprint", () => charts.forEach((c) => c.resize()));
  window.addEventListener("afterprint", () => charts.forEach((c) => c.resize()));
}
