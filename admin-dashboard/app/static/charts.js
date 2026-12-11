"use strict";

(() => {
  if (typeof Chart === "undefined") return;

  const colors = ["#59e0d0", "#51d88a", "#f5c451", "#ff8a65", "#a78bfa", "#94a3b8"];
  Chart.defaults.color = "#b8c7d1";
  Chart.defaults.borderColor = "rgba(148,163,184,.18)";
  const pragueDay = new Intl.DateTimeFormat("cs-CZ", { timeZone: "Europe/Prague", day: "2-digit", month: "2-digit" });
  const exportableCharts = [];

  const safeFilename = (value) => value.toLowerCase().normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const announce = (message) => {
    const status = document.getElementById("export-status");
    if (status) status.textContent = message;
  };
  const download = (href, filename, revoke = false) => {
    const link = document.createElement("a");
    link.href = href;
    link.download = filename;
    link.hidden = true;
    document.body.append(link);
    link.click();
    link.remove();
    if (revoke) window.setTimeout(() => URL.revokeObjectURL(href), 0);
  };
  const csvCell = (value) => `"${String(value ?? "").replaceAll('"', '""')}"`;
  const registerChart = (canvas, config, exportName) => {
    if (!canvas) return null;
    const chart = new Chart(canvas, config);
    exportableCharts.push({ chart, name: exportName });
    const button = document.createElement("button");
    button.type = "button";
    button.className = "chart-export-button";
    button.textContent = "Stáhnout PNG";
    button.setAttribute("aria-label", `Stáhnout graf ${exportName} jako PNG`);
    button.addEventListener("click", () => {
      download(chart.toBase64Image("image/png", 1), `${safeFilename(exportName)}.png`);
      announce(`Graf ${exportName} byl připraven ke stažení.`);
    });
    canvas.parentElement?.append(button);
    return chart;
  };
  const enableCsvExport = () => {
    const button = document.getElementById("export-view-csv");
    if (!button || !exportableCharts.length) return;
    button.disabled = false;
    button.addEventListener("click", () => {
      const rows = [["graf", "datum", "řada", "hodnota"]];
      exportableCharts.forEach(({ chart, name }) => {
        chart.data.datasets.forEach((dataset) => {
          chart.data.labels.forEach((label, index) => {
            const value = dataset.data[index];
            if (typeof value === "number" && Number.isFinite(value)) {
              rows.push([name, label, dataset.label, value]);
            }
          });
        });
      });
      const csv = `\uFEFF${rows.map((row) => row.map(csvCell).join(";")).join("\r\n")}`;
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
      download(url, `glucobite-dashboard-${new Date().toISOString().slice(0, 10)}.csv`, true);
      announce("CSV obsahuje pouze právě vykreslené, nepotlačené hodnoty.");
    });
  };

  const read = (id) => {
    const node = document.getElementById(id);
    if (!node) return null;
    try { return JSON.parse(node.textContent); } catch (_) { return null; }
  };

  const days = (series) => {
    const present = series.map((p) => p.as_of).filter(Boolean).sort();
    if (!present.length) return [];
    const out = [];
    let cursor = new Date(`${present[0].slice(0, 10)}T00:00:00Z`);
    const end = new Date(`${present[present.length - 1].slice(0, 10)}T00:00:00Z`);
    while (cursor <= end) {
      out.push(cursor.toISOString().slice(0, 10));
      cursor.setUTCDate(cursor.getUTCDate() + 1);
    }
    return out;
  };

  const values = (points, labels, key) => {
    const byDay = new Map(points.map((p) => [p.as_of.slice(0, 10), p[key]]));
    return labels.map((day) => byDay.has(day) ? byDay.get(day) : null);
  };

  const nested = (value, path) => path.reduce((current, key) => current == null ? null : current[key], value);
  // ⭐ POUZE `state === "ok"` SE KRESLÍ — všechno ostatní je MEZERA (`null`),
  // nikdy nula ani rovná čára (`spanGaps: false` níž to drží i vizuálně).
  //
  // ⭐ 2026-09-18 (práh k≥5 sundán, viz `admin_dashboard_service.K_THRESHOLD`):
  // dny, které dřív chodily jako `suppressed`, teď chodí jako `ok` ⇒ graf se
  // poprvé opravdu vykreslí. ⛔ Tenhle řádek se tím NEMĚNÍ a ⛔ ani měnit nemá:
  // je psaný POZITIVNĚ (kreslím jen to, co se prokazatelně ohlásilo jako ok),
  // takže `suppressed` (starší backend / vrácená suppression),
  // `not_instrumented` i `no_rows_in_window` dál zůstanou mezerou.
  // ⚠️ Co graf NEUMÍ říct: že bod ze dne s JEDNÍM uživatelem není medián
  // kohorty, ale hodnota toho člověka. To říká poznámka pod grafem
  // (`overview.html`, `anonymization.single_subject`).
  const sliceValues = (points, labels, slice, path) => {
    const byDay = new Map(points.map((point) => [point.as_of.slice(0, 10), point]));
    return labels.map((day) => {
      const point = byDay.get(day);
      if (!point || !point[slice] || point[slice].state !== "ok") return null;
      const value = nested(point[slice], path);
      return typeof value === "number" && Number.isFinite(value) ? value : null;
    });
  };

  const baseOptions = {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: "index", intersect: false },
    spanGaps: false,
    plugins: { legend: { position: "bottom" } },
    scales: { x: { grid: { display: false }, ticks: { callback(_value, index) { const raw = this.getLabelForValue(index); const date = new Date(`${raw}T00:00:00Z`); return Number.isNaN(date.getTime()) ? raw : pragueDay.format(date); } } } }
  };

  const shadow = read("shadow-history-data");
  if (Array.isArray(shadow) && shadow.length) {
    const labels = days(shadow);
    const line = (label, key, color, axis = "y") => ({ label, data: values(shadow, labels, key), borderColor: color, backgroundColor: color, yAxisID: axis, tension: .25, spanGaps: false });
    registerChart(document.getElementById("shadow-volume-chart"), { type: "line", data: { labels, datasets: [line("Pokusy", "attempt_count", colors[0]), line("Způsobilé", "eligible_attempt_count", colors[1]), line("Spárované", "paired_count", colors[2])] }, options: baseOptions }, "Model A objem");
    registerChart(document.getElementById("shadow-quality-chart"), { type: "line", data: { labels, datasets: [line("Dostupnost %", "availability_pct", colors[0]), line("MAE mmol/L", "mae_mmol", colors[3], "y1"), line("Pokrytí %", "interval_coverage_pct", colors[1]), line("p95 ms", "p95_latency_ms", colors[4], "y1")] }, options: { ...baseOptions, scales: { ...baseOptions.scales, y1: { position: "right", grid: { drawOnChartArea: false } } } } }, "Model A kvalita");
  }

  const ingest = read("ingest-history-data");
  if (Array.isArray(ingest) && ingest.length) {
    const allPoints = ingest.flatMap((s) => Array.isArray(s.points) ? s.points : []);
    const labels = days(allPoints);
    const datasets = ingest.filter((s) => Array.isArray(s.points)).map((s, i) => ({ label: s.source_key, data: values(s.points, labels, "reading_count"), borderColor: colors[i % colors.length], backgroundColor: colors[i % colors.length], tension: .2, spanGaps: false }));
    registerChart(document.getElementById("ingest-history-chart"), { type: "line", data: { labels, datasets }, options: baseOptions }, "Historie ingestů");
  }

  const accounts = read("accounts-history-data");
  if (Array.isArray(accounts) && accounts.length) {
    const labels = days(accounts);
    const dataset = (label, key, color) => ({ label, data: values(accounts, labels, key), borderColor: color, backgroundColor: color, tension: .2, spanGaps: false });
    registerChart(document.getElementById("accounts-history-chart"), { type: "line", data: { labels, datasets: [dataset("Celkem", "total", colors[0]), dataset("Aktivní", "active", colors[1]), dataset("Souhlasy", "consents_granted", colors[2])] }, options: baseOptions }, "Historie účtů");
  }

  const study = read("study-recruitment-data");
  if (Array.isArray(study) && study.length) {
    const labels = days(study);
    registerChart(document.getElementById("study-recruitment-chart"), {
      type: "bar",
      data: { labels, datasets: [
        { type: "bar", label: "Nové registrace", data: values(study, labels, "registered_count"), borderColor: colors[0], backgroundColor: "rgba(89,224,208,.35)", spanGaps: false },
        { type: "line", label: "Zapojeno kumulativně", data: values(study, labels, "cumulative_count"), borderColor: colors[2], backgroundColor: colors[2], tension: .2, spanGaps: false }
      ] },
      options: baseOptions
    }, "Nábor studie");
  }

  const aggregateHistory = read("shadow-aggregate-history-data");
  if (aggregateHistory && Array.isArray(aggregateHistory.series) && aggregateHistory.series.length) {
    const points = aggregateHistory.series;
    const labels = days(points);
    const dataset = (label, slice, path, color, dash = []) => ({ label, data: sliceValues(points, labels, slice, path), borderColor: color, backgroundColor: color, borderDash: dash, pointRadius: dash.length ? 1 : 3, tension: .22, spanGaps: false });
    registerChart(document.getElementById("rapid-mae-chart"), {
      type: "line",
      data: { labels, datasets: [
        dataset("Overall MAE medián", "overall", ["mae_mmol", "median"], colors[0]),
        dataset("Rapid MAE medián", "rapid_change", ["mae_mmol", "median"], colors[3]),
        dataset("Overall IQR dolní", "overall", ["mae_mmol", "iqr", 0], colors[0], [4, 4]),
        dataset("Overall IQR horní", "overall", ["mae_mmol", "iqr", 1], colors[0], [4, 4]),
        dataset("Rapid IQR dolní", "rapid_change", ["mae_mmol", "iqr", 0], colors[3], [4, 4]),
        dataset("Rapid IQR horní", "rapid_change", ["mae_mmol", "iqr", 1], colors[3], [4, 4])
      ] },
      options: baseOptions
    }, "Overall vs rapid MAE");
    registerChart(document.getElementById("rapid-coverage-chart"), {
      type: "line",
      data: { labels, datasets: [
        dataset("Overall coverage %", "overall", ["interval_coverage_pct", "median"], colors[1]),
        dataset("Rapid coverage %", "rapid_change", ["interval_coverage_pct", "median"], colors[4])
      ] },
      options: baseOptions
    }, "Overall vs rapid coverage");
    registerChart(document.getElementById("rapid-latency-chart"), {
      type: "line",
      data: { labels, datasets: [
        dataset("Overall p95 ms", "overall", ["latency_ms", "p95"], colors[2]),
        dataset("Rapid p95 ms", "rapid_change", ["latency_ms", "p95"], colors[3])
      ] },
      options: baseOptions
    }, "Overall vs rapid latence");
  }
  enableCsvExport();
})();

// EOF buffer for OneDrive integrity.
// ..............................................
// ..............................................
