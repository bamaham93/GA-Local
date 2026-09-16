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
  let leafletMap = null;
  let flowLayer = null;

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

  function dominantStage(route) {
    return stagePriority.find((stage) => (route.stage_counts[stage] || 0) > 0) || "at_vendor";
  }

  function mappedLocation(location) {
    return location.latitude !== null && location.longitude !== null;
  }

  function laneKey(source, target) {
    return `${source}::${target}`;
  }

  function laneLocationKeys(lane) {
    return lane.location_keys || [lane.source, lane.target];
  }

  function locationColor(type) {
    if (type === "vendor") return "#7c3aed";
    if (type === "hub") return "#d97706";
    return "#2563eb";
  }

  function lanePopup(group) {
    const loads = group.loads.map((load) => {
      const timestamp = load.lane_updated_at
        ? new Date(load.lane_updated_at).toLocaleString()
        : "Time not recorded";
      return `<li><a href="${escapeHtml(load.url)}">${escapeHtml(load.label)}</a><span class="d-block small text-muted">${escapeHtml(timestamp)}</span></li>`;
    }).join("");
    return `<div class="logistics-lane-popup"><strong>${escapeHtml(group.lane_label)}</strong><div class="small text-muted mb-2">Last confirmed logistics step; not GPS tracking.</div><ul class="mb-0 ps-3">${loads}</ul></div>`;
  }

  function destroyFlowMap() {
    if (leafletMap) leafletMap.remove();
    leafletMap = null;
    flowLayer = null;
  }

  function ensureFlowMap() {
    if (leafletMap) return;

    graphEl.innerHTML = "";
    leafletMap = window.L.map(graphEl, { scrollWheelZoom: false });
    window.L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      referrerPolicy: "strict-origin-when-cross-origin"
    }).addTo(leafletMap);
    flowLayer = window.L.layerGroup().addTo(leafletMap);
  }

  function renderFlowMap(payload) {
    const flow = payload.flow_map || { locations: [], routes: [], lanes: [], lane_groups: [], orders: [], unmapped_locations: [] };
    const locations = flow.locations || [];
    const locationById = new Map(locations.map((location) => [location.id, location]));
    const mappedLocations = locations.filter(mappedLocation);

    if (!mappedLocations.length || typeof window.L === "undefined") {
      destroyFlowMap();
      graphEl.innerHTML = `
        <div class="logistics-map-empty">
          <div>
            <strong class="d-block text-dark mb-2">${mappedLocations.length ? "Map library did not load" : "Map locations need setup"}</strong>
            ${mappedLocations.length ? "Reload the page or check the Leaflet CDN connection." : "Add latitude and longitude to vendors and stores in Admin. Order status details remain available below."}
          </div>
        </div>`;
      updateMapNote(flow);
      return;
    }

    ensureFlowMap();
    flowLayer.clearLayers();

    const bounds = [];
    mappedLocations.forEach((location) => {
      const latLng = [location.latitude, location.longitude];
      bounds.push(latLng);
      const marker = window.L.circleMarker(latLng, {
        radius: location.type === "hub" ? 9 : 7,
        color: "#ffffff",
        weight: 2,
        fillColor: locationColor(location.type),
        fillOpacity: 1
      }).addTo(flowLayer);
      marker.bindTooltip(`${escapeHtml(location.label)}${location.location ? ` (${escapeHtml(location.location)})` : ""}`, { direction: "top" });
      marker.on("click", () => {
        const orders = flow.orders.filter((order) => order.route_paths.some((path) => path.includes(location.id)));
        renderOrderResults(orders, "Orders through this location");
      });
    });

    const laneGroups = new Map((flow.lane_groups || []).map((group) => [group.lane_id, group]));
    const explicitPairs = new Set();
    const lines = [];
    (flow.lanes || []).forEach((lane) => {
      const locationKeys = laneLocationKeys(lane);
      locationKeys.slice(0, -1).forEach((source, index) => {
        explicitPairs.add(laneKey(source, locationKeys[index + 1]));
      });
      lines.push({ ...lane, explicit: true, group: laneGroups.get(lane.id) || null });
    });
    (flow.routes || []).forEach((route) => {
      if (!explicitPairs.has(laneKey(route.source, route.target))) {
        lines.push({ ...route, explicit: false, group: null });
      }
    });

    lines.forEach((line) => {
      const lineLocations = laneLocationKeys(line)
        .map((locationKey) => locationById.get(locationKey));
      if (lineLocations.some((location) => !location || !mappedLocation(location))) return;
      const [source, ...remainingLocations] = lineLocations;
      const target = remainingLocations[remainingLocations.length - 1];
      const group = line.group;
      const color = group ? "#0d6efd" : (line.explicit ? "#64748b" : stageColors[dominantStage(line)]);
      const polyline = window.L.polyline(
        lineLocations.map((location) => [location.latitude, location.longitude]),
        {
          color,
          weight: group ? 6 : 3,
          opacity: group ? 0.9 : 0.65,
          dashArray: line.explicit ? null : "7 6"
        }
      ).addTo(flowLayer);
      const label = line.label || `${source.label} to ${target.label}`;
      polyline.bindTooltip(escapeHtml(label), { sticky: true });
      polyline.on("click", () => {
        const orderIds = new Set(group ? group.order_ids : (line.order_ids || []));
        renderOrderResults(flow.orders.filter((order) => orderIds.has(order.id)), group ? "Confirmed orders on this lane" : "Orders on this route");
      });
    });

    (flow.lane_groups || []).forEach((group) => {
      const lane = (flow.lanes || []).find((candidate) => candidate.id === group.lane_id);
      if (!lane) return;
      const laneLocations = laneLocationKeys(lane)
        .map((locationKey) => locationById.get(locationKey));
      if (laneLocations.some((location) => !location || !mappedLocation(location))) return;
      const midpoint = window.L.polyline(
        laneLocations.map((location) => [location.latitude, location.longitude])
      ).getCenter();
      const label = `${group.load_count} load${group.load_count === 1 ? "" : "s"} · ${group.order_count} order${group.order_count === 1 ? "" : "s"}`;
      const icon = window.L.divIcon({
        className: "logistics-lane-chip-wrapper",
        html: `<span class="logistics-lane-chip">${escapeHtml(label)}</span>`,
        iconSize: null
      });
      const marker = window.L.marker(midpoint, { icon, title: group.lane_label }).addTo(flowLayer);
      marker.bindPopup(lanePopup(group));
      marker.on("click", () => {
        const orderIds = new Set(group.order_ids);
        renderOrderResults(flow.orders.filter((order) => orderIds.has(order.id)), "Confirmed orders on this lane");
      });
    });

    if (bounds.length === 1) leafletMap.setView(bounds[0], 8);
    else leafletMap.fitBounds(bounds, { padding: [32, 32], maxZoom: 9 });
    setTimeout(() => leafletMap && leafletMap.invalidateSize(), 0);
    updateMapNote(flow);
  }

  function updateMapNote(flow) {
    const missing = flow.unmapped_locations || [];
    mapNote.textContent = missing.length
      ? `${missing.length} vendor or facility location${missing.length === 1 ? " needs" : "s need"} map coordinates in Admin. Positions use the last confirmed logistics step, not GPS.`
      : "Illustrative position from the last confirmed logistics step; not GPS tracking.";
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
    if (!leafletMap) {
      graphEl.innerHTML = '<div class="logistics-skeleton-map" data-logistics-skeleton><div class="logistics-skeleton-map-panel"><div class="logistics-skeleton logistics-skeleton-text medium mb-2"></div><div class="logistics-skeleton logistics-skeleton-text"></div><span class="visually-hidden">Logistics data is loading in the background.</span></div></div>';
    }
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
        if (!leafletMap) graphEl.innerHTML = '<div class="logistics-map-empty">Could not load current logistics data.</div>';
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
