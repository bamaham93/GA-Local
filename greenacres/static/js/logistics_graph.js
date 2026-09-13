(function () {
  const root = document.querySelector("[data-logistics-graph]");
  if (!root) return;

  const graphEl = document.getElementById("logistics-graph");
  const statusEl = root.querySelector("[data-logistics-status]");
  const dataUrl = root.dataset.dataUrl;
  let cy = null;
  let lastPayload = { nodes: [], edges: [], summary: {} };
  let pendingRequest = null;
  let requestToken = 0;
  const flowEdgeTypes = new Set([
    "assigned_to_load",
    "scheduled_for_pickup",
    "received_on_load",
    "located_at_store",
    "in_lot_zone",
    "part_of"
  ]);

  const style = [
    {
      selector: "node",
      style: {
        "background-color": "#475569",
        "border-color": "#1e293b",
        "border-width": 1,
        color: "#0f172a",
        label: "data(label)",
        "font-size": 11,
        "text-wrap": "wrap",
        "text-max-width": 90,
        "text-valign": "bottom",
        "text-margin-y": 8,
        width: 34,
        height: 34
      }
    },
    { selector: "node[type = 'truck_load']", style: { shape: "round-rectangle", "background-color": "#14532d", width: 70, height: 36, color: "#052e16" } },
    { selector: "node[type = 'shed']", style: { shape: "rectangle", "background-color": "#2563eb" } },
    { selector: "node[type = 'shade_structure']", style: { shape: "diamond", "background-color": "#0f766e" } },
    { selector: "node[type = 'extra_load_item']", style: { shape: "ellipse", "background-color": "#7c3aed" } },
    { selector: "node[type = 'shed_shipment_part']", style: { shape: "tag", "background-color": "#6366f1" } },
    { selector: "node[type = 'store']", style: { shape: "round-rectangle", "background-color": "#f59e0b", width: 52, height: 30 } },
    { selector: "node[type = 'customer']", style: { shape: "round-hexagon", "background-color": "#0284c7" } },
    { selector: "node[type = 'date']", style: { shape: "round-rectangle", "background-color": "#64748b", width: 78, height: 30 } },
    { selector: "node[type = 'lot_zone']", style: { shape: "barrel", "background-color": "#16a34a" } },
    { selector: "node[type = 'lot_move']", style: { shape: "vee", "background-color": "#d97706" } },
    { selector: "node[type = 'warning']", style: { shape: "triangle", "background-color": "#f97316", width: 28, height: 28 } },
    { selector: "node[severity = 'warning']", style: { "border-color": "#f59e0b", "border-width": 4 } },
    { selector: "node[severity = 'danger']", style: { "border-color": "#dc2626", "border-width": 5 } },
    { selector: "node[critical_path_open > 0]", style: { "border-style": "double", "border-width": 6 } },
    {
      selector: "edge",
      style: {
        width: 2,
        "line-color": "#94a3b8",
        "target-arrow-color": "#94a3b8",
        "target-arrow-shape": "triangle",
        "curve-style": "bezier",
        label: "data(label)",
        "font-size": 9,
        color: "#475569",
        "text-background-color": "#f8fafc",
        "text-background-opacity": .8,
        "text-background-padding": 2
      }
    },
    { selector: "edge[type = 'warning']", style: { "line-color": "#dc2626", "target-arrow-color": "#dc2626", width: 3 } },
    { selector: "edge[type = 'assigned_to_load']", style: { "line-color": "#2563eb", "target-arrow-color": "#2563eb" } },
    { selector: "edge[type = 'located_at_store']", style: { "line-color": "#f59e0b", "target-arrow-color": "#f59e0b" } },
    { selector: "edge[type = 'pending_customer_delivery']", style: { "line-color": "#0284c7", "target-arrow-color": "#0284c7" } },
    { selector: "edge[type = 'scheduled_for_pickup'], edge[type = 'received_on_load']", style: { "line-color": "#64748b", "target-arrow-color": "#64748b" } }
  ];

  function filterValues() {
    const params = new URLSearchParams();
    root.querySelectorAll("[data-filter]").forEach((control) => {
      const key = control.dataset.filter;
      if (key === "mode") return;
      if (control.type === "checkbox") {
        if (control.checked) params.set(key, "1");
      } else if (control.value) {
        params.set(key, control.value);
      }
    });
    return params;
  }

  function activeMode() {
    return root.querySelector("[data-filter='mode']").value;
  }

  function layoutValue(name) {
    const control = root.querySelector(`[data-layout-control='${name}']`);
    if (!control) return null;
    if (control.type === "checkbox") return control.checked;
    return Number(control.value);
  }

  function layoutForMode() {
    const mode = activeMode();
    const spacing = layoutValue("spacing") || 1.5;
    const repulsion = layoutValue("repulsion") || 9000;
    const edgeLength = layoutValue("edgeLength") || 130;
    if (mode === "workload") {
      return { name: "breadthfirst", directed: true, spacingFactor: spacing, animate: false, padding: 55 };
    }
    if (mode === "location") {
      return {
        name: "cose",
        animate: false,
        fit: true,
        padding: 55,
        nodeRepulsion: repulsion,
        idealEdgeLength: edgeLength,
        nodeOverlap: 18,
        gravity: .35,
        componentSpacing: 80
      };
    }
    return {
      name: "breadthfirst",
      directed: true,
      spacingFactor: spacing,
      animate: false,
      padding: 55,
      roots: "[type = 'warning']"
    };
  }

  function toElements(payload) {
    const viewPayload = payloadForMode(payload);
    const nodes = viewPayload.nodes.map((node) => ({
      data: Object.assign({}, node, {
        critical_path_open: node.metadata ? node.metadata.critical_path_open || 0 : 0
      })
    }));
    const edges = viewPayload.edges.map((edge) => ({ data: edge }));
    return nodes.concat(edges);
  }

  function payloadForMode(payload) {
    const mode = activeMode();
    if (mode === "bottlenecks") return bottleneckPayload(payload);
    if (mode === "location") return flowPayload(payload, true);
    if (mode === "workload") return workloadPayload(payload);
    return payload;
  }

  function bottleneckPayload(payload) {
    const nodeById = new Map(payload.nodes.map((node) => [node.id, node]));
    const warningIds = new Set(
      payload.nodes
        .filter((node) => node.type === "warning" || node.severity === "danger")
        .map((node) => node.id)
    );
    const included = new Set(warningIds);
    const edges = payload.edges.filter((edge) => {
      const keep = warningIds.has(edge.source) || warningIds.has(edge.target);
      if (keep) {
        included.add(edge.source);
        included.add(edge.target);
      }
      return keep;
    });
    return {
      nodes: Array.from(included).map((id) => nodeById.get(id)).filter(Boolean),
      edges
    };
  }

  function flowPayload(payload, includeLocations) {
    const nodeById = new Map(payload.nodes.map((node) => [node.id, node]));
    const included = new Set();
    const edges = payload.edges.filter((edge) => {
      if (!flowEdgeTypes.has(edge.type)) return false;
      if (!includeLocations && ["located_at_store", "in_lot_zone"].includes(edge.type)) return false;
      included.add(edge.source);
      included.add(edge.target);
      return true;
    });
    return {
      nodes: Array.from(included).map((id) => nodeById.get(id)).filter(Boolean),
      edges
    };
  }

  function workloadPayload(payload) {
    const nodeById = new Map(payload.nodes.map((node) => [node.id, node]));
    const included = new Set();
    const edges = payload.edges.filter((edge) => {
      if (!["assigned_to_load", "scheduled_for_pickup", "received_on_load"].includes(edge.type)) return false;
      included.add(edge.source);
      included.add(edge.target);
      return true;
    });
    return {
      nodes: Array.from(included).map((id) => nodeById.get(id)).filter(Boolean),
      edges
    };
  }

  function updateSummary(summary) {
    root.querySelectorAll("[data-summary]").forEach((el) => {
      el.textContent = summary[el.dataset.summary] || 0;
    });
  }

  function renderBurndown(payload) {
    const list = root.querySelector("[data-burndown-list]");
    if (!list) return;
    const rows = (payload.burndown || [])
      .filter((row) => row.total || row.open)
      .sort((a, b) => {
        if (!a.ship_date && b.ship_date) return -1;
        if (a.ship_date && !b.ship_date) return 1;
        return (a.ship_date || "").localeCompare(b.ship_date || "") || a.load_label.localeCompare(b.load_label);
      });
    if (!rows.length) {
      list.innerHTML = '<div class="list-group-item text-muted">No checklist items are tied to visible loads.</div>';
      return;
    }
    list.innerHTML = rows.map((row) => {
      const tone = row.open ? "warning" : "success";
      const shipDate = row.ship_date ? shortDate(row.ship_date) : "No ship date";
      return `
        <div class="list-group-item logistics-progress-row">
          <span>
            <strong>${row.load_label}</strong>
            <span class="d-block small text-muted">${shipDate}</span>
          </span>
          <span class="progress" role="progressbar" aria-valuenow="${row.percent_complete}" aria-valuemin="0" aria-valuemax="100">
            <span class="progress-bar bg-${tone}" style="width: ${row.percent_complete}%">${row.percent_complete}%</span>
          </span>
          <span class="small text-muted text-nowrap">${row.open} open / ${row.total} total</span>
        </div>
      `;
    }).join("");
  }

  function renderCriticalPath(payload) {
    const list = root.querySelector("[data-critical-path-list]");
    if (!list) return;
    const rows = payload.critical_path || [];
    if (!rows.length) {
      list.innerHTML = '<div class="list-group-item text-muted">No visible critical path work.</div>';
      return;
    }
    list.innerHTML = rows.slice(0, 30).map((row) => {
      const tone = row.severity === "danger" ? "danger" : "warning";
      const href = row.url ? ` href="${row.url}"` : "";
      return `
        <a class="list-group-item list-group-item-action logistics-critical-row" ${href}>
          <span>
            <span class="badge text-bg-${tone} me-2">${row.severity}</span>
            <strong>${row.label}</strong>
            <span class="d-block small text-muted">${row.type.replaceAll("_", " ")}${row.load_label ? ` · ${row.load_label}` : ""}</span>
          </span>
          <span>${row.reason}</span>
          <span class="small text-muted text-nowrap">${row.ship_date ? shortDate(row.ship_date) : "No ship date"}</span>
          <span class="small text-muted text-nowrap">${row.checklist_open} open</span>
        </a>
      `;
    }).join("");
  }

  function renderFallback(message) {
    setLoadingState(false);
    graphEl.innerHTML = `<div class="logistics-empty">${message}</div>`;
  }

  function skeletonRows(count) {
    return Array.from({ length: count }, (_, index) => `
      <div class="list-group-item logistics-skeleton-row" data-logistics-skeleton>
        <span class="logistics-skeleton logistics-skeleton-text ${index % 2 ? "short" : "medium"}"></span>
        <span class="logistics-skeleton logistics-skeleton-text"></span>
      </div>
    `).join("");
  }

  function renderPanelSkeletons() {
    const warningList = root.querySelector("[data-warning-list]");
    const burndownList = root.querySelector("[data-burndown-list]");
    const criticalPathList = root.querySelector("[data-critical-path-list]");
    if (warningList) warningList.innerHTML = skeletonRows(2);
    if (burndownList) burndownList.innerHTML = skeletonRows(2);
    if (criticalPathList) criticalPathList.innerHTML = skeletonRows(2);
  }

  function setLoadingState(isLoading) {
    root.classList.toggle("is-loading", isLoading);
  }

  function renderLoading() {
    setLoadingState(true);
    if (cy) {
      cy.destroy();
      cy = null;
    }
    graphEl.innerHTML = `
      <div class="logistics-skeleton-map" data-logistics-skeleton>
        <div class="logistics-skeleton-map-panel">
          <div class="logistics-skeleton logistics-skeleton-text medium mb-2"></div>
          <div class="logistics-skeleton logistics-skeleton-text"></div>
          <span class="visually-hidden">Logistics data is loading in the background.</span>
        </div>
      </div>
    `;
    renderPanelSkeletons();
  }

  function setStatus(message, state) {
    if (!statusEl) return;
    statusEl.classList.toggle("is-visible", Boolean(message));
    statusEl.classList.toggle("is-error", state === "error");
    statusEl.innerHTML = message || "";
  }

  function renderWarningList(payload) {
    const list = root.querySelector("[data-warning-list]");
    if (!list) return;
    const nodeById = new Map(payload.nodes.map((node) => [node.id, node]));
    const warningRows = payload.nodes
      .filter((node) => node.type === "warning")
      .map((warning) => {
        const targetEdge = payload.edges.find((edge) => edge.type === "warning" && edge.source === warning.id);
        const target = targetEdge ? nodeById.get(targetEdge.target) : null;
        return { warning, target, dateValue: bottleneckDate(target) };
      })
      .sort((a, b) => sortBottlenecks(a, b));
    if (!warningRows.length) {
      list.innerHTML = '<div class="list-group-item text-muted">No active bottlenecks in this view.</div>';
      return;
    }
    const datedRows = warningRows.filter((row) => row.dateValue);
    const dates = datedRows.map((row) => new Date(row.dateValue).getTime());
    const minDate = dates.length ? Math.min(...dates) : Date.now();
    const maxDate = dates.length ? Math.max(...dates) : minDate;
    list.innerHTML = warningRows.map(({ warning, target, dateValue }) => {
      const tone = warning.severity === "danger" ? "danger" : "warning";
      const targetLabel = target ? target.label : "Record";
      const targetType = target ? target.type.replaceAll("_", " ") : "";
      const href = target && target.url ? ` href="${target.url}"` : "";
      const dateLabel = dateValue ? shortDate(dateValue) : "No ship date";
      const offset = ganttOffset(dateValue, minDate, maxDate);
      return `
        <a class="list-group-item list-group-item-action logistics-gantt-row" ${href}>
          <span class="min-w-0">
            <span class="badge text-bg-${tone} me-2">${warning.severity}</span>
            ${warning.label}
            <span class="d-block small text-muted">${targetLabel}${targetType ? ` · ${targetType}` : ""}</span>
          </span>
          <span class="logistics-gantt-track" aria-hidden="true">
            <span class="logistics-gantt-bar ${tone}" style="margin-left: ${offset}%; width: ${dateValue ? 18 : 100}%;"></span>
          </span>
          <span class="small text-muted text-nowrap">${dateLabel}</span>
        </a>
      `;
    }).join("");
  }

  function bottleneckDate(target) {
    if (!target || !target.metadata) return "";
    return target.metadata.ship_date ||
      target.metadata.pickup_date ||
      target.metadata.estimated_delivery_date ||
      target.metadata.received_date ||
      target.metadata.order_date ||
      target.metadata.date ||
      "";
  }

  function sortBottlenecks(a, b) {
    const severitySort = severityRank(b.warning.severity) - severityRank(a.warning.severity);
    if (severitySort) return severitySort;
    if (!a.dateValue && b.dateValue) return -1;
    if (a.dateValue && !b.dateValue) return 1;
    if (a.dateValue && b.dateValue) return a.dateValue.localeCompare(b.dateValue);
    return a.warning.label.localeCompare(b.warning.label);
  }

  function severityRank(severity) {
    return severity === "danger" ? 2 : severity === "warning" ? 1 : 0;
  }

  function shortDate(value) {
    const date = new Date(`${value}T00:00:00`);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  function ganttOffset(value, minDate, maxDate) {
    if (!value) return 0;
    const current = new Date(`${value}T00:00:00`).getTime();
    if (Number.isNaN(current) || maxDate === minDate) return 0;
    return Math.max(0, Math.min(82, ((current - minDate) / (maxDate - minDate)) * 82));
  }

  function updateLabelVisibility() {
    if (!cy) return;
    const showLabels = layoutValue("showLabels");
    cy.style()
      .selector("node")
      .style("label", showLabels ? "data(label)" : "")
      .selector("edge")
      .style("label", showLabels ? "data(label)" : "")
      .update();
  }

  function renderGraph(payload) {
    setLoadingState(false);
    lastPayload = payload;
    updateSummary(payload.summary || {});
    renderWarningList(payload);
    renderBurndown(payload);
    renderCriticalPath(payload);
    if (!window.cytoscape) {
      renderFallback("Graph library did not load. Refresh once the network is available.");
      return;
    }
    const viewPayload = payloadForMode(payload);
    if (!viewPayload.nodes.length) {
      renderFallback("No matching logistics records.");
      return;
    }
    graphEl.innerHTML = "";
    cy = cytoscape({
      container: graphEl,
      elements: toElements(payload),
      style,
      layout: layoutForMode(),
      wheelSensitivity: .22
    });
    updateLabelVisibility();
    cy.on("tap", "node", function (event) {
      const url = event.target.data("url");
      if (url) window.location.href = url;
    });
  }

  function refreshGraph() {
    const token = ++requestToken;
    if (pendingRequest) pendingRequest.abort();
    pendingRequest = new AbortController();
    const params = filterValues();
    renderLoading();
    setStatus(
      '<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span><span>Loading graph data. You can keep using the app while this finishes.</span>',
      "loading"
    );
    fetch(`${dataUrl}?${params.toString()}`, {
        headers: { "Accept": "application/json" },
        signal: pendingRequest.signal
      })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((payload) => {
        if (token !== requestToken) return;
        pendingRequest = null;
        setStatus("");
        renderGraph(payload);
      })
      .catch((error) => {
        if (error.name === "AbortError" || token !== requestToken) return;
        pendingRequest = null;
        setStatus("Could not load logistics graph data.", "error");
        renderFallback("Could not load logistics graph data.");
      });
  }

  function resetFilters() {
    root.querySelectorAll("[data-filter]").forEach((control) => {
      if (control.dataset.filter === "mode") {
        control.value = "bottlenecks";
      } else if (control.type === "checkbox") {
        control.checked = false;
      } else {
        control.value = control.dataset.defaultValue || "";
      }
    });
    refreshGraph();
  }

  root.querySelector("[data-logistics-refresh]").addEventListener("click", refreshGraph);
  root.querySelector("[data-logistics-reset]").addEventListener("click", resetFilters);
  root.querySelectorAll("[data-filter]").forEach((control) => {
    control.addEventListener("change", () => {
      if (control.dataset.filter === "mode" && cy) {
        renderGraph(lastPayload);
        return;
      }
      refreshGraph();
    });
  });
  root.querySelectorAll("[data-layout-control]").forEach((control) => {
    control.addEventListener("input", () => {
      if (!cy) return;
      if (control.dataset.layoutControl === "showLabels") {
        updateLabelVisibility();
        return;
      }
      cy.layout(layoutForMode()).run();
    });
    control.addEventListener("change", () => {
      if (!cy) return;
      if (control.dataset.layoutControl === "showLabels") {
        updateLabelVisibility();
        return;
      }
      cy.layout(layoutForMode()).run();
    });
  });
  root.querySelector("[data-filter='customer']").addEventListener("keydown", (event) => {
    if (event.key === "Enter") refreshGraph();
  });

  window.addEventListener("beforeunload", () => {
    if (pendingRequest) pendingRequest.abort();
  });

  function scheduleInitialLoad() {
    if ("requestIdleCallback" in window) {
      window.requestIdleCallback(refreshGraph, { timeout: 1000 });
      return;
    }
    window.setTimeout(refreshGraph, 100);
  }

  if (document.readyState === "complete") {
    scheduleInitialLoad();
  } else {
    window.addEventListener("load", scheduleInitialLoad, { once: true });
  }
})();
