/* CAFE SHQ - JavaScript dùng chung (giống ccapp/static/js/main.js) */
function togglePass(inputId, btn) {
  var input = document.getElementById(inputId);
  var icon = btn ? btn.querySelector("i") : null;
  if (!input || !icon) return;
  var show = input.type === "password";
  input.type = show ? "text" : "password";
  icon.classList.toggle("bi-eye-slash", !show);
  icon.classList.toggle("bi-eye", show);
}

(function () {
  "use strict";
  document.querySelectorAll('form[role="search"] input[type="search"][name="q"]').forEach(function (input) {
    var form = input.form;
    if (!form) return;
    var resetting = false;

    function resetIfCleared() {
      if (resetting || input.value.trim() !== "") return;
      var params = new URLSearchParams(window.location.search);
      var hadQuery = (params.get("q") || "").trim() !== "" || (input.defaultValue || "").trim() !== "";
      if (!hadQuery) return;

      resetting = true;
      var targetUrl = new URL(form.getAttribute("action") || window.location.pathname, window.location.origin);
      new FormData(form).forEach(function (val, key) {
        var strVal = (val || "").toString().trim();
        if (key !== "q" && strVal !== "") {
          targetUrl.searchParams.set(key, strVal);
        }
      });
      window.location.assign(targetUrl.pathname + targetUrl.search);
    }

    input.addEventListener("search", resetIfCleared);
    input.addEventListener("input", function (e) {
      if (!e.inputType && input.value === "") {
        resetIfCleared();
      }
    });
  });
})();
