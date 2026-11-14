/*
 * Replay an Animate.css animation on an element.
 *
 * Example: highlight(document.querySelector('#email-field'), 'headShake');
 */
(function () {
  'use strict';

  var activeAnimations = new WeakMap();

  function clearAnimation(element) {
    var activeAnimation = activeAnimations.get(element);
    if (!activeAnimation) {
      return;
    }

    element.classList.remove.apply(element.classList, activeAnimation.classes);
    element.removeEventListener('animationend', activeAnimation.cleanup);
    activeAnimations.delete(element);
  }

  function highlight(element, animation) {
    if (!(element instanceof Element)) {
      return;
    }

    var animationName = animation || 'flash';
    var classes = ['animate__animated', 'animate__' + animationName];

    clearAnimation(element);
    element.classList.remove.apply(element.classList, classes);
    void element.offsetWidth; // Force a reflow so the animation can replay.
    element.classList.add.apply(element.classList, classes);

    var cleanup = function () {
      element.classList.remove.apply(element.classList, classes);
      activeAnimations.delete(element);
    };
    activeAnimations.set(element, { classes: classes, cleanup: cleanup });
    element.addEventListener('animationend', cleanup, { once: true });
  }

  window.highlight = highlight;
}());
