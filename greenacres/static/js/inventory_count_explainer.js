(function () {
  "use strict";

  function number(value) {
    var parsed = Number(value || 0);
    return Number.isFinite(parsed) ? parsed : 0;
  }

  function quantity(value) {
    var rounded = Math.round(number(value) * 1000) / 1000;
    return rounded === 0 ? "0" : String(rounded);
  }

  function escapeText(value) {
    return String(value || "").replace(/[&<>"']/g, function (character) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" }[character];
    });
  }

  function thickness(value, maximum) {
    if (value === 0) return 2;
    return Math.max(12, Math.round((Math.abs(value) / maximum) * 72));
  }

  function line(className, x1, y1, x2, y2, width) {
    return '<path class="' + className + '" d="M ' + x1 + ' ' + y1 + ' C ' + (x1 + 85) + ' ' + y1 + ', ' + (x2 - 85) + ' ' + y2 + ', ' + x2 + ' ' + y2 + '" stroke-width="' + width + '" stroke-linecap="round" fill="none" />';
  }

  function label(x, y, title, detail, anchor) {
    anchor = anchor || "start";
    return '<text x="' + x + '" y="' + y + '" text-anchor="' + anchor + '" class="flow-label">' + escapeText(title) + '</text>' +
      '<text x="' + x + '" y="' + (y + 17) + '" text-anchor="' + anchor + '" class="flow-subtitle">' + escapeText(detail) + '</text>';
  }

  function renderFlow(container) {
    var data = container.dataset;
    var processed = number(data.processed);
    var orderedIn = number(data.orderedIn);
    var received = number(data.received);
    var orderedOut = number(data.orderedOut);
    var shipped = number(data.shipped);
    var onHand = number(data.onHand);
    var openPurchase = orderedIn - received;
    var openSales = orderedOut - shipped;
    var drawnOnHand = Math.max(0, onHand);
    var maximum = Math.max(1, Math.abs(processed), Math.abs(received), Math.abs(shipped), Math.abs(drawnOnHand), Math.abs(openPurchase), Math.abs(openSales));
    var negativeStock = onHand < 0;
    var product = data.product || "this product";
    var onHandTitle = negativeStock ? "On hand: " + quantity(onHand) + " (drawn as 0)" : "On hand: " + quantity(onHand);
    var marker = negativeStock && shipped > processed + received
      ? '<path class="flow-negative" d="M 560 163 l 11 19 h -22 z" /><text x="575" y="179" class="flow-subtitle">shipped from nowhere</text>'
      : "";
    var svg = '<svg viewBox="0 0 980 330" role="img" aria-labelledby="flow-title flow-description">' +
      '<title id="flow-title">Count flow for ' + escapeText(product) + '</title>' +
      '<desc id="flow-description">Processed and received quantities flow into On Hand. Shipped quantities flow out. Open purchase and sales orders are dashed because they have not happened yet.</desc>' +
      '<defs><marker id="count-flow-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="currentColor" /></marker></defs>' +
      '<text x="45" y="26" class="flow-subtitle">IN</text><text x="490" y="26" text-anchor="middle" class="flow-subtitle">COUNT TAB</text><text x="920" y="26" text-anchor="end" class="flow-subtitle">OUT</text>' +
      line("flow-posted", 235, 98, 428, 126, thickness(processed, maximum)) +
      line("flow-unposted", 235, 170, 428, 154, thickness(received, maximum)) +
      line(negativeStock ? "flow-negative" : "flow-unposted", 552, 148, 745, 170, thickness(shipped, maximum)) +
      line("flow-posted", 552, 126, 745, 98, thickness(drawnOnHand, maximum)) +
      '<rect x="428" y="72" width="124" height="130" rx="7" fill="#e6f0ef" stroke="#287b78" stroke-width="2" />' +
      '<text x="490" y="128" text-anchor="middle" class="flow-label">Processed</text><text x="490" y="148" text-anchor="middle" class="flow-caption">' + quantity(processed) + '</text>' +
      label(38, 92, "Counted", quantity(processed) + " posted stock") +
      label(38, 164, "Received", quantity(received) + " unprocessed receipt") +
      label(942, 92, onHandTitle, "EBMS Count tab", "end") +
      label(942, 164, "Shipped", quantity(shipped) + " unprocessed invoice", "end") +
      marker +
      '<line class="flow-open" x1="235" y1="263" x2="428" y2="263" stroke-width="' + thickness(openPurchase, maximum) + '" />' +
      '<line class="flow-open" x1="552" y1="263" x2="745" y2="263" stroke-width="' + thickness(openSales, maximum) + '" />' +
      label(38, 255, "On order", quantity(openPurchase) + " open PO, not received") +
      label(942, 255, "Not shipped", quantity(openSales) + " open sales order", "end") +
      '<text x="490" y="307" text-anchor="middle" class="flow-caption">Balance: Processed ' + quantity(processed) + ' + Received ' + quantity(received) + ' = Shipped ' + quantity(shipped) + ' + On hand ' + quantity(onHand) + '</text>' +
      '</svg>';
    container.innerHTML = svg;
  }

  function copyExplanation(button) {
    var target = document.getElementById(button.dataset.copyExplanation);
    var status = button.parentElement.querySelector("[data-copy-status]");
    if (!target) return;
    function success() { if (status) status.textContent = "Copied."; }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(target.value).then(success).catch(function () {
        target.select(); document.execCommand("copy"); success();
      });
    } else {
      target.select(); document.execCommand("copy"); success();
    }
  }

  function loadManual(button) {
    var fieldNames = ["product_id", "processed", "ordered_in", "received", "ordered_out", "shipped", "net_ordered", "on_hand"];
    fieldNames.forEach(function (field) {
      var input = document.getElementById("id_manual-" + field);
      var dataName = field === "product_id" ? "product" : field.replace(/_([a-z])/g, function (_, letter) { return letter.toUpperCase(); });
      if (input && button.dataset[dataName] !== undefined) input.value = button.dataset[dataName];
    });
    var warehouse = document.getElementById("id_manual-warehouse");
    if (warehouse && button.dataset.warehouse) warehouse.value = button.dataset.warehouse;
    var heading = document.querySelector(".count-explainer-card h2");
    if (heading) heading.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-count-flow]").forEach(renderFlow);
    document.querySelectorAll("[data-copy-explanation]").forEach(function (button) {
      button.addEventListener("click", function () { copyExplanation(button); });
    });
    document.querySelectorAll("[data-load-manual]").forEach(function (button) {
      button.addEventListener("click", function () { loadManual(button); });
    });
  });
})();

