/* EduCycle front-end behaviour (no framework; Bootstrap 5 bundle required).
 *
 * Features driven by data attributes so templates stay declarative:
 *   form.needs-validation             Bootstrap client-side validation
 *   button[data-loading-text]         spinner + disable on submit (prevents double submit)
 *   form[data-confirm="message"]      confirmation dialog before submitting
 *   [data-show-when="field:val1,val2"] show a block only for matching field values
 *   input[data-image-preview="#img"]  preview a chosen image before upload
 *   .alert[data-autodismiss]          success messages fade out after a few seconds
 */
(function () {
  "use strict";

  // ---- Confirmation dialog ------------------------------------------------
  var confirmModalEl = document.getElementById("ecConfirmModal");
  var confirmModal = confirmModalEl ? new bootstrap.Modal(confirmModalEl) : null;
  var pendingForm = null;

  function askConfirmation(form) {
    if (!confirmModal) {
      return window.confirm(form.dataset.confirm);
    }
    pendingForm = form;
    confirmModalEl.querySelector("[data-confirm-message]").textContent = form.dataset.confirm;
    var okBtn = confirmModalEl.querySelector("[data-confirm-ok]");
    okBtn.textContent = form.dataset.confirmButton || "Confirm";
    okBtn.className = "btn " + (form.dataset.confirmVariant === "danger" ? "btn-danger" : "btn-primary");
    confirmModal.show();
    return false;
  }

  if (confirmModalEl) {
    confirmModalEl.querySelector("[data-confirm-ok]").addEventListener("click", function () {
      if (pendingForm) {
        pendingForm.dataset.confirmed = "true";
        confirmModal.hide();
        if (typeof pendingForm.requestSubmit === "function") {
          pendingForm.requestSubmit();
        } else {
          pendingForm.submit();
        }
      }
    });
    confirmModalEl.addEventListener("hidden.bs.modal", function () {
      if (pendingForm && pendingForm.dataset.confirmed !== "true") {
        pendingForm = null;
      }
    });
  }

  // ---- Loading state ------------------------------------------------------
  function setLoading(form) {
    form.querySelectorAll("button[type=submit][data-loading-text]").forEach(function (btn) {
      btn.disabled = true;
      btn.setAttribute("aria-busy", "true");
      btn.innerHTML =
        '<span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>' +
        btn.dataset.loadingText;
    });
  }

  // ---- Central submit handler --------------------------------------------
  document.addEventListener("submit", function (event) {
    var form = event.target;

    if (form.classList.contains("needs-validation")) {
      if (!form.checkValidity()) {
        event.preventDefault();
        event.stopPropagation();
        form.classList.add("was-validated");
        var firstInvalid = form.querySelector(":invalid");
        if (firstInvalid) firstInvalid.focus();
        return;
      }
      form.classList.add("was-validated");
    }

    if (form.dataset.confirm && form.dataset.confirmed !== "true") {
      event.preventDefault();
      askConfirmation(form);
      return;
    }

    if (form.dataset.submitting === "true") {
      event.preventDefault();
      return;
    }
    form.dataset.submitting = "true";
    setLoading(form);
  });

  // Restore buttons if the user navigates back to a cached page
  window.addEventListener("pageshow", function (event) {
    if (event.persisted) window.location.reload();
  });

  // ---- Conditional fields -------------------------------------------------
  function updateConditional(container) {
    var spec = container.dataset.showWhen.split(":");
    var fieldName = spec[0];
    var allowed = spec[1].split(",");
    var form = container.closest("form") || document;
    var field = form.querySelector('[name="' + fieldName + '"]:checked') ||
                form.querySelector('select[name="' + fieldName + '"]') ||
                form.querySelector('input[name="' + fieldName + '"]:not([type=radio])');
    var visible = field ? allowed.indexOf(field.value) !== -1 : false;
    container.hidden = !visible;
    container.querySelectorAll("input, select, textarea").forEach(function (input) {
      input.disabled = !visible;
      if (input.dataset.requiredWhenShown !== undefined) input.required = visible;
    });
  }

  var conditionalBlocks = document.querySelectorAll("[data-show-when]");
  if (conditionalBlocks.length) {
    conditionalBlocks.forEach(updateConditional);
    document.addEventListener("change", function () {
      conditionalBlocks.forEach(updateConditional);
    });
  }

  // ---- Image preview ------------------------------------------------------
  document.querySelectorAll("input[type=file][data-image-preview]").forEach(function (input) {
    var preview = document.querySelector(input.dataset.imagePreview);
    if (!preview) return;
    input.addEventListener("change", function () {
      var file = input.files && input.files[0];
      if (!file || !file.type.startsWith("image/")) {
        preview.hidden = true;
        return;
      }
      var url = URL.createObjectURL(file);
      preview.src = url;
      preview.hidden = false;
      preview.onload = function () { URL.revokeObjectURL(url); };
    });
  });

  // ---- File size limit (checked again on the server) ----------------------
  document.querySelectorAll("input[type=file][data-max-bytes]").forEach(function (input) {
    input.addEventListener("change", function () {
      var file = input.files && input.files[0];
      var tooBig = file && file.size > Number(input.dataset.maxBytes);
      input.setCustomValidity(tooBig ? "The image must be 5 MB or smaller." : "");
      if (tooBig) {
        input.classList.add("is-invalid");
        var feedback = document.getElementById(input.id + "-error");
        if (feedback) feedback.textContent = "The image must be 5 MB or smaller.";
      }
    });
  });

  // ---- Filter forms that apply as soon as a choice changes -----------------
  document.querySelectorAll("form[data-autosubmit]").forEach(function (form) {
    form.addEventListener("change", function (event) {
      var field = event.target;
      if (!field.matches("select, input[type=radio], input[type=checkbox]")) return;
      if (field.hasAttribute("data-no-autosubmit")) return;
      if (typeof form.requestSubmit === "function") { form.requestSubmit(); } else { form.submit(); }
    });
  });

  // ---- Show / hide password -----------------------------------------------
  document.querySelectorAll("[data-toggle-password]").forEach(function (btn) {
    var input = document.querySelector(btn.dataset.togglePassword);
    if (!input) return;
    btn.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.setAttribute("aria-pressed", show ? "true" : "false");
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
      btn.querySelector("i").className = show ? "bi bi-eye-slash" : "bi bi-eye";
    });
  });

  // ---- "Must match" fields (confirm password) -----------------------------
  document.querySelectorAll("input[data-match]").forEach(function (confirmInput) {
    var original = document.querySelector(confirmInput.dataset.match);
    if (!original) return;
    function check() {
      var mismatch = confirmInput.value !== "" && confirmInput.value !== original.value;
      confirmInput.setCustomValidity(mismatch ? "Passwords do not match." : "");
    }
    confirmInput.addEventListener("input", check);
    original.addEventListener("input", check);
    check();
  });

  // ---- Clear a server-side error once the user edits the field ------------
  document.addEventListener("input", function (event) {
    var field = event.target;
    if (field.classList && field.classList.contains("is-invalid")) {
      field.classList.remove("is-invalid");
      field.removeAttribute("aria-invalid");
    }
  });

  // ---- Auto-dismiss success messages --------------------------------------
  document.querySelectorAll(".alert[data-autodismiss]").forEach(function (alertEl) {
    setTimeout(function () {
      bootstrap.Alert.getOrCreateInstance(alertEl).close();
    }, 6000);
  });
})();
