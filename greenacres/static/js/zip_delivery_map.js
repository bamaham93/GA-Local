(() => {
  "use strict";
  const rows = new Map(JSON.parse(document.getElementById("zip-map-rows").textContent).map(r => [r.zip, r]));
  const groups = JSON.parse(document.getElementById("zip-map-groups").textContent);
  const palette = ["#2166ac", "#b2182b", "#1b7837", "#762a83", "#b35806", "#008b8b", "#6b6b00", "#c51b7d"];
  const color = id => palette[groups.findIndex(g => g.id === id) % palette.length] || "#999";
  const checks = new Map([...document.querySelectorAll('input[name="zips"]')].map(c => [c.value, c]));
  const status = document.getElementById("boundary-status");
  const shapes = new Map(); // ZIP polygons currently on the map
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
      change.onclick = async () => {
        await exitFullscreen(); // The group form is below the map.
        document.getElementById("zip-group").focus();
      };
      info.append(change);
    } else {
      info.append("Deselected");
    }
  }
  function update() {
    const count = [...checks.values()].filter(c => c.checked).length;
    document.getElementById("selected-count").textContent = count + (count === 1 ? " ZIP selected" : " ZIPs selected");
    shapes.forEach(restyle);
  }
  function restyle(polygon, zip) {
    const on = selected(zip);
    if (polygon.zipSelected === on) return;
    polygon.zipSelected = on;
    polygon.setStyle(style(polygon.feature));
    polygon.getElement()?.classList.toggle("zip-selected", on);
  }
  const panel = document.getElementById("zip-map-panel");
  const full = document.getElementById("zip-fullscreen");
  const filled = () => panel.classList.contains("zip-map-filled");
  const isFullscreen = () => document.fullscreenElement === panel || filled();
  function showFullscreen() {
    full.textContent = isFullscreen() ? "Exit full screen" : "Full screen";
    full.setAttribute("aria-pressed", String(isFullscreen()));
    document.body.style.overflow = filled() ? "hidden" : "";
  }
  async function exitFullscreen() {
    if (document.fullscreenElement === panel) await document.exitFullscreen();
    if (!filled()) return;
    panel.classList.remove("zip-map-filled");
    // Match native full screen, so its listeners also run for the fallback.
    document.dispatchEvent(new Event("fullscreenchange"));
  }
  full.onclick = async () => {
    if (isFullscreen()) return exitFullscreen();
    try {
      await panel.requestFullscreen();
    } catch {
      // Some browsers, such as Safari on iPhone, cannot do this. Fill the window.
      panel.classList.add("zip-map-filled");
    }
    showFullscreen();
  };
  document.addEventListener("fullscreenchange", showFullscreen);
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
  const map = L.map("zip-map", {minZoom: 6}).setView([33.9526, -84.5499], 11);
  new ResizeObserver(() => map.invalidateSize({animate: false})).observe(map.getContainer());
  const streets = L.tileLayer("https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}", {
    opacity: 0.78,
    updateWhenZooming: false,
    maxNativeZoom: 16, maxZoom: 19, attribution: '<a href="https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer">USGS The National Map</a>'
  }).addTo(map);
  const dropStreets = () => {
    map.removeLayer(streets);
    document.getElementById("street-status").textContent =
      "Base map unavailable. ZIP boundaries load separately.";
  };
  streets.once("tileerror", dropStreets);
  // Once the service has answered, one missing tile is not an outage.
  streets.once("tileload", () => streets.off("tileerror", dropStreets));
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
    if (e.key !== "Escape") return;
    if (surface.isConnected) stopDrawing();
    else if (filled()) exitFullscreen();
  });
  // Browsers use Escape to leave full screen without reporting the key press.
  document.addEventListener("fullscreenchange", () => {
    if (surface.isConnected && !isFullscreen()) stopDrawing();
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
  // Shapes and loaded areas are kept per detail level, so only new areas are requested.
  const cache = {fine: {polygons: new Map(), areas: []}, coarse: {polygons: new Map(), areas: []}};
  let controller, timer, release;
  function polygonFor(feature) {
    const zip = feature.properties.zip, row = rows.get(zip);
    const polygon = L.GeoJSON.geometryToLayer(feature, {});
    polygon.feature = feature;
    const text = document.createElement("span");
    text.textContent = `ZIP ${zip} — ${groups.find(g => g.id === row?.group)?.name || "No configured delivery ZIP"}`;
    polygon.bindTooltip(text);
    polygon.on("click", () => {
      const check = checks.get(zip);
      if (check) check.click();
      else inspect(zip, feature.properties.place);
    });
    return polygon;
  }
  function show(polygons) {
    const near = map.getBounds().pad(0.25);
    shapes.forEach((polygon, zip) => {
      if (polygons.get(zip) === polygon && near.intersects(polygon.getBounds())) return;
      polygon.remove();
      shapes.delete(zip);
    });
    polygons.forEach((polygon, zip) => {
      if (shapes.has(zip) || !near.intersects(polygon.getBounds())) return;
      shapes.set(zip, polygon);
      polygon.zipSelected = null; // Its path element is new, so always restyle.
      polygon.addTo(map);
      restyle(polygon, zip);
    });
    status.textContent = !shapes.size
      ? "No ZIP boundaries here. Pan toward Marietta or use the ZIP list."
      : `Census ZCTA ${release}. Click ZIPs to select; outlines approximate ZIP areas. Missing polygons remain selectable in the list.`;
  }
  async function load() {
    controller?.abort();
    const view = map.getBounds(), detail = map.getZoom() < 10 ? "coarse" : "fine";
    const {polygons, areas} = cache[detail];
    if (areas.some(area => area.contains(view))) return show(polygons);
    controller = new AbortController();
    const b = view.pad(0.25), url = new URL(map.getContainer().dataset.boundariesUrl, location.href);
    const west = Math.max(b.getWest(), -180), east = Math.min(b.getEast(), 180);
    const south = Math.max(b.getSouth(), -90), north = Math.min(b.getNorth(), 90);
    url.searchParams.set("bbox", [west, south, east, north].join(","));
    url.searchParams.set("detail", detail);
    try {
      const response = await fetch(url, {signal: controller.signal});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Boundaries unavailable.");
      if (!surface.isConnected && !pending) draw.disabled = false;
      release = data.metadata.release;
      data.features.forEach(feature => {
        const zip = feature.properties.zip;
        if (!polygons.has(zip)) polygons.set(zip, polygonFor(feature));
      });
      areas.push(L.latLngBounds([south, west], [north, east]));
      show(polygons);
    } catch (error) {
      if (error.name !== "AbortError") status.textContent = `${error.message}`;
    }
  }
  // A wheel gesture can end several zooms in a row. Load once it settles.
  map.on("moveend", () => { clearTimeout(timer); timer = setTimeout(load, 120); });
  load();
})();
