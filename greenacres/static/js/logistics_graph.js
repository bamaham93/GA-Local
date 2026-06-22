(function () {
  const root = document.querySelector("[data-logistics-graph]");
  if (!root) return;

  const graphEl = document.getElementById("logistics-graph");
  const dataUrl = root.dataset.dataUrl;
  let cy = null;
  let lastPayload = { nodes: [], edges: [], summary: {} };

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
        "text-max-width": 120,
        "text-valign": "bottom",
        "text-margin-y": 6,
        width: 34,
        height: 34
      }
    },
    { selector: "node[type = 'truck_load']", style: { shape: "round-rectangle", "background-color": "#14532d", width: 58, height: 34, color: "#052e16" } },
    { selector: "node[type = 'shed']", style: { shape: "rectangle", "background-color": "#2563eb" } },
    { selector: "node[type = 'shade_structure']", style: { shape: "diamond", "background-color": "#0f766e" } },
    { selector: "node[type = 'extra_load_item']", style: { shape: "ellipse", "background-color": "#7c3aed" } },
    { selector: "node[type = 'shed_shipment_part']", style: { shape: "tag", "background-color": "#6366f1" } },
    { selector: "node[type = 'store']", style: { shape: "round-rectangle", "background-color": "#f59e0b", width: 52, height: 30 } },
    { selector: "node[type = 'customer']", style: { shape: "round-hexagon", "background-color": "#0284c7" } },
    { selector: "node[type = 'date']", style: { shape: "round-rectangle", "background-color": "#64748b", width: 60, height: 28 } },
    { selector: "node[type = 'lot_zone']", style: { shape: "barrel", "background-color": "#16a34a" } },
    { selector: "node[type = 'lot_move']", style: { shape: "vee", "background-color": "#d97706" } },
    { selector: "node[type = 'warning']", style: { shape: "triangle", "background-color": "#f97316", width: 28, height: 28 } },
    { selector: "node[severity = 'warning']", style: { "border-color": "#f59e0b", "border-width": 4 } },
    { selector: "node[severity = 'danger']", style: { "border-color": "#dc2626", "border-width": 5 } },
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

  function layoutForMode() {
    const mode = activeMode();
    if (mode === "workload") {
      return { name: "breadthfirst", directed: true, spacingFactor: 1.4, animate: false };
    }
    if (mode === "location") {
      return { name: "cose", animate: false, fit: true, padding: 45, nodeRepulsion: 7000, idealEdgeLength: 95 };
    }
    return { name: "concentric", animate: false, fit: true, padding: 45, concentric: (node) => node.data("severity") === "danger" ? 3 : node.data("severity") === "warning" ? 2 : 1 };
  }

  function toElements(payload) {
    const nodes = payload.nodes.map((node) => ({ data: node }));
    const edges = payload.edges.map((edge) => ({ data: edge }));
    return nodes.concat(edges);
  }

  function updateSummary(summary) {
    root.querySelectorAll("[data-summary]").forEach((el) => {
      el.textContent = summary[el.dataset.summary] || 0;
    });
  }

  function renderFallback(message) {
    graphEl.innerHTML = `<div class="logistics-empty">${message}</div>`;
  }

  function renderGraph(payload) {
    lastPayload = payload;
    updateSummary(payload.summary || {});
    if (!window.cytoscape) {
      renderFallback("Graph library did not load. Refresh once the network is available.");
      return;
    }
    if (!payload.nodes.length) {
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
    cy.on("tap", "node", function (event) {
      const url = event.target.data("url");
      if (url) window.location.href = url;
    });
  }

  function refreshGraph() {
    const params = filterValues();
    fetch(`${dataUrl}?${params.toString()}`, { headers: { "Accept": "application/json" } })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then(renderGraph)
      .catch(() => renderFallback("Could not load logistics graph data."));
  }

  function resetFilters() {
    root.querySelectorAll("[data-filter]").forEach((control) => {
      if (control.dataset.filter === "mode") {
        control.value = "bottlenecks";
      } else if (control.type === "checkbox") {
        control.checked = false;
      } else {
        control.value = "";
      }
    });
    refreshGraph();
  }

  root.querySelector("[data-logistics-refresh]").addEventListener("click", refreshGraph);
  root.querySelector("[data-logistics-reset]").addEventListener("click", resetFilters);
  root.querySelectorAll("[data-filter]").forEach((control) => {
    control.addEventListener("change", () => {
      if (control.dataset.filter === "mode" && cy) {
        cy.layout(layoutForMode()).run();
        return;
      }
      refreshGraph();
    });
  });
  root.querySelector("[data-filter='customer']").addEventListener("keydown", (event) => {
    if (event.key === "Enter") refreshGraph();
  });

  refreshGraph();
})();
