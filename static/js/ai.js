/*
 * ai.js - Buttons marked data-ai ask Flask for AI-written text.
 *
 * The browser only ever talks to this app's own /api/ai/... routes. Flask
 * gathers the numbers, calls OpenAI with the key from the server's
 * environment, saves the result in SQLite and sends back JSON. The key never
 * reaches the browser.
 */
(function () {
  "use strict";

  var token = document.querySelector('meta[name="csrf-token"]').getAttribute("content");

  document.querySelectorAll("[data-ai]").forEach(function (button) {
    button.addEventListener("click", function () {
      var target = document.getElementById(button.getAttribute("data-ai-target"));
      var original = button.textContent;
      button.disabled = true;
      button.textContent = "Writing…";
      target.hidden = false;
      target.classList.remove("is-error");
      target.classList.add("is-loading");

      fetch(button.getAttribute("data-ai"), {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": token },
        body: button.getAttribute("data-ai-body") || "{}",
        credentials: "same-origin"
      })
        .then(function (response) { return response.json(); })
        .then(function (data) {
          target.classList.remove("is-loading");
          if (data.ok) {
            target.textContent = data.text;            // textContent, never innerHTML: AI output can't inject HTML
            var meta = document.getElementById("summaryMeta");
            if (meta && target.id === "summaryText") meta.textContent = "Written just now";
          } else {
            target.textContent = data.error;
            target.classList.add("is-error");
          }
        })
        .catch(function () {
          target.classList.remove("is-loading");
          target.textContent = "Couldn't reach QuotaPulse. Check your connection and try again.";
          target.classList.add("is-error");
        })
        .finally(function () {
          button.disabled = false;
          button.textContent = original;
        });
    });
  });
})();
