/* CAFE SHQ - JavaScript cho màn hình kho.
 * - Danh sách tồn kho: điền modal sửa, xác nhận xóa.
 * - Tạo phiếu nhập: lọc client, thêm/xóa dòng, tạo nhanh mặt hàng (fetch JSON + X-CSRFToken),
 *   dựng input ẩn lines-N-* khi submit, in phiếu.
 * Server luôn kiểm tra lại toàn bộ dữ liệu; JS chỉ hỗ trợ trải nghiệm.
 */
(function () {
  "use strict";

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  // ---------- Xác nhận cho form xóa ----------
  document.querySelectorAll("form.js-confirm").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      var msg = form.getAttribute("data-confirm") || "Bạn có chắc chắn?";
      if (!window.confirm(msg)) {
        e.preventDefault();
      }
    });
  });

  // ---------- Modal sửa nguyên liệu ----------
  var editForm = document.getElementById("editForm");
  if (editForm) {
    document.querySelectorAll(".js-edit-nl").forEach(function (btn) {
      btn.addEventListener("click", function () {
        editForm.setAttribute("action", btn.dataset.action);
        document.getElementById("editTen").value = btn.dataset.ten || "";
        document.getElementById("editDonVi").value = btn.dataset.donvi || "";
        document.getElementById("editTon").value = btn.dataset.ton || "0";
        document.getElementById("editMin").value = btn.dataset.min || "0";
      });
    });
  }

  // ---------- Nút in ----------
  var btnPrint = document.getElementById("btnPrint");
  if (btnPrint) {
    btnPrint.addEventListener("click", function () { window.print(); });
  }

  // ---------- Tạo phiếu nhập ----------
  var phieuForm = document.getElementById("phieuForm");
  var nlList = document.getElementById("nlList");
  if (!phieuForm || !nlList) {
    return;
  }

  var linesBox = document.getElementById("phieuLines");
  var emptyBox = document.getElementById("phieuEmpty");
  var hiddenBox = document.getElementById("hiddenLines");
  var tpl = document.getElementById("lineTemplate");
  var filterInput = document.getElementById("nlFilter");
  var nlEmpty = document.getElementById("nlEmpty");

  function normalize(s) {
    return (s || "").toString().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d");
  }

  function refreshEmptyState() {
    var hasLines = linesBox.children.length > 0;
    emptyBox.classList.toggle("d-none", hasLines);
    nlList.querySelectorAll(".nl-item").forEach(function (item) {
      item.classList.toggle("in-phieu", !!findLine(item.dataset.ma));
    });
  }

  function findLine(maNL) {
    return linesBox.querySelector('.phieu-line[data-ma="' + String(maNL) + '"]');
  }

  function addLine(item, qty, price) {
    var existing = findLine(item.maNL);
    if (existing) {
      var q = existing.querySelector(".line-qty");
      q.focus();
      q.select();
      existing.classList.remove("flash-focus");
      void existing.offsetWidth;
      existing.classList.add("flash-focus");
      return existing;
    }
    var node = tpl.content.firstElementChild.cloneNode(true);
    node.dataset.ma = String(item.maNL);
    node.querySelector(".nl-name").textContent = item.tenNL;
    node.querySelector(".nl-unit").textContent = item.donVi;
    var qtyInput = node.querySelector(".line-qty");
    var priceInput = node.querySelector(".line-price");
    qtyInput.value = qty !== undefined && qty !== null ? qty : "1";
    priceInput.value = price !== undefined && price !== null ? price : "";
    node.querySelector(".line-remove").addEventListener("click", function () {
      node.remove();
      refreshEmptyState();
    });
    linesBox.appendChild(node);
    refreshEmptyState();
    return node;
  }

  function bindListItem(btn) {
    btn.addEventListener("click", function () {
      var line = addLine({ maNL: btn.dataset.ma, tenNL: btn.dataset.ten, donVi: btn.dataset.donvi });
      var qty = line.querySelector(".line-qty");
      qty.focus();
      qty.select();
    });
  }
  nlList.querySelectorAll(".nl-item").forEach(bindListItem);

  // Lọc phía client
  function applyFilter() {
    var keyword = normalize(filterInput.value.trim());
    var visible = 0;
    nlList.querySelectorAll(".nl-item").forEach(function (item) {
      var match = !keyword || normalize(item.dataset.ten).indexOf(keyword) !== -1 || normalize(item.dataset.donvi).indexOf(keyword) !== -1;
      item.classList.toggle("d-none", !match);
      if (match) { visible += 1; }
    });
    nlEmpty.classList.toggle("d-none", visible > 0);
  }
  if (filterInput) {
    filterInput.addEventListener("input", applyFilter);
    filterInput.addEventListener("search", applyFilter);
  }

  // Khôi phục dữ liệu đã nhập khi server trả lỗi
  try {
    var prefill = JSON.parse(document.getElementById("prefillData").textContent || "[]");
    prefill.forEach(function (row) {
      addLine({ maNL: row.maNL, tenNL: row.tenNL, donVi: row.donVi }, row.soLuong, row.donGiaNhap);
    });
  } catch (err) {
    /* bỏ qua dữ liệu khôi phục lỗi */
  }
  refreshEmptyState();

  // Tạo mới mặt hàng qua fetch JSON (không mất các dòng đang nhập)
  var createForm = document.getElementById("createNlForm");
  if (createForm) {
    createForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var errorBox = document.getElementById("createNlError");
      var btn = document.getElementById("btnCreateNl");
      errorBox.classList.add("d-none");
      var payload = {
        tenNL: document.getElementById("newTen").value.trim(),
        donVi: document.getElementById("newDonVi").value.trim(),
        mucTonToiThieu: document.getElementById("newMin").value.trim() || "0"
      };
      if (!payload.tenNL || !payload.donVi) {
        errorBox.textContent = "Vui lòng nhập tên và đơn vị của mặt hàng.";
        errorBox.classList.remove("d-none");
        return;
      }
      btn.disabled = true;
      fetch(createForm.dataset.url, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "Accept": "application/json",
          "X-CSRFToken": csrfToken()
        },
        body: JSON.stringify(payload)
      })
        .then(function (res) {
          return res.json().catch(function () { return { ok: false, error: "Phản hồi không hợp lệ từ máy chủ." }; });
        })
        .then(function (data) {
          if (!data.ok) {
            errorBox.textContent = data.error || "Không thể tạo mặt hàng.";
            errorBox.classList.remove("d-none");
            return;
          }
          var item = data.item;
          var newBtn = document.createElement("button");
          newBtn.type = "button";
          newBtn.className = "nl-item";
          newBtn.dataset.ma = String(item.maNL);
          newBtn.dataset.ten = item.tenNL;
          newBtn.dataset.donvi = item.donVi;
          var nameSpan = document.createElement("span");
          nameSpan.className = "nl-name";
          nameSpan.textContent = item.tenNL;
          var unitSpan = document.createElement("span");
          unitSpan.className = "nl-unit";
          unitSpan.textContent = item.donVi;
          newBtn.appendChild(nameSpan);
          newBtn.appendChild(unitSpan);
          nlList.insertBefore(newBtn, nlList.firstChild);
          bindListItem(newBtn);
          addLine(item);
          applyFilter();
          createForm.reset();
          document.getElementById("newMin").value = "5";
          var modalEl = document.getElementById("createNlModal");
          var modal = window.bootstrap ? window.bootstrap.Modal.getOrCreateInstance(modalEl) : null;
          if (modal) { modal.hide(); }
        })
        .catch(function () {
          errorBox.textContent = "Không kết nối được máy chủ, vui lòng thử lại.";
          errorBox.classList.remove("d-none");
        })
        .finally(function () { btn.disabled = false; });
    });
  }

  // Submit: kiểm tra sơ bộ và dựng input ẩn lines-N-*
  phieuForm.addEventListener("submit", function (e) {
    var lines = linesBox.querySelectorAll(".phieu-line");
    hiddenBox.innerHTML = "";
    if (lines.length === 0) {
      e.preventDefault();
      window.alert("Phiếu nhập phải có ít nhất 1 mặt hàng.");
      return;
    }
    var valid = true;
    lines.forEach(function (line, idx) {
      var qtyInput = line.querySelector(".line-qty");
      var priceInput = line.querySelector(".line-price");
      var qty = parseFloat(qtyInput.value);
      var price = priceInput.value.trim() === "" ? 0 : parseFloat(priceInput.value);
      var qtyOk = !isNaN(qty) && qty > 0;
      var priceOk = !isNaN(price) && price >= 0;
      qtyInput.classList.toggle("is-invalid", !qtyOk);
      priceInput.classList.toggle("is-invalid", !priceOk);
      if (!qtyOk || !priceOk) { valid = false; }
      [["maNL", line.dataset.ma], ["soLuong", qtyInput.value.trim()], ["donGiaNhap", priceInput.value.trim() || "0"]].forEach(function (pair) {
        var input = document.createElement("input");
        input.type = "hidden";
        input.name = "lines-" + idx + "-" + pair[0];
        input.value = pair[1];
        hiddenBox.appendChild(input);
      });
    });
    if (!valid) {
      e.preventDefault();
      hiddenBox.innerHTML = "";
      window.alert("Số lượng phải lớn hơn 0 và đơn giá nhập không được âm.");
      return;
    }
    var submitBtn = document.getElementById("btnSubmitPhieu");
    if (submitBtn) {
      setTimeout(function () { submitBtn.disabled = true; }, 0);
    }
  });
})();
