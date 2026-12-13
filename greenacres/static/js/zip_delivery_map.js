(() => {
  "use strict";
  const rows = new Map(JSON.parse(document.getElementById("zip-map-rows").textContent).map(r => [r.zip, r]));
  const groups = JSON.parse(document.getElementById("zip-map-groups").textContent);
  const palette = ["#2166ac", "#b2182b", "#1b7837", "#762a83", "#b35806", "#008b8b", "#6b6b00", "#c51b7d"];
  const color = id => palette[groups.findIndex(g => g.id === id) % palette.length] || "#999";
  const checks = new Map([...document.querySelectorAll('input[name="zips"]')].map(c => [c.value, c]));
  const status = document.getElementById("boundary-status");
  let layer;
  const style = feature => {
    const zip = feature.properties.zip;
    return {color: checks.get(zip)?.checked ? "#111" : "#444", weight: checks.get(zip)?.checked ? 4 : 1,
      fillColor: color(rows.get(zip)?.group), fillOpacity: checks.get(zip)?.checked ? 0.65 : 0.3};
  };
  function update() {
    document.getElementById("selected-count").textContent = `${[...checks.values()].filter(c => c.checked).length} ZIPs selected`;
    if (layer) layer.setStyle(style);
  }
  checks.forEach(c => c.addEventListener("change", update));
  document.getElementById("zip-search").addEventListener("input", e => {
    const q = e.target.value.trim().toLowerCase();
    document.querySelectorAll(".zip-row").forEach(row => {
      row.classList.toggle("d-block", row.dataset.search.includes(q));
      row.hidden = !row.dataset.search.includes(q);
    });
  });
  const legend = document.getElementById("zip-legend");
  [...groups, {id: null, name: "No configured delivery ZIP"}].forEach(g => {
    const item = document.createElement("span"), swatch = document.createElement("span");
    swatch.className = "zip-swatch"; swatch.style.backgroundColor = color(g.id);
    item.append(swatch, document.createTextNode(g.name)); legend.append(item);
  });
  update();
  if (!window.L) {status.textContent = "Map library unavailable. Use ZIP list selection below."; return;}
  const map = L.map("zip-map", {scrollWheelZoom: false}).setView([33.9526, -84.5499], 11);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
  }).addTo(map);
  L.marker([33.9526, -84.5499]).addTo(map).bindTooltip("Marietta, GA").bindPopup("Marietta, GA");
  let controller;
  async function load() {
    if (controller) controller.abort();
    controller = new AbortController();
    const b = map.getBounds(), url = new URL(document.getElementById("zip-map").dataset.boundariesUrl, location.href);
    url.searchParams.set("bbox", [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].join(","));
    try {
      const response = await fetch(url, {signal: controller.signal});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Boundaries unavailable.");
      if (layer) map.removeLayer(layer);
      layer = L.geoJSON(data, {style, onEachFeature(feature, polygon) {
        const zip = feature.properties.zip, row = rows.get(zip);
        const text = document.createElement("span");
        text.textContent = `ZIP ${zip} — ${groups.find(g => g.id === row?.group)?.name || "No configured delivery ZIP"}`;
        polygon.bindTooltip(text);
        polygon.on("click", () => { const c = checks.get(zip); if (c) {c.checked = !c.checked; update();} });
      }}).addTo(map);
      status.textContent = `Census ZCTA ${data.metadata.release}. Click ZIPs to select; outlines approximate ZIP areas. Missing polygons remain selectable in the list.`;
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = `${error.message} Use ZIP list selection below.`;
    }
  }
  map.on("moveend", load); load();
})();
