/* CAFE SHQ - JavaScript giỏ hàng.
 * Các nút -/+/xóa đều là form POST nên vẫn chạy khi tắt JS; JS chỉ thêm xác nhận
 * và chống bấm "Thanh toán ngay" 2 lần.
 */
(function () {
  "use strict";

  document.querySelectorAll("form.js-cart-confirm").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      var msg = form.getAttribute("data-confirm") || "Bạn có chắc chắn?";
      if (!window.confirm(msg)) {
        e.preventDefault();
      }
    });
  });

  var checkoutForm = document.getElementById("checkoutForm");
  if (checkoutForm) {
    var submitted = false;
    checkoutForm.addEventListener("submit", function (e) {
      if (submitted) {
        e.preventDefault();
        return;
      }
      submitted = true;
      var btn = document.getElementById("btnCheckout");
      if (btn) {
        // Vô hiệu nút sau khi form đã được gửi đi
        setTimeout(function () {
          btn.disabled = true;
          btn.textContent = "Đang xử lý...";
        }, 0);
      }
    });
  }
})();
