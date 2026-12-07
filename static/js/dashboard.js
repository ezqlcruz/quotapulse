/*
 * dashboard.js - Draws the pace chart.
 *
 * Request-response flow: the page loads, this script calls GET /api/pace on
 * our own Flask server, Flask reads the month's sales from SQLite, logic.py
 * builds the cumulative series using the selling days from the holiday API,
 * and JSON comes back here to be drawn with Chart.js (served from /static,
 * not a CDN).
 */
(function () {
  "use strict";

  var canvas = document.getElementById("paceChart");
  if (!canvas || !window.Chart) return;

  var status = document.getElementById("chartStatus");
  var css = getComputedStyle(document.documentElement);
  var color = function (name) { return css.getPropertyValue(name).trim(); };
  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var money = function (v) { return "$" + Math.round(v).toLocaleString(); };

  fetch("/api/pace?month=" + encodeURIComponent(canvas.getAttribute("data-month")), { credentials: "same-origin" })
    .then(function (response) {
      if (!response.ok) throw new Error("HTTP " + response.status);
      return response.json();
    })
    .then(function (data) {
      Chart.defaults.font.family = css.getPropertyValue("--font-body");
      Chart.defaults.color = color("--ink-2");

      new Chart(canvas, {
        type: "line",
        data: {
          labels: data.labels,
          datasets: [
            {
              label: "Sold", data: data.actual, borderColor: color("--cobalt"), borderWidth: 3,
              backgroundColor: color("--cobalt-wash"), fill: "origin", tension: 0.25,
              pointRadius: 0, pointHoverRadius: 5, spanGaps: false
            },
            {
              label: "Quota pace", data: data.target, borderColor: color("--ink"), borderWidth: 1.5,
              borderDash: [2, 4], pointRadius: 0, fill: false
            },
            {
              label: "Forecast", data: data.forecast, borderColor: color("--cobalt"), borderWidth: 2,
              borderDash: [7, 6], pointRadius: 0, fill: false
            }
          ]
        },
        options: {
          maintainAspectRatio: false,
          animation: still ? false : { duration: 900, easing: "easeOutQuart" },
          interaction: { mode: "index", intersect: false },
          plugins: {
            legend: { display: false },
            tooltip: {
              backgroundColor: color("--ink"), padding: 10, displayColors: false,
              callbacks: {
                label: function (ctx) { return ctx.parsed.y == null ? null : ctx.dataset.label + ": " + money(ctx.parsed.y); }
              }
            }
          },
          scales: {
            x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 8 } },
            y: {
              beginAtZero: true, border: { display: false },
              grid: { color: color("--steel-3") },
              ticks: { maxTicksLimit: 5, callback: function (v) { return "$" + (v / 1000).toLocaleString() + "k"; } }
            }
          }
        }
      });
    })
    .catch(function () {
      status.hidden = false;
      status.textContent = "The chart couldn't load. The numbers above are still current.";
    });
})();
