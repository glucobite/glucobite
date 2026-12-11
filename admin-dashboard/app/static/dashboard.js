"use strict";

(() => {
  const policyNode = document.getElementById("dashboard-policy");
  if (!policyNode) return;
  let rawPolicy;
  try { rawPolicy = JSON.parse(policyNode.textContent); } catch (_) { return; }
  const DASHBOARD_POLICY = Object.freeze({
    criticalStates: new Set(rawPolicy.criticalStates),
    warningStates: new Set(rawPolicy.warningStates),
    pairedWindowCriticalMax: rawPolicy.pairedWindowCriticalMax,
    shadowStallCycles: rawPolicy.shadowStallCycles,
    autoRefreshMs: rawPolicy.autoRefreshMs
  });
  const zone = "Europe/Prague";
  const dateTime = new Intl.DateTimeFormat("cs-CZ", {
    timeZone: zone,
    dateStyle: "medium",
    timeStyle: "medium"
  });

  document.querySelectorAll(".js-prague-time:not(.js-relative-time)").forEach((node) => {
    const parsed = new Date(node.dateTime);
    if (!Number.isNaN(parsed.getTime())) node.textContent = dateTime.format(parsed);
  });

  const zoneParts = new Intl.DateTimeFormat("cs-CZ", {
    timeZone: zone,
    timeZoneName: "short"
  }).formatToParts(new Date());
  const abbreviation = zoneParts.find((part) => part.type === "timeZoneName")?.value || zone;
  const zoneText = `časy: ${zone} (${abbreviation})`;
  [document.getElementById("timezone-label"), document.getElementById("footer-timezone")]
    .filter(Boolean)
    .forEach((node) => { node.textContent = zoneText; });

  const relativeNodes = [...document.querySelectorAll(".js-relative-time")];
  const updateRelative = () => relativeNodes.forEach((node) => {
    const seconds = Math.max(0, Math.floor((Date.now() - new Date(node.dateTime).getTime()) / 1000));
    if (seconds < 60) node.textContent = `před ${seconds} s`;
    else if (seconds < 3600) node.textContent = `před ${Math.floor(seconds / 60)} min`;
    else node.textContent = `před ${Math.floor(seconds / 3600)} h`;
  });
  updateRelative();
  window.setInterval(updateRelative, 1000);

  const toggle = document.getElementById("auto-refresh-toggle");
  if (toggle) {
    const key = "glucobite-dashboard-auto-refresh";
    toggle.checked = window.localStorage.getItem(key) === "on";
    let refreshTimer = null;
    const configure = () => {
      if (refreshTimer) window.clearInterval(refreshTimer);
      refreshTimer = toggle.checked ? window.setInterval(() => window.location.reload(), DASHBOARD_POLICY.autoRefreshMs) : null;
      window.localStorage.setItem(key, toggle.checked ? "on" : "off");
    };
    toggle.addEventListener("change", configure);
    configure();
  }

  document.querySelectorAll(".copy-command[data-copy-target]").forEach((button) => {
    button.addEventListener("click", async () => {
      const target = document.getElementById(button.dataset.copyTarget);
      if (!target || !navigator.clipboard) {
        button.textContent = "Označ text ručně";
        return;
      }
      try {
        await navigator.clipboard.writeText(target.textContent);
        button.textContent = "Zkopírováno";
      } catch (_) {
        button.textContent = "Označ text ručně";
      }
      window.setTimeout(() => { button.textContent = "Kopírovat"; }, 2500);
    });
  });

  const readJson = (id) => {
    const node = document.getElementById(id);
    if (!node) return null;
    try { return JSON.parse(node.textContent); } catch (_) { return null; }
  };

  const dated = (points) => points
    .filter((point) => point && point.as_of)
    .map((point) => ({ ...point, _date: new Date(`${point.as_of.slice(0, 10)}T12:00:00Z`) }))
    .filter((point) => !Number.isNaN(point._date.getTime()))
    .sort((a, b) => a._date - b._date);

  const splitWindows = (points, days) => {
    const rows = dated(points);
    if (!rows.length || !Number.isInteger(days) || days < 1) return null;
    const end = rows[rows.length - 1]._date;
    const currentStart = new Date(end); currentStart.setUTCDate(currentStart.getUTCDate() - (days - 1));
    const previousEnd = new Date(currentStart); previousEnd.setUTCDate(previousEnd.getUTCDate() - 1);
    const previousStart = new Date(previousEnd); previousStart.setUTCDate(previousStart.getUTCDate() - (days - 1));
    return {
      current: rows.filter((p) => p._date >= currentStart && p._date <= end),
      previous: rows.filter((p) => p._date >= previousStart && p._date <= previousEnd)
    };
  };

  // V5-D (SECOPS16, 26. 9. 2026): jen SKUTECNA cisla. Driv `Number(null)` = 0
  // proslo filtrem => chybejici MAE/latence = 0 => "-100 %" a zelena sipka,
  // chybejici paired_count = 0 => "Model A prestal parovat". Chybejici udaj
  // je NEZNALOST, ne nula (DK11).
  const finiteValues = (rows, key) => rows
    .map((row) => row[key])
    .filter((value) => typeof value === "number" && Number.isFinite(value));
  const mean = (values) => values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
  const metricDelta = (points, key, mode = "mean", days = 7) => {
    const windows = splitWindows(points, days);
    if (!windows) return null;
    const currentValues = finiteValues(windows.current, key);
    const previousValues = finiteValues(windows.previous, key);
    if (!currentValues.length || !previousValues.length) return null;
    const current = mode === "last" ? currentValues[currentValues.length - 1] : mean(currentValues);
    const previous = mode === "last" ? previousValues[previousValues.length - 1] : mean(previousValues);
    if (current === null || previous === null) return null;
    return { current, previous, absolute: current - previous, percent: previous === 0 ? null : ((current - previous) / Math.abs(previous)) * 100 };
  };

  const trendSources = {
    shadow: readJson("shadow-comparison-data"),
    accounts: readJson("accounts-comparison-data")
  };
  document.querySelectorAll(".delta-item").forEach((item) => {
    const panel = item.closest(".delta-panel");
    const days = Number(panel?.dataset.deltaDays);
    if (!panel || ![7, 30].includes(days)) return;
    const source = trendSources[item.dataset.trendSource];
    if (!Array.isArray(source)) return;
    const mode = item.dataset.trendSource === "accounts" ? "last" : "mean";
    const delta = metricDelta(source, item.dataset.trendKey, mode, days);
    if (!delta) return;
    const betterUp = item.dataset.trendBetter === "higher";
    const improved = delta.absolute === 0 ? null : (delta.absolute > 0) === betterUp;
    const arrow = delta.absolute > 0 ? "▲" : delta.absolute < 0 ? "▼" : "→";
    const absolute = `${delta.absolute >= 0 ? "+" : ""}${delta.absolute.toFixed(2)}`;
    const percent = delta.percent === null ? "" : ` · ${delta.percent >= 0 ? "+" : ""}${delta.percent.toFixed(1)} %`;
    const target = item.querySelector(".trend-result");
    target.textContent = `${arrow} ${absolute}${percent}`;
    target.classList.add(improved === true ? "trend-good" : improved === false ? "trend-warn" : "trend-neutral");
  });

  const alertSignals = [...document.querySelectorAll("[data-alert-state]")].map((node) => ({
    state: node.dataset.alertState,
    label: node.dataset.alertLabel || "komponenta"
  }));
  document.querySelectorAll(".status-badge").forEach((node) => {
    const stateClass = [...node.classList].find((name) => name.startsWith("state-"));
    if (stateClass) alertSignals.push({ state: stateClass.slice(6), label: node.getAttribute("aria-label") || "komponenta" });
  });
  const shadowComparison = trendSources.shadow;
  if (Array.isArray(shadowComparison)) {
    const paired = metricDelta(shadowComparison, "paired_count", "mean");
    const windows = splitWindows(shadowComparison, 7);
    const currentPaired = windows ? finiteValues(windows.current, "paired_count").reduce((a, b) => a + b, 0) : null;
    const previousPaired = windows ? finiteValues(windows.previous, "paired_count").reduce((a, b) => a + b, 0) : null;
    if (paired && currentPaired <= DASHBOARD_POLICY.pairedWindowCriticalMax && previousPaired > 0) {
      alertSignals.push({ state: "failed", label: "Model A přestal párovat" });
    }
  }

  const critical = alertSignals.find((signal) => DASHBOARD_POLICY.criticalStates.has(signal.state));
  const warning = alertSignals.find((signal) => DASHBOARD_POLICY.warningStates.has(signal.state));
  const platform = document.getElementById("platform-status");
  if (platform) {
    platform.className = `platform-status state-${critical ? "error" : warning ? "degraded" : "ok"}`;
    const heading = document.createElement("strong");
    const detail = document.createElement("span");
    heading.textContent = critical ? "❗ Kritický stav platformy" : warning ? "⚠️ Platforma vyžaduje pozornost" : "✅ Platforma je v pořádku";
    detail.textContent = critical?.label || warning?.label || "Žádný kritický ani varovný stav.";
    platform.replaceChildren(heading, detail);
  }
})();

// EOF buffer for OneDrive integrity.
// ..............................................
// ..............................................
