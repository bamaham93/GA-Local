(() => {
  "use strict";
  const rows = new Map(JSON.parse(document.getElementById("zip-map-rows").textContent).map(r => [r.zip, r]));
  const groups = JSON.parse(document.getElementById("zip-map-groups").textContent);
  const palette = ["#2166ac", "#b2182b", "#1b7837", "#762a83", "#b35806", "#008b8b", "#6b6b00", "#c51b7d"];
  const color = id => palette[groups.findIndex(g => g.id === id) % palette.length] || "#999";
  const checks = new Map([...document.querySelectorAll('input[name="zips"]')].map(c => [c.value, c]));
  const status = document.getElementById("boundary-status");
  let layer;
  const info = document.getElementById("zip-info");
  const selectedColor = "#d00083";
  const selected = zip => Boolean(checks.get(zip)?.checked);
  const style = ({properties: {zip}}) => selected(zip)
    ? {color: selectedColor, weight: 2, fillColor: selectedColor, fillOpacity: 0.28}
    : {color: "#444", weight: 1, fillColor: color(rows.get(zip)?.group), fillOpacity: 0.3};

  function detailLink(label, url) {
    const link = document.createElement("a");
    link.href = url;
    link.textContent = label;
    link.target = "_blank";
    link.rel = "noopener";
    return link;
  }
  function inspect(zip, place) {
    const row = rows.get(zip);
    const group = groups.find(g => g.id === row?.group);
    const title = document.createElement("strong");
    title.textContent = zip + " · " + (row?.place || place || "City and state unavailable");
    info.replaceChildren(title);
    if (!row) {
      info.append("No delivery ZIP configured. This area cannot be reassigned.");
      return;
    }
    info.append(detailLink("ZIP details", row.url), detailLink("Group · " + group.name, group.url));
    if (selected(zip)) {
      const change = document.createElement("button");
      change.className = "btn btn-sm btn-outline-primary";
      change.textContent = "Change group for selection";
      change.onclick = () => document.getElementById("zip-group").focus();
      info.append(change);
    } else {
      info.append("Deselected");
    }
  }
  function update() {
    const count = [...checks.values()].filter(c => c.checked).length;
    document.getElementById("selected-count").textContent = count + (count === 1 ? " ZIP selected" : " ZIPs selected");
    layer?.eachLayer(polygon => {
      polygon.setStyle(style(polygon.feature));
      polygon.getElement()?.classList.toggle("zip-selected", selected(polygon.feature.properties.zip));
    });
  }
  const preview = document.getElementById("zip-preview");
  preview?.focus();
  document.getElementById("zip-selection").addEventListener("change", e => {
    if (e.target.name === "group" || e.target.name === "zips") preview?.remove();
  });
  checks.forEach((check, zip) => {
    const place = rows.get(zip)?.place;
    if (place) {
      check.parentElement.dataset.search += " " + place.toLowerCase();
      check.parentElement.append(" · " + place);
    }
    check.addEventListener("change", () => { update(); inspect(zip); });
  });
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
  const key = document.createElement("span");
  key.innerHTML = '<span class="zip-swatch" style="background:#d00083"></span>Selected';
  legend.prepend(key);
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
        polygon.on("click", () => {
          const check = checks.get(zip);
          if (check) check.click();
          else inspect(zip, feature.properties.place);
        });
      }}).addTo(map);
      update();
      status.textContent = `Census ZCTA ${data.metadata.release}. Click ZIPs to select; outlines approximate ZIP areas. Missing polygons remain selectable in the list.`;
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = `${error.message} Use ZIP list selection below.`;
    }
  }
  map.on("moveend", load); load();
})();
