"use strict";

// scanner.js provides the text-only element helpers shared by both views.
(() => {
  const view = byId("history-view");
  const rows = byId("history-rows");
  const status = byId("history-status");
  const refresh = byId("refresh-history");
  const previous = byId("previous-page");
  const next = byId("next-page");
  const dateFormat = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "medium" });
  let page = 1;
  let requestNumber = 0;

  async function read(url) {
    const response = await fetch(url, {
      mode: "same-origin", redirect: "error", cache: "no-store", signal: AbortSignal.timeout(15000)
    });
    if (!response.ok) throw new Error("History unavailable");
    return response.json();
  }

  function showStats(stats) {
    byId("total-scans").textContent = stats.total_scans;
    byId("high-count").textContent = stats.risk_counts.High;
    byId("critical-count").textContent = stats.risk_counts.Critical;
    const average = stats.average_processing_time_ms;
    byId("avg-duration").textContent = average === null ? "—" : average + " ms";
    byId("metrics").hidden = false;
  }

  async function expandScan(id, content) {
    content.textContent = "Loading indicators…";
    try {
      const scan = await read(view.dataset.list + "/" + id);
      const findings = scan.indicators.map(item => findingRow({
        rule: item.rule, explanation: item.description, points: item.points
      }));
      if (!findings.length) {
        content.textContent = "No indicators were recorded for this scan.";
        return;
      }
      const list = element("ul");
      list.append(...findings);
      content.replaceChildren(element("h3", "Detected indicators"), list);
    } catch {
      const retry = element("button", "Retry");
      retry.addEventListener("click", () => expandScan(id, content));
      content.replaceChildren("Could not load the indicators. ", retry);
    }
  }

  function cell(value, label) {
    const column = element("span");
    column.append(element("span", label + " ", "visually-hidden"), String(value));
    return column;
  }

  function historyRow(scan) {
    if (!Number.isSafeInteger(scan.id) || scan.id <= 0) throw new Error("Invalid scan ID");
    const row = element("details");
    const heading = element("summary", undefined, "history-grid");
    const date = element("time", dateFormat.format(new Date(scan.created_at)));
    date.dateTime = scan.created_at;
    const level = cell(scan.risk_level, "Risk level");
    level.className = "risk-badge";
    level.dataset.level = scan.risk_level;
    heading.append(
      cell("#" + scan.id, "Scan"), date, cell(scan.input_type, "Input"),
      cell(scan.risk_score + " / 100", "Score"), level,
      cell(scan.processing_time_ms + " ms", "Duration")
    );
    const content = element("div", undefined, "history-findings");
    content.setAttribute("role", "status");
    row.append(heading, content);
    row.addEventListener("toggle", () => {
      if (row.open && !content.hasChildNodes()) expandScan(scan.id, content);
    });
    return row;
  }

  async function loadHistory(target) {
    const current = ++requestNumber;
    refresh.disabled = true;
    status.hidden = false;
    status.textContent = "Loading scan history…";
    byId("history-content").hidden = true;
    byId("metrics").hidden = true;
    rows.replaceChildren();
    try {
      const [data, stats] = await Promise.all([
        read(view.dataset.list + "?page=" + target), read(view.dataset.stats)
      ]);
      if (current !== requestNumber) return;
      showStats(stats);
      if (!data.scans.length) {
        status.textContent = "No scans yet. Scan an email to see the first result here.";
        return;
      }
      rows.append(...data.scans.map(historyRow));
      page = data.page;
      const pages = Math.ceil(data.total / data.per_page);
      byId("page-info").textContent = "Page " + page + " of " + pages;
      previous.disabled = page <= 1;
      next.disabled = page >= pages;
      status.hidden = true;
      byId("history-content").hidden = false;
    } catch {
      if (current === requestNumber) {
        status.textContent = "Could not load scan history. Select Refresh to try again.";
      }
    } finally {
      if (current === requestNumber) refresh.disabled = false;
    }
  }

  function navigate() {
    const historyOpen = location.hash === "#history";
    view.hidden = !historyOpen;
    byId("scan-view").hidden = historyOpen;
    byId("history-link").setAttribute("aria-current", historyOpen ? "page" : "false");
    byId("scan-link").setAttribute("aria-current", historyOpen ? "false" : "page");
    document.title = historyOpen ? "PhishGuard | Scan history" : "PhishGuard | Phishing Detector";
    window.scrollTo(0, 0);
    if (historyOpen) loadHistory(1);
  }

  previous.addEventListener("click", () => loadHistory(page - 1));
  next.addEventListener("click", () => loadHistory(page + 1));
  refresh.addEventListener("click", () => loadHistory(1));
  window.addEventListener("hashchange", navigate);
  document.addEventListener("scan-saved", () => {
    if (!view.hidden) loadHistory(1);
  });
  navigate();
})();
