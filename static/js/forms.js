/*
 * forms.js - Client-side validation for every form marked data-validate.
 *
 * It checks the input before anything is sent, so the user gets an instant,
 * specific message next to the field. The server checks everything again in
 * validators.py, because a browser check can always be skipped.
 */
(function () {
  "use strict";

  var NAME_PATTERN = /^[A-Za-z0-9 &'.,#()\/-]+$/;
  var MONEY_PATTERN = /^\d+(\.\d{1,2})?$/;
  var MAX_UPLOAD_BYTES = 1024 * 1024;

  function labelFor(field) {
    var label = field.form.querySelector('label[for="' + field.id + '"]');
    return label ? label.textContent.trim() : "This field";
  }

  function check(field) {
    var value = (field.value || "").trim();
    var label = labelFor(field);

    if (field.required && field.type !== "file" && value === "") {
      return field.tagName === "SELECT" ? "Choose a " + label.toLowerCase() + "." : label + " is required.";
    }
    if (value === "" && field.type !== "file") return "";

    if (field.minLength > 0 && value.length < field.minLength) {
      return label + " needs at least " + field.minLength + " characters.";
    }
    if (field.hasAttribute("data-name") && !NAME_PATTERN.test(value)) {
      return label + " can only use letters, numbers, spaces and & ' . , # ( ) / -";
    }
    if (field.type === "date") {
      if (field.max && value > field.max) return "The date can't be in the future.";
      if (field.min && value < field.min) return "Dates older than one year can't be added.";
    }
    if (field.hasAttribute("data-money")) {
      var cleaned = value.replace(/[$,]/g, "");
      if (!MONEY_PATTERN.test(cleaned)) return "Enter a number like 1250 or 1250.50.";
      var amount = parseFloat(cleaned);
      var min = parseFloat(field.getAttribute("data-min") || "0");
      var max = parseFloat(field.getAttribute("data-max") || "Infinity");
      if (amount < min) return label + " has to be at least $" + min.toLocaleString() + ".";
      if (amount > max) return label + " can't be more than $" + max.toLocaleString() + ". Check for a typo.";
    }
    if (field.hasAttribute("data-csv")) {
      var file = field.files && field.files[0];
      if (!file) return "Choose a CSV file to upload.";
      if (!/\.csv$/i.test(file.name)) return "Only .csv files can be imported.";
      if (file.size > MAX_UPLOAD_BYTES) return "That file is over 1 MB. Split it into smaller files.";
    }
    return "";
  }

  function show(field, message) {
    var box = field.form.querySelector('[data-error-for="' + field.name + '"]');
    field.classList.toggle("is-invalid", Boolean(message));
    field.setAttribute("aria-invalid", message ? "true" : "false");
    if (box) {
      box.textContent = message;
      box.hidden = !message;
    }
  }

  document.querySelectorAll("form[data-validate]").forEach(function (form) {
    var fields = form.querySelectorAll("input:not([type=hidden]), select, textarea");
    var tried = false;

    fields.forEach(function (field) {
      var event = field.type === "file" || field.tagName === "SELECT" ? "change" : "input";
      field.addEventListener(event, function () { if (tried) show(field, check(field)); });
      field.addEventListener("blur", function () { if (tried) show(field, check(field)); });
    });

    form.addEventListener("submit", function (e) {
      tried = true;
      var firstBad = null;
      fields.forEach(function (field) {
        var message = check(field);
        show(field, message);
        if (message && !firstBad) firstBad = field;
      });
      if (firstBad) {
        e.preventDefault();
        firstBad.focus();
        return;
      }
      var button = form.querySelector('button[type="submit"]');
      if (button) {                      // stops a double click from saving the sale twice
        button.disabled = true;
        button.textContent = "Saving…";
      }
    });
  });

  var fileInput = document.getElementById("file");
  var fileName = document.getElementById("fileName");
  if (fileInput && fileName) {
    fileInput.addEventListener("change", function () {
      if (fileInput.files[0]) fileName.textContent = fileInput.files[0].name;
    });
  }
})();
