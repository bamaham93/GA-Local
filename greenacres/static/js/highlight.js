/*
 * Replay an Animate.css animation on an element.
 *
 * Example: highlight(document.querySelector('#email-field'), 'headShake');
 */
(function () {
  'use strict';

  function highlight(element, animation) {
    if (!(element instanceof Element)) {
      return;
    }

    var animationName = animation || 'flash';
    var classes = ['animate__animated', 'animate__' + animationName];

    element.classList.remove.apply(element.classList, classes);
    void element.offsetWidth; // Force a reflow so the animation can replay.
    element.classList.add.apply(element.classList, classes);

    element.addEventListener('animationend', function () {
      element.classList.remove.apply(element.classList, classes);
    }, { once: true });
  }

  window.highlight = highlight;
}());

