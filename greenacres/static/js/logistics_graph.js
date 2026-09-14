(function () {
  const root = document.querySelector("[data-logistics-graph]");
  if (!root) return;

  const graphEl = document.getElementById("logistics-graph");
  const statusEl = root.querySelector("[data-logistics-status]");
  const orderResultsPanel = root.querySelector("[data-order-results-panel]");
  const orderResultsEl = root.querySelector("[data-order-results]");
  const orderResultsTitle = root.querySelector("[data-order-results-title]");
  const orderResultsCount = root.querySelector("[data-order-results-count]");
  const mapNote = root.querySelector("[data-map-note]");
  const dataUrl = root.dataset.dataUrl;
  let pendingRequest = null;
  let requestToken = 0;

  const mapWidth = 1200;
  const mapHeight = 640;
  const stageColors = {
    wish_list: "#64748b",
    ready_to_order: "#0ea5e9",
    at_vendor: "#8b5cf6",
    scheduled: "#f59e0b",
    in_transit: "#ef4444",
    at_facility: "#16a34a",
    completed: "#64748b"
  };
  const stagePriority = [
    "in_transit",
    "scheduled",
    "at_vendor",
    "ready_to_order",
    "wish_list",
    "at_facility",
    "completed"
  ];
  const continentalOutline = [
    [-124.7, 48.4], [-117, 49], [-104, 49], [-96, 49], [-89, 47.8],
    [-82, 46], [-75, 45], [-67, 47], [-69, 44], [-72, 42], [-74, 40],
    [-75.5, 37], [-78, 34], [-80.5, 32], [-80, 26], [-82, 25],
    [-84, 29], [-88, 30], [-90.5, 29], [-94, 29], [-97, 26],
    [-100, 29], [-106, 31], [-111, 31], [-114, 32], [-117, 32.5],
    [-120, 34], [-122, 37], [-124, 42]
  ];

  function filterValues() {
    const params = new URLSearchParams();
    root.querySelectorAll("[data-filter]").forEach((control) => {
      const key = control.dataset.filter;
      if (control.type === "checkbox") {
        if (control.checked) params.set(key, "1");
      } else if (control.value.trim()) {
        params.set(key, control.value.trim());
      }
    });
    return params;
  }

  function currentQuery() {
    return root.querySelector("[data-filter='q']").value.trim();
  }

  function project(longitude, latitude) {
    const x = 34 + ((longitude + 125) / 59) * (mapWidth - 68);
    const y = 34 + ((50 - latitude) / 26) * (mapHeight - 68);
    return { x, y };
  }

  function positionLocations(locations) {
    const positions = new Map();
    const occupied = [];
    locations
      .filter((location) => location.latitude !== null && location.longitude !== null)
      .sort((a, b) => a.longitude - b.longitude || b.latitude - a.latitude || a.label.localeCompare(b.label))
      .forEach((location) => {
      if (location.latitude === null || location.longitude === null) return;
      const raw = project(location.longitude, location.latitude);
      let point = { x: raw.x, y: raw.y };
      const isClear = (candidate) => occupied.every((other) => Math.hypot(candidate.x - other.x, candidate.y - other.y) >= 76);
      for (let attempt = 0; attempt < 64 && !isClear(point); attempt += 1) {
        const ring = Math.floor(attempt / 10) + 1;
        const angle = attempt * 2.4;
        const radius = ring * 48;
        point = {
          x: Math.max(55, Math.min(mapWidth - 55, raw.x + Math.cos(angle) * radius)),
          y: Math.max(55, Math.min(mapHeight - 55, raw.y + Math.sin(angle) * radius))
        };
      }
      occupied.push(point);
      positions.set(location.id, {
        x: point.x,
        y: point.y,
        rawX: raw.x,
        rawY: raw.y
      });
      });
    return positions;
  }

  function mapPath(points) {
    return points.map(([longitude, latitude], index) => {
      const point = project(longitude, latitude);
      return `${index ? "L" : "M"}${point.x.toFixed(1)},${point.y.toFixed(1)}`;
    }).join(" ") + " Z";
  }

  function curvedRoute(source, target) {
    const dx = target.x - source.x;
    const dy = target.y - source.y;
    const distance = Math.hypot(dx, dy) || 1;
    const curve = Math.min(68, Math.max(18, distance * .14));
    const midX = (source.x + target.x) / 2 - (dy / distance) * curve;
    const midY = (source.y + target.y) / 2 + (dx / distance) * curve;
    return {
      path: `M${source.x.toFixed(1)},${source.y.toFixed(1)} Q${midX.toFixed(1)},${midY.toFixed(1)} ${target.x.toFixed(1)},${target.y.toFixed(1)}`,
      labelX: midX,
      labelY: midY
    };
  }

  function dominantStage(route) {
    return stagePriority.find((stage) => (route.stage_counts[stage] || 0) > 0) || "at_vendor";
  }

  function currentLocationIds(flow) {
    if (!currentQuery()) return new Set();
    const ids = new Set();
    flow.orders.forEach((order) => {
      order.route_paths.forEach((path) => {
        if (["at_vendor", "scheduled"].includes(order.stage) && path.length) ids.add(path[0]);
        if (["at_facility", "completed"].includes(order.stage) && path.length) ids.add(path[path.length - 1]);
      });
    });
    return ids;
  }

  function renderFlowMap(payload) {
    const flow = payload.flow_map || { locations: [], routes: [], orders: [], unmapped_locations: [] };
    const locations = flow.locations || [];
    const locationById = new Map(locations.map((location) => [location.id, location]));
    const positions = positionLocations(locations);
    const mappedRoutes = (flow.routes || []).filter((route) => positions.has(route.source) && positions.has(route.target));
    const mappedLocations = locations.filter((location) => positions.has(location.id));
    const currentIds = currentLocationIds(flow);

    if (!mappedLocations.length) {
      graphEl.innerHTML = `
        <div class="logistics-map-empty">
          <div>
            <strong class="d-block text-dark mb-2">Map locations need setup</strong>
            Add latitude and longitude to vendors and stores in Admin. Order status details remain available below.
          </div>
        </div>`;
      updateMapNote(flow);
      return;
    }

    const gridLines = [-120, -110, -100, -90, -80, -70].map((longitude) => {
      const start = project(longitude, 49);
      const end = project(longitude, 25);
      return `<line class="logistics-map-grid" x1="${start.x}" y1="${start.y}" x2="${end.x}" y2="${end.y}"></line>`;
    }).join("") + [30, 35, 40, 45].map((latitude) => {
      const start = project(-124, latitude);
      const end = project(-68, latitude);
      return `<line class="logistics-map-grid" x1="${start.x}" y1="${start.y}" x2="${end.x}" y2="${end.y}"></line>`;
    }).join("");

    const routeMarkup = mappedRoutes.map((route) => {
      const stage = dominantStage(route);
      const curve = curvedRoute(positions.get(route.source), positions.get(route.target));
      const source = locationById.get(route.source);
      const target = locationById.get(route.target);
      const label = `${source.label} to ${target.label}: ${route.count} current record${route.count === 1 ? "" : "s"}`;
      const width = Math.min(13, 2.4 + Math.log2(route.count + 1) * 2.1);
      return `
        <g class="logistics-map-route-group" data-route-id="${escapeHtml(route.id)}" tabindex="0" role="button" aria-label="${escapeHtml(label)}">
          <path class="logistics-map-route" d="${curve.path}" stroke="${stageColors[stage]}" stroke-width="${width}" marker-end="url(#arrow-${stage})"></path>
          <text class="logistics-map-route-label" x="${curve.labelX}" y="${curve.labelY - 7}" text-anchor="middle">${route.count}</text>
          <title>${escapeHtml(label)}</title>
        </g>`;
    }).join("");

    const nodeMarkup = mappedLocations.map((location) => {
      const point = positions.get(location.id);
      const radius = location.type === "hub" ? 12 : 9;
      const currentClass = currentIds.has(location.id) ? " is-current" : "";
      const subtitle = location.location ? ` (${location.location})` : "";
      const labelOnLeft = point.x > mapWidth - 210;
      const labelX = labelOnLeft ? -(radius + 6) : radius + 6;
      const labelAnchor = labelOnLeft ? "end" : "start";
      return `
        <g class="logistics-map-location ${escapeHtml(location.type)}${currentClass}" data-location-id="${escapeHtml(location.id)}" transform="translate(${point.x},${point.y})" tabindex="0" role="button" aria-label="${escapeHtml(location.label + subtitle)}">
          ${point.rawX !== point.x || point.rawY !== point.y ? `<line x1="0" y1="0" x2="${point.rawX - point.x}" y2="${point.rawY - point.y}" stroke="#94a3b8" stroke-width="1"></line>` : ""}
          <circle r="${radius}"></circle>
          <text x="${labelX}" y="4" text-anchor="${labelAnchor}">${escapeHtml(location.label)}</text>
          <title>${escapeHtml(location.label + subtitle)}</title>
        </g>`;
    }).join("");

    const markers = Object.entries(stageColors).map(([stage, color]) => `
      <marker id="arrow-${stage}" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto" markerUnits="userSpaceOnUse">
        <path d="M0,0 L0,6 L7,3 z" fill="${color}"></path>
      </marker>`).join("");

    graphEl.innerHTML = `
      <svg class="logistics-map-svg" viewBox="0 0 ${mapWidth} ${mapHeight}" role="img" aria-label="Current vendor, hub, and CrossCut facility flow map">
        <defs>${markers}</defs>
        <path class="logistics-map-outline" d="${mapPath(continentalOutline)}"></path>
        ${gridLines}
        ${routeMarkup}
        ${nodeMarkup}
      </svg>`;
    bindMapInteractions(flow);
    updateMapNote(flow);
  }

  function bindMapInteractions(flow) {
    graphEl.querySelectorAll("[data-route-id]").forEach((element) => {
      const show = () => {
        const route = flow.routes.find((row) => row.id === element.dataset.routeId);
        const ids = new Set(route ? route.order_ids : []);
        renderOrderResults(flow.orders.filter((order) => ids.has(order.id)), "Orders on this route");
      };
      element.addEventListener("click", show);
      element.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") show();
      });
    });
    graphEl.querySelectorAll("[data-location-id]").forEach((element) => {
      const show = () => {
        const locationId = element.dataset.locationId;
        const orders = flow.orders.filter((order) => order.route_paths.some((path) => path.includes(locationId)));
        renderOrderResults(orders, "Orders through this location");
      };
      element.addEventListener("click", show);
      element.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") show();
      });
    });
  }

  function updateMapNote(flow) {
    const missing = flow.unmapped_locations || [];
    mapNote.textContent = missing.length
      ? `${missing.length} vendor or facility location${missing.length === 1 ? " needs" : "s need"} map coordinates in Admin. Locations shown are approximate.`
      : "Locations are approximate and managed in Admin.";
  }

  function updateSummary(summary) {
    root.querySelectorAll("[data-summary]").forEach((element) => {
      element.textContent = summary[element.dataset.summary] || 0;
    });
  }

  function renderOrderResults(orders, title) {
    const shouldShow = Boolean(currentQuery()) || Boolean(title);
    orderResultsPanel.classList.toggle("d-none", !shouldShow);
    if (!shouldShow) return;
    orderResultsTitle.textContent = title || "Where is my order?";
    orderResultsCount.textContent = `${orders.length} result${orders.length === 1 ? "" : "s"}`;
    if (!orders.length) {
      orderResultsEl.innerHTML = '<div class="list-group-item text-muted">No current CrossCut record matches that search.</div>';
      return;
    }
    orderResultsEl.innerHTML = orders.slice(0, 40).map((order) => {
      const tone = order.severity === "danger" ? "danger" : order.severity === "warning" ? "warning" : "secondary";
      const route = order.route_labels.length ? order.route_labels.join("; ") : "Route cannot be mapped until vendor and facility are assigned";
      const href = order.url ? ` href="${escapeHtml(order.url)}"` : "";
      return `
        <a class="list-group-item list-group-item-action logistics-order-result"${href}>
          <span>
            <strong class="d-block">${escapeHtml(order.label)}</strong>
            <span class="small text-muted">${escapeHtml(order.customer_code || "No customer code")} · ${escapeHtml(order.type.replaceAll("_", " "))}</span>
            <span class="badge text-bg-${tone} d-block mt-2">${escapeHtml(order.stage_label)}</span>
          </span>
          <span><span class="small text-muted d-block">Last known location</span><strong>${escapeHtml(order.last_known)}</strong><span class="small text-muted d-block mt-1">${escapeHtml(route)}</span></span>
          <span><span class="small text-muted d-block">Next expected movement</span>${escapeHtml(order.next_step)}${order.load_label ? `<span class="small text-muted d-block mt-1">${escapeHtml(order.load_label)}</span>` : ""}</span>
          <span class="text-nowrap">${order.checklist_open ? `<span class="badge text-bg-warning">${order.checklist_open} open tasks</span>` : '<span class="badge text-bg-success">No open tasks</span>'}</span>
        </a>`;
    }).join("");
  }

  function renderWarningList(payload) {
    const list = root.querySelector("[data-warning-list]");
    const nodeById = new Map(payload.nodes.map((node) => [node.id, node]));
    const rows = payload.nodes
      .filter((node) => node.type === "warning")
      .map((warning) => {
        const edge = payload.edges.find((candidate) => candidate.type === "warning" && candidate.source === warning.id);
        return { warning, target: edge ? nodeById.get(edge.target) : null };
      })
      .sort((a, b) => severityRank(b.warning.severity) - severityRank(a.warning.severity));
    if (!rows.length) {
      list.innerHTML = '<div class="list-group-item text-muted">No active bottlenecks in this view.</div>';
      return;
    }
    list.innerHTML = rows.slice(0, 80).map(({ warning, target }) => {
      const tone = warning.severity === "danger" ? "danger" : "warning";
      const href = target && target.url ? ` href="${escapeHtml(target.url)}"` : "";
      const date = bottleneckDate(target);
      return `
        <a class="list-group-item list-group-item-action logistics-gantt-row"${href}>
          <span><span class="badge text-bg-${tone} me-2">${escapeHtml(warning.severity)}</span>${escapeHtml(warning.label)}<span class="d-block small text-muted">${escapeHtml(target ? target.label : "Record")}</span></span>
          <span class="logistics-gantt-track"><span class="logistics-gantt-bar ${tone}" style="width:100%"></span></span>
          <span class="small text-muted text-nowrap">${escapeHtml(date ? shortDate(date) : "No ship date")}</span>
        </a>`;
    }).join("");
  }

  function renderBurndown(payload) {
    const list = root.querySelector("[data-burndown-list]");
    const rows = (payload.burndown || []).filter((row) => row.total || row.open);
    if (!rows.length) {
      list.innerHTML = '<div class="list-group-item text-muted">No checklist items are tied to visible loads.</div>';
      return;
    }
    list.innerHTML = rows.map((row) => `
      <div class="list-group-item logistics-progress-row">
        <span><strong>${escapeHtml(row.load_label)}</strong><span class="d-block small text-muted">${escapeHtml(row.ship_date ? shortDate(row.ship_date) : "No ship date")}</span></span>
        <span class="progress" role="progressbar" aria-valuenow="${row.percent_complete}" aria-valuemin="0" aria-valuemax="100"><span class="progress-bar bg-${row.open ? "warning" : "success"}" style="width:${row.percent_complete}%">${row.percent_complete}%</span></span>
        <span class="small text-muted text-nowrap">${row.open} open / ${row.total} total</span>
      </div>`).join("");
  }

  function renderCriticalPath(payload) {
    const list = root.querySelector("[data-critical-path-list]");
    const rows = payload.critical_path || [];
    if (!rows.length) {
      list.innerHTML = '<div class="list-group-item text-muted">No visible critical-path work.</div>';
      return;
    }
    list.innerHTML = rows.slice(0, 40).map((row) => {
      const tone = row.severity === "danger" ? "danger" : "warning";
      const href = row.url ? ` href="${escapeHtml(row.url)}"` : "";
      return `
        <a class="list-group-item list-group-item-action logistics-critical-row"${href}>
          <span><span class="badge text-bg-${tone} me-2">${escapeHtml(row.severity)}</span><strong>${escapeHtml(row.label)}</strong><span class="d-block small text-muted">${escapeHtml(row.type.replaceAll("_", " "))}${row.load_label ? ` · ${escapeHtml(row.load_label)}` : ""}</span></span>
          <span>${escapeHtml(row.reason)}</span>
          <span class="small text-muted text-nowrap">${escapeHtml(row.ship_date ? shortDate(row.ship_date) : "No ship date")}</span>
          <span class="small text-muted text-nowrap">${row.checklist_open} open</span>
        </a>`;
    }).join("");
  }

  function bottleneckDate(target) {
    if (!target || !target.metadata) return "";
    return target.metadata.ship_date || target.metadata.pickup_date || target.metadata.estimated_delivery_date || target.metadata.received_date || target.metadata.order_date || "";
  }

  function severityRank(severity) {
    return severity === "danger" ? 2 : severity === "warning" ? 1 : 0;
  }

  function shortDate(value) {
    const parsed = new Date(`${value}T00:00:00`);
    if (Number.isNaN(parsed.getTime())) return value;
    return parsed.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function setLoadingState(isLoading) {
    root.classList.toggle("is-loading", isLoading);
  }

  function setStatus(message, state) {
    statusEl.classList.toggle("is-visible", Boolean(message));
    statusEl.classList.toggle("is-error", state === "error");
    statusEl.innerHTML = message || "";
  }

  function skeletonRows(count) {
    return Array.from({ length: count }, () => '<div class="list-group-item logistics-skeleton-row"><span class="logistics-skeleton logistics-skeleton-text medium"></span><span class="logistics-skeleton logistics-skeleton-text"></span></div>').join("");
  }

  function renderLoading() {
    setLoadingState(true);
    graphEl.innerHTML = '<div class="logistics-skeleton-map" data-logistics-skeleton><div class="logistics-skeleton-map-panel"><div class="logistics-skeleton logistics-skeleton-text medium mb-2"></div><div class="logistics-skeleton logistics-skeleton-text"></div><span class="visually-hidden">Logistics data is loading in the background.</span></div></div>';
    root.querySelector("[data-warning-list]").innerHTML = skeletonRows(2);
    root.querySelector("[data-burndown-list]").innerHTML = skeletonRows(2);
    root.querySelector("[data-critical-path-list]").innerHTML = skeletonRows(2);
  }

  function renderDashboard(payload) {
    setLoadingState(false);
    const flow = payload.flow_map || { summary: {}, orders: [] };
    updateSummary(flow.summary || {});
    renderFlowMap(payload);
    renderOrderResults(flow.orders || [], "");
    renderWarningList(payload);
    renderBurndown(payload);
    renderCriticalPath(payload);
  }

  function refreshGraph() {
    const token = ++requestToken;
    if (pendingRequest) pendingRequest.abort();
    pendingRequest = new AbortController();
    renderLoading();
    setStatus('<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span><span>Locating current orders. You can keep using the app while this finishes.</span>', "loading");
    fetch(`${dataUrl}?${filterValues().toString()}`, {
      headers: { Accept: "application/json" },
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
        renderDashboard(payload);
      })
      .catch((error) => {
        if (error.name === "AbortError" || token !== requestToken) return;
        pendingRequest = null;
        setLoadingState(false);
        setStatus("Could not load current logistics data.", "error");
        graphEl.innerHTML = '<div class="logistics-map-empty">Could not load current logistics data.</div>';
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

  root.querySelectorAll("[data-logistics-refresh]").forEach((button) => button.addEventListener("click", refreshGraph));
  root.querySelector("[data-logistics-reset]").addEventListener("click", resetFilters);
  root.querySelectorAll("[data-filter]").forEach((control) => {
    if (["q", "customer"].includes(control.dataset.filter)) return;
    control.addEventListener("change", refreshGraph);
  });
  ["q", "customer"].forEach((name) => {
    root.querySelector(`[data-filter='${name}']`).addEventListener("keydown", (event) => {
      if (event.key === "Enter") refreshGraph();
    });
  });
  window.addEventListener("beforeunload", () => {
    if (pendingRequest) pendingRequest.abort();
  });

  function scheduleInitialLoad() {
    if ("requestIdleCallback" in window) {
      window.requestIdleCallback(refreshGraph, { timeout: 1000 });
    } else {
      window.setTimeout(refreshGraph, 100);
    }
  }

  if (document.readyState === "complete") scheduleInitialLoad();
  else window.addEventListener("load", scheduleInitialLoad, { once: true });
})();
