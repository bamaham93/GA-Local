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
    if (row.custom) info.append("Custom prices");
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
    const item = g.url ? detailLink(g.name, g.url) : document.createElement("span"), swatch = document.createElement("span");
    swatch.className = "zip-swatch"; swatch.style.backgroundColor = color(g.id);
    if (!g.url) item.textContent = g.name;
    item.prepend(swatch); legend.append(item);
  });
  const key = document.createElement("span");
  key.innerHTML = '<span class="zip-swatch" style="background:#d00083"></span>Selected';
  legend.prepend(key);
  update();
  if (!window.L) {status.textContent = "Map library unavailable. Use ZIP list selection below."; return;}
  const map = L.map("zip-map", {scrollWheelZoom: false}).setView([33.9526, -84.5499], 11);
  const streets = L.tileLayer("https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}", {
    opacity: 0.78,
    maxZoom: 19, attribution: '<a href="https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer">USGS The National Map</a>'
  }).addTo(map);
  streets.once("tileerror", () => {
    map.removeLayer(streets);
    document.getElementById("street-status").textContent =
      "Base map unavailable. ZIP boundaries load separately.";
  });
  L.marker([33.9526, -84.5499]).addTo(map).bindTooltip("Marietta, GA").bindPopup("Marietta, GA");
  const draw = document.getElementById("lasso");
  const mode = document.getElementById("lasso-mode");
  const feedback = document.getElementById("lasso-status");
  const surface = document.createElement("div");
  surface.style.cssText = "position:absolute;inset:0;z-index:900;cursor:crosshair;touch-action:none";
  L.DomEvent.disableClickPropagation(surface);
  let pending = false;
  let trail, pointer, points, last;
  function stopDrawing() {
    surface.remove();
    trail?.remove();
    pointer = null;
    draw.textContent = "Draw lasso";
    draw.setAttribute("aria-pressed", "false");
    mode.disabled = false;
    feedback.textContent = "";
  }
  draw.onclick = () => {
    if (surface.isConnected) return stopDrawing();
    map.getContainer().append(surface);
    draw.textContent = "Cancel lasso";
    draw.setAttribute("aria-pressed", "true");
    mode.disabled = true;
    feedback.textContent = "Drag around ZIPs to add them. Press Escape to cancel.";
  };
  document.addEventListener("keydown", e => {
    if (surface.isConnected && e.key === "Escape") stopDrawing();
  });
  function sample(e) {
    const point = map.mouseEventToContainerPoint(e);
    if (last && point.distanceTo(last) < 3) return;
    last = point;
    const ll = map.containerPointToLatLng(point);
    points.push([ll.lng, ll.lat]);
    trail.addLatLng(ll);
  }
  surface.onpointerdown = e => {
    if (pointer != null || e.button !== 0) return;
    pointer = e.pointerId;
    surface.setPointerCapture(pointer);
    trail = L.polyline([], {color: selectedColor, dashArray: "6 4", interactive: false}).addTo(map);
    points = [];
    last = null;
    sample(e);
  };
  surface.onpointermove = e => { if (pointer === e.pointerId) sample(e); };
  surface.onpointercancel = stopDrawing;
  surface.onpointerup = async e => {
    if (pointer !== e.pointerId) return;
    sample(e);
    stopDrawing();
    pending = true;
    draw.disabled = true;
    feedback.textContent = "Checking ZIP boundaries…";
    try {
      const response = await fetch(map.getContainer().dataset.lassoUrl, {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-CSRFToken": document.querySelector("#zip-selection [name=csrfmiddlewaretoken]").value},
        body: JSON.stringify({points, mode: mode.value})
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Unable to select ZIPs.");
      const additions = result.zips.map(zip => checks.get(zip)).filter(c => c && !c.checked);
      if (additions.length + [...checks.values()].filter(c => c.checked).length > 500) {
        feedback.textContent = "Selection exceeds 500 ZIPs. Draw a smaller area.";
        return;
      }
      if (additions.length) {
        preview?.remove();
        additions.forEach(c => { c.checked = true; });
        update();
        info.textContent = "Click a ZIP for details or choose a group below.";
      }
      feedback.textContent = "Added " + additions.length + " delivery ZIPs.";
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      pending = false;
      draw.disabled = false;
    }
  };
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
      if (!surface.isConnected && !pending) draw.disabled = false;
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
      status.textContent = !data.features.length
        ? "No ZIP boundaries here. Pan toward Marietta or use the ZIP list."
        : `Census ZCTA ${data.metadata.release}. Click ZIPs to select; outlines approximate ZIP areas. Missing polygons remain selectable in the list.`;
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = `${error.message}`;
    }
  }
  map.on("moveend", load); load();
})();
