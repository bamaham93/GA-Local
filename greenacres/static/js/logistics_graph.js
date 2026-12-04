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
  const mapModalEl = root.querySelector("[data-logistics-map-modal]");
  const mapModalTitle = root.querySelector("[data-logistics-map-modal-title]");
  const mapModalSubtitle = root.querySelector("[data-logistics-map-modal-subtitle]");
  const mapModalBody = root.querySelector("[data-logistics-map-modal-body]");
  const dataUrl = root.dataset.dataUrl;
  const mapLayersUrl = root.dataset.mapLayersUrl;
  let pendingRequest = null;
  let requestToken = 0;
  let leafletMap = null;
  let flowLayer = null;
  let mapLayersData = null;
  let mapLayersControl = null;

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
  const sequencePalette = [
    "#E69F00",
    "#0072B2",
    "#009E73",
    "#CC79A7",
    "#D55E00",
    "#56B4E9",
    "#946200",
    "#44AA99"
  ];

  function sequenceColor(sequence) {
    const normalized = Number.isFinite(sequence) ? Math.max(0, Math.trunc(sequence)) : 0;
    return sequencePalette[normalized % sequencePalette.length];
  }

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

  function showMapModal(title, subtitle, body) {
    mapModalTitle.textContent = title;
    mapModalSubtitle.textContent = subtitle || "";
    mapModalSubtitle.classList.toggle("d-none", !subtitle);
    mapModalBody.innerHTML = body;
    if (window.bootstrap && window.bootstrap.Modal) {
      window.bootstrap.Modal.getOrCreateInstance(mapModalEl).show();
    }
  }

  function bubblePosition(position, locationById) {
    if (position.kind === "location") {
      const location = locationById.get(position.location_id);
      if (!location || !mappedLocation(location)) return null;
      return [location.latitude, location.longitude];
    }
    const routeLocations = (position.route_path || [])
      .map((locationId) => locationById.get(locationId));
    if (routeLocations.length < 2 || routeLocations.some((location) => !location || !mappedLocation(location))) return null;
    return window.L.latLngBounds(
      routeLocations.map((location) => [location.latitude, location.longitude])
    ).getCenter();
  }

  function bubbleIcon(bubble) {
    const itemCount = bubble.kind === "load" ? bubble.contents.length : 1;
    const countLabel = `${itemCount} item${itemCount === 1 ? "" : "s"}`;
    const bubbleType = ["shed", "furniture", "cargo", "structure", "shed_part", "load"].includes(bubble.bubble_type)
      ? bubble.bubble_type
      : "cargo";
    return window.L.divIcon({
      className: "logistics-thought-bubble-wrapper",
      html: `<span class="logistics-thought-bubble is-${bubbleType}"><strong>${escapeHtml(bubble.label)}</strong><span>${escapeHtml(bubble.kind === "load" ? countLabel : bubble.type_label)}</span></span>`,
      iconSize: null
    });
  }

  function bubblePositionKey(bubble) {
    const position = bubble.position || {};
    return position.kind === "location"
      ? `location:${position.location_id}`
      : `route:${(position.route_path || []).join(":")}`;
  }

  function groupBubbles(bubbles) {
    const groups = new Map();
    bubbles.forEach((bubble) => {
      const key = bubblePositionKey(bubble);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(bubble);
    });
    return Array.from(groups.values());
  }

  function groupBubbleIcon(group) {
    const bubbleType = ["shed", "furniture", "cargo", "structure", "shed_part", "load"].includes(group[0].bubble_type)
      ? group[0].bubble_type
      : "cargo";
    const allLoads = group.every((bubble) => bubble.kind === "load");
    return window.L.divIcon({
      className: "logistics-thought-bubble-wrapper",
      html: `<span class="logistics-thought-bubble is-group is-${bubbleType}"><strong>${group.length} ${allLoads ? "Loads" : "Items"}</strong><span>Tap to view</span></span>`,
      iconSize: null
    });
  }

  function bubbleContents(contents) {
    if (!contents.length) return '<p class="text-muted mb-0">No visible items are on this load.</p>';
    return `<div class="list-group list-group-flush">${contents.map((item) => {
      const href = item.url ? ` href="${escapeHtml(item.url)}"` : "";
      return `<a class="list-group-item list-group-item-action d-flex justify-content-between align-items-center gap-3"${href}><span><strong class="d-block">${escapeHtml(item.label)}</strong><span class="small text-muted">${escapeHtml(item.type_label)}</span></span><span class="badge text-bg-secondary">${escapeHtml(item.stage_label)}</span></a>`;
    }).join("")}</div>`;
  }

  function showBubbleModal(bubble, group) {
    const contents = bubble.load_contents || bubble.contents || [];
    const title = bubble.kind === "load" ? bubble.type_label : bubble.label;
    const subtitle = bubble.kind === "load"
      ? `${bubble.stage_label} · ${bubble.contents.length} item${bubble.contents.length === 1 ? "" : "s"} at this map position`
      : bubble.stage_label;
    const backLink = group
      ? '<button type="button" class="btn btn-link btn-sm px-0 mb-2" data-bubble-back>&larr; Back to list</button>'
      : "";
    showMapModal(title, subtitle, backLink + bubbleContents(contents));
    if (group) {
      mapModalBody.querySelector("[data-bubble-back]").addEventListener("click", () => showBubbleGroupModal(group));
    }
  }

  function bubbleGroupTitle(group) {
    const allLoads = group.every((bubble) => bubble.kind === "load");
    return `${group.length} ${allLoads ? "loads" : "loads/POs"} at this stop`;
  }

  function bubbleGroupRows(group) {
    return `<div class="list-group list-group-flush">${group.map((bubble, index) => {
      const itemCount = bubble.kind === "load" ? bubble.contents.length : 1;
      const countLabel = bubble.kind === "load" ? `${itemCount} item${itemCount === 1 ? "" : "s"}` : bubble.type_label;
      return `<button type="button" class="list-group-item list-group-item-action d-flex justify-content-between align-items-center gap-3" data-bubble-index="${index}"><span><strong class="d-block">${escapeHtml(bubble.label)}</strong><span class="small text-muted">${escapeHtml(countLabel)}</span></span><span class="badge text-bg-secondary">${escapeHtml(bubble.stage_label)}</span></button>`;
    }).join("")}</div>`;
  }

  function showBubbleGroupModal(group) {
    showMapModal(bubbleGroupTitle(group), "Select a load or PO for details", bubbleGroupRows(group));
    mapModalBody.querySelectorAll("[data-bubble-index]").forEach((button) => {
      button.addEventListener("click", () => showBubbleModal(group[Number(button.dataset.bubbleIndex)], group));
    });
  }

  function showVendorWorkModal(location) {
    const rows = location.vendor_work || [];
    const body = rows.length
      ? `<div class="list-group list-group-flush">${rows.map((row) => {
        const href = row.url ? ` href="${escapeHtml(row.url)}"` : "";
        const progress = Number.isInteger(row.percent_elapsed)
          ? `<div class="progress mt-2" role="progressbar" aria-label="Estimated time elapsed" aria-valuenow="${row.percent_elapsed}" aria-valuemin="0" aria-valuemax="100"><div class="progress-bar bg-${row.past_due ? "danger" : "primary"}" style="width:${row.percent_elapsed}%">${row.percent_elapsed}%</div></div><span class="small text-muted d-block mt-1">${row.percent_elapsed}% of estimated time elapsed${row.expected_date ? ` · expected ${escapeHtml(shortDate(row.expected_date))}` : ""}</span>`
          : `<span class="small text-muted d-block mt-2">${row.order_date ? "ETA or a single vendor lead time is not recorded" : "Order date is not recorded"}</span>`;
        return `<a class="list-group-item list-group-item-action"${href}><span class="d-flex justify-content-between align-items-start gap-3"><span><strong class="d-block">${escapeHtml(row.label)}</strong><span class="small text-muted">${escapeHtml(row.type_label)} · ${escapeHtml(row.stage_label)}</span></span>${row.estimate_source ? `<span class="badge text-bg-light border text-dark">${escapeHtml(row.estimate_source)}</span>` : ""}</span>${progress}</a>`;
      }).join("")}</div>`
      : '<p class="text-muted mb-0">No POs currently in work are visible for this vendor.</p>';
    showMapModal(`${location.label} POs in work`, `${rows.length} visible PO${rows.length === 1 ? "" : "s"}`, body);
  }

  function destroyFlowMap() {
    if (leafletMap) leafletMap.remove();
    leafletMap = null;
    flowLayer = null;
    mapLayersControl = null;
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
    applyMapLayers();
  }

  function referenceLayerStyle(color) {
    return { color, weight: 2, fillColor: color, fillOpacity: 0.35 };
  }

  function referenceLayerPointToLayer(color) {
    return (feature, latLng) => window.L.circleMarker(latLng, {
      radius: 6,
      color: "#ffffff",
      weight: 1,
      fillColor: color,
      fillOpacity: 1
    });
  }

  function referenceLayerFeatureBinder() {
    return (feature, layer) => {
      const properties = feature.properties || {};
      const label = properties.name || properties.Name || properties.label || "";
      const details = Object.entries(properties)
        .filter(([key]) => !["name", "Name", "label", "__layer"].includes(key))
        .map(([key, value]) => `${escapeHtml(key)}: ${escapeHtml(value)}`)
        .join("<br>");
      const content = [label ? `<strong>${escapeHtml(label)}</strong>` : "", details]
        .filter(Boolean)
        .join("<br>");
      if (content) layer.bindPopup(content);
    };
  }

  function applyMapLayers() {
    if (!leafletMap || !mapLayersData || typeof window.L === "undefined") return;
    if (mapLayersControl) {
      leafletMap.removeControl(mapLayersControl);
      mapLayersControl = null;
    }
    const overlays = {};
    (mapLayersData.layers || []).forEach((layer) => {
      const geoLayer = window.L.geoJSON(layer.geojson, {
        style: referenceLayerStyle(layer.color),
        pointToLayer: referenceLayerPointToLayer(layer.color),
        onEachFeature: referenceLayerFeatureBinder()
      });
      overlays[layer.name] = geoLayer;
      if (layer.default_visible) geoLayer.addTo(leafletMap);
    });
    if (Object.keys(overlays).length) {
      mapLayersControl = window.L.control.layers(null, overlays, { collapsed: false }).addTo(leafletMap);
    }
  }

  function fetchMapLayersOnce() {
    if (!mapLayersUrl || mapLayersData) return;
    fetch(mapLayersUrl, { headers: { Accept: "application/json" } })
      .then((response) => (response.ok ? response.json() : null))
      .then((payload) => {
        if (!payload) return;
        mapLayersData = payload;
        applyMapLayers();
      })
      .catch(() => {});
  }

  function renderFlowMap(payload) {
    const flow = payload.flow_map || { locations: [], routes: [], lanes: [], lane_groups: [], bubbles: [], orders: [], unmapped_locations: [] };
    const locations = flow.locations || [];
    const locationById = new Map(locations.map((location) => [location.id, location]));
    const mappedLocations = locations.filter(mappedLocation);
    updateLaneLegend(flow.lanes || []);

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
      const vendorWork = location.vendor_work || [];
      marker.bindTooltip(`${escapeHtml(location.label)}${vendorWork.length ? ` · ${vendorWork.length} PO${vendorWork.length === 1 ? "" : "s"} in work` : ""}${location.location ? ` (${escapeHtml(location.location)})` : ""}`, { direction: "top" });
      marker.on("click", () => {
        if (location.type === "vendor" && vendorWork.length) {
          showVendorWorkModal(location);
          return;
        }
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

    const canAnimateFlow = typeof window.L.polyline.antPath === "function";
    lines.forEach((line) => {
      const lineLocations = laneLocationKeys(line)
        .map((locationKey) => locationById.get(locationKey));
      if (lineLocations.some((location) => !location || !mappedLocation(location))) return;
      const [source, ...remainingLocations] = lineLocations;
      const target = remainingLocations[remainingLocations.length - 1];
      const group = line.group;
      // Route direction runs departure -> destination in lineLocations order, matching the CrossCut lane/route data model.
      const color = line.explicit ? sequenceColor(line.sequence) : stageColors[dominantStage(line)];
      const coords = lineLocations.map((location) => [location.latitude, location.longitude]);
      const lineOptions = {
        color,
        weight: group ? 6 : 3,
        opacity: group ? 0.95 : 0.65,
        dashArray: line.explicit ? null : "7 6"
      };
      const polyline = canAnimateFlow
        ? window.L.polyline.antPath(coords, {
          ...lineOptions,
          dashArray: line.explicit ? [10, 20] : [7, 6],
          pulseColor: "#ffffff",
          delay: line.explicit ? 800 : 1400,
          hardwareAccelerated: true
        }).addTo(flowLayer)
        : window.L.polyline(coords, lineOptions).addTo(flowLayer);
      const label = line.label || `${source.label} to ${target.label}`;
      polyline.bindTooltip(escapeHtml(label), { sticky: true });
      polyline.on("click", () => {
        const orderIds = new Set(group ? group.order_ids : (line.order_ids || []));
        renderOrderResults(flow.orders.filter((order) => orderIds.has(order.id)), group ? "Confirmed orders on this lane" : "Orders on this route");
      });
    });

    const bubbles = flow.bubbles || [];
    groupBubbles(bubbles).forEach((group) => {
      const latLng = bubblePosition(group[0].position || {}, locationById);
      if (!latLng) return;
      if (group.length === 1) {
        const bubble = group[0];
        const marker = window.L.marker(latLng, {
          icon: bubbleIcon(bubble),
          title: bubble.label
        }).addTo(flowLayer);
        marker.bindTooltip(`${escapeHtml(bubble.type_label)} · ${escapeHtml(bubble.stage_label)}`, { direction: "top" });
        marker.on("click", () => showBubbleModal(bubble));
        return;
      }
      const marker = window.L.marker(latLng, {
        icon: groupBubbleIcon(group),
        title: `${group.length} loads/POs at this stop`
      }).addTo(flowLayer);
      marker.bindTooltip(`${group.length} loads/POs · tap for list`, { direction: "top" });
      marker.on("click", () => showBubbleGroupModal(group));
    });

    (flow.lane_groups || []).forEach((group) => {
      const lane = (flow.lanes || []).find((candidate) => candidate.id === group.lane_id);
      if (!lane) return;
      const laneLocations = laneLocationKeys(lane)
        .map((locationKey) => locationById.get(locationKey));
      if (laneLocations.some((location) => !location || !mappedLocation(location))) return;
      const midpoint = window.L.latLngBounds(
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
      ? `${missing.length} vendor or facility location${missing.length === 1 ? " needs" : "s need"} map coordinates in Admin. Thought bubbles show items and active loads; a stacked bubble groups several at one stop, tap it for the list. Vendor markers open active POs. Animated arrows show travel direction.`
      : "Thought bubbles show items and active loads; a stacked bubble groups several at one stop, tap it for the list. Vendor markers open active POs and estimated-time progress; not GPS tracking. Animated arrows show travel direction.";
  }

  function updateLaneLegend(lanes) {
    const container = root.querySelector("[data-legend-lanes]");
    if (!container) return;
    const sequences = Array.from(new Set((lanes || []).map((lane) => lane.sequence))).sort((a, b) => a - b);
    if (!sequences.length) {
      container.innerHTML = '<div class="logistics-legend-row"><span class="logistics-legend-swatch" style="--legend-color:#64748b"></span>Configured lane</div>';
      return;
    }
    container.innerHTML = sequences.map((sequence) => `<div class="logistics-legend-row"><span class="logistics-legend-swatch" style="--legend-color:${sequenceColor(sequence)}"></span>Route sequence ${escapeHtml(sequence)}</div>`).join("");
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
      window.requestIdleCallback(fetchMapLayersOnce, { timeout: 1000 });
    } else {
      window.setTimeout(refreshGraph, 100);
      window.setTimeout(fetchMapLayersOnce, 100);
    }
  }

  if (document.readyState === "complete") scheduleInitialLoad();
  else window.addEventListener("load", scheduleInitialLoad, { once: true });
})();
