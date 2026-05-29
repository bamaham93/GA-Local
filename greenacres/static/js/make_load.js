// make_load.js – auto-update load number when year changes

(function () {
  "use strict";

  var yearInput = document.getElementById("id_year");
  var loadNumberInput = document.getElementById("id_load_number");
  var nextNumberUrl = document.getElementById("make-load-form").dataset.nextNumberUrl;

  if (!yearInput || !loadNumberInput || !nextNumberUrl) return;

  yearInput.addEventListener("change", function () {
    var year = yearInput.value.trim();
    if (!year || isNaN(parseInt(year, 10))) return;

    fetch(nextNumberUrl + "?year=" + encodeURIComponent(year), {
      credentials: "same-origin",
    })
      .then(function (resp) {
        return resp.json();
      })
      .then(function (data) {
        if (data.next_number !== undefined) {
          loadNumberInput.value = data.next_number;
        }
      })
      .catch(function () {
        // silently ignore network errors; user can correct the field manually
      });
  });
})();
