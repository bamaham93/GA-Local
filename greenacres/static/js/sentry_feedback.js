/* global Sentry */
(function () {
  "use strict";

  window.sentryOnLoad = function () {
    if (!window.Sentry) {
      return;
    }

    // This loader is for voluntary feedback only.  The existing server SDK
    // remains responsible for error reporting; do not capture browser events
    // or identify users automatically from this internal application.
    window.Sentry.init({ defaultIntegrations: false });

    window.Sentry.lazyLoadIntegration("feedbackIntegration")
      .then(function (feedbackIntegration) {
        var feedback = feedbackIntegration({
          autoInject: false,
          enableScreenshot: false,
          colorScheme: "system",
          showEmail: false,
          showName: true,
          isNameRequired: true,
          formTitle: "Send CrossCut feedback",
          messageLabel: "What would you like us to know?",
          messagePlaceholder: "Describe the problem or idea. Do not include customer, payment, or password information.",
          submitButtonLabel: "Send feedback",
          successMessageText: "Thanks — your feedback has been sent.",
        });
        window.Sentry.addIntegration(feedback);

        var attach = function () {
          var button = document.getElementById("sentry-feedback-button");
          if (button) {
            feedback.attachTo(button);
          }
        };

        if (document.readyState === "loading") {
          document.addEventListener("DOMContentLoaded", attach, { once: true });
        } else {
          attach();
        }
      })
      .catch(function () {
        // Feedback is optional.  Leave the rest of the app usable if Sentry's
        // CDN is unavailable or its feedback module cannot be loaded.
      });
  };
})();
