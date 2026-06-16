(function () {
  function clamp(value, min, max) {
    return Math.min(Math.max(value, min), max);
  }

  function easeOutCubic(value) {
    return 1 - Math.pow(1 - value, 3);
  }

  function render(counter, value, minDigits) {
    var digits = String(value).padStart(minDigits, "0").split("");
    counter.innerHTML = digits
      .map(function (digit, index) {
        return [
          '<span class="flapper-digit" style="--flap-index: ' + index + '">',
          '<span class="flapper-digit-face flapper-digit-top">' + digit + "</span>",
          '<span class="flapper-digit-face flapper-digit-bottom">' + digit + "</span>",
          '<span class="flapper-digit-hinge" aria-hidden="true"></span>',
          "</span>",
        ].join("");
      })
      .join("");
  }

  function animate(counter) {
    var target = parseInt(counter.dataset.count || "0", 10);
    var minDigits = parseInt(counter.dataset.minDigits || "2", 10);
    var prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    target = Number.isNaN(target) ? 0 : Math.max(target, 0);
    minDigits = Number.isNaN(minDigits) ? 2 : clamp(minDigits, 1, 6);

    if (prefersReducedMotion || target === 0) {
      render(counter, target, minDigits);
      return;
    }

    var duration = clamp(650 + target * 18, 900, 1800);
    var start = null;
    var lastValue = -1;

    function tick(timestamp) {
      if (start === null) start = timestamp;
      var progress = clamp((timestamp - start) / duration, 0, 1);
      var nextValue = Math.round(easeOutCubic(progress) * target);

      if (nextValue !== lastValue) {
        render(counter, nextValue, minDigits);
        counter.classList.remove("is-flipping");
        counter.classList.remove("is-lit");
        void counter.offsetWidth;
        counter.classList.add("is-flipping");
        counter.classList.add("is-lit");
        lastValue = nextValue;
      }

      if (progress < 1) {
        window.requestAnimationFrame(tick);
      }
    }

    render(counter, 0, minDigits);
    window.requestAnimationFrame(tick);
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".flapper-counter").forEach(animate);
  });
})();
