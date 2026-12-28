/* One tap: choosing the photo already sends it. Without JavaScript the form keeps its button. */
(function () {
  "use strict";
  var form = document.getElementById("try-form");
  if (!form) return;
  var input = document.getElementById("try-file");
  var loading = document.getElementById("try-loading");
  var message = document.getElementById("try-error");
  form.classList.add("try-js");
  input.addEventListener("change", function () {
    var file = input.files && input.files[0];
    if (!file) return;
    if (["image/jpeg", "image/png", "image/webp"].indexOf(file.type) < 0 || file.size > 10 * 1024 * 1024) {
      message.textContent = form.getAttribute("data-invalid");
      message.hidden = false;
      input.value = "";
      return;
    }
    message.hidden = true;
    form.hidden = true;
    loading.hidden = false;
    form.submit();
  });
  window.addEventListener("pageshow", function (e) {
    if (e.persisted) { form.hidden = false; loading.hidden = true; input.value = ""; }
  });
}());
