/* CAFE SHQ - JavaScript cho màn hình kho. */
(function () {
  "use strict";

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  function normalize(s) {
    return (s || "").toString().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d");
  }

  function getUnitStep(donVi) {
    var u = normalize(donVi).trim();
    if (u === "kg") {
      return 0.5;
    }
    if (
      u === "lon" || u.indexOf("lon ") === 0 ||
      u === "hop" || u.indexOf("hop ") === 0 ||
      u === "goi" || u.indexOf("goi ") === 0 ||
      u === "chai" || u.indexOf("chai ") === 0
    ) {
      return 1;
    }
    return 1;
  }

  function isValidQty(rawStr) {
    var trimmed = (rawStr || "").trim();
    if (!trimmed || !/^\d+(\.\d{1,3})?$/.test(trimmed)) {
      return false;
    }
    return parseFloat(trimmed) > 0;
  }

  function escapeHtml(s) {
    return (s || "").toString()
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatNgayVN(isoStr) {
    var parts = (isoStr || "").split("-");
    if (parts.length === 3) {
      return parts[2] + "/" + parts[1] + "/" + parts[0];
    }
    var now = new Date();
    return String(now.getDate()).padStart(2, "0") + "/" + String(now.getMonth() + 1).padStart(2, "0") + "/" + now.getFullYear();
  }

  document.querySelectorAll("form.js-confirm").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      var msg = form.getAttribute("data-confirm") || "Bạn có chắc chắn?";
      if (!window.confirm(msg)) {
        e.preventDefault();
      }
    });
  });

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

  var btnPrint = document.getElementById("btnPrint");
  var phieuForm = document.getElementById("phieuForm");
  var nlList = document.getElementById("nlList");

  if (!phieuForm || !nlList) {
    return;
  }

  var linesBox = document.getElementById("phieuLines");
  var emptyBox = document.getElementById("phieuEmpty");
  var hiddenBox = document.getElementById("hiddenLines");
  var alertBox = document.getElementById("phieuAlert");
  var printSheet = document.getElementById("printPreviewSheet");
  var printModalEl = document.getElementById("printModal");
  var printModalBody = document.getElementById("printModalBody");
  var btnModalPrintNow = document.getElementById("btnModalPrintNow");
  var pdfExportForm = document.getElementById("pdfExportForm");
  var tpl = document.getElementById("lineTemplate");
  var filterInput = document.getElementById("nlFilter");
  var nlEmpty = document.getElementById("nlEmpty");

  function showFormError(msg) {
    if (alertBox) {
      alertBox.textContent = msg;
      alertBox.classList.remove("d-none");
      alertBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } else {
      window.alert(msg);
    }
  }

  function hideFormError() {
    if (alertBox) {
      alertBox.classList.add("d-none");
      alertBox.textContent = "";
    }
  }

  function validateLines() {
    var lines = linesBox.querySelectorAll(".phieu-line");
    if (lines.length === 0) {
      showFormError("Vui lòng chọn ít nhất 1 mặt hàng ở cột bên trái trước khi thực hiện.");
      return null;
    }
    var invalidMsg = "";
    var items = [];
    lines.forEach(function (line, idx) {
      var qtyInput = line.querySelector(".line-qty");
      var ten = line.querySelector(".nl-name").textContent;
      var donVi = line.querySelector(".nl-unit").textContent;
      var rawVal = qtyInput.value.trim();
      var qtyOk = isValidQty(rawVal);
      qtyInput.classList.toggle("is-invalid", !qtyOk);
      if (!qtyOk && !invalidMsg) {
        invalidMsg = "Số lượng của '" + ten + "' phải lớn hơn 0 và tối đa 3 chữ số thập phân.";
      }
      items.push({
        idx: idx + 1,
        maNL: line.dataset.ma,
        tenNL: ten,
        donVi: donVi,
        soLuongRaw: rawVal,
        soLuongText: qtyOk ? String(parseFloat(rawVal)) : rawVal
      });
    });
    if (invalidMsg) {
      showFormError(invalidMsg);
      return null;
    }
    hideFormError();
    return items;
  }

  function buildReceiptHtml(validated) {
    var rowsHtml = "";
    validated.forEach(function (row) {
      rowsHtml += "<tr>"
        + "<td style='text-align:center'>" + row.idx + "</td>"
        + "<td style='font-weight:600'>" + escapeHtml(row.tenNL) + "</td>"
        + "<td>" + escapeHtml(row.donVi) + "</td>"
        + "<td style='text-align:right;font-weight:600'>" + escapeHtml(row.soLuongText) + "</td>"
        + "</tr>";
    });
    var ngayEl = document.getElementById("ngayNhap");
    var ngayVN = formatNgayVN(ngayEl ? ngayEl.value : "");
    var nguoiLap = phieuForm.getAttribute("data-user") || "admin";
    return ""
      + "<div class='print-receipt-header'>"
      + "  <div>"
      + "    <div style='font-weight:700;letter-spacing:3px;font-size:18px;color:#7B3A10'>CAFE SHQ</div>"
      + "    <h3 style='margin:6px 0 0;font-size:19px;text-transform:uppercase;letter-spacing:1px;color:#4A2511'>Phiếu Nhập Kho</h3>"
      + "  </div>"
      + "  <div style='text-align:right;font-size:14px;line-height:1.6'>"
      + "    <div><strong>Ngày nhập:</strong> " + escapeHtml(ngayVN) + "</div>"
      + "    <div><strong>Người lập:</strong> " + escapeHtml(nguoiLap) + "</div>"
      + "  </div>"
      + "</div>"
      + "<table class='print-table'>"
      + "  <thead>"
      + "    <tr>"
      + "      <th style='width:52px;text-align:center'>STT</th>"
      + "      <th style='text-align:left'>Tên nguyên liệu</th>"
      + "      <th style='width:130px;text-align:left'>Đơn vị</th>"
      + "      <th style='width:120px;text-align:right'>Số lượng</th>"
      + "    </tr>"
      + "  </thead>"
      + "  <tbody>" + rowsHtml + "</tbody>"
      + "</table>"
      + "<div class='print-signatures'>"
      + "  <div><strong>Người giao hàng</strong><div class='small text-muted mt-1'>(Ký, ghi rõ họ tên)</div></div>"
      + "  <div><strong>Người lập phiếu</strong><div class='small text-muted mt-1'>" + escapeHtml(nguoiLap) + "</div></div>"
      + "</div>";
  }

  if (btnPrint) {
    btnPrint.addEventListener("click", function () {
      var validated = validateLines();
      if (!validated) {
        return;
      }
      var receiptHtml = buildReceiptHtml(validated);
      if (printSheet) {
        printSheet.innerHTML = receiptHtml;
      }
      if (printModalBody && printModalEl && window.bootstrap) {
        printModalBody.innerHTML = receiptHtml;
        var modal = window.bootstrap.Modal.getOrCreateInstance(printModalEl);
        modal.show();
      } else {
        window.print();
      }
    });
  }

  function triggerPdfDownload(validated) {
    if (!pdfExportForm) {
      window.print();
      return;
    }
    pdfExportForm.innerHTML = "";
    var ngayEl = document.getElementById("ngayNhap");
    var ngayInput = document.createElement("input");
    ngayInput.type = "hidden";
    ngayInput.name = "ngayNhap";
    ngayInput.value = ngayEl ? ngayEl.value : "";
    pdfExportForm.appendChild(ngayInput);

    validated.forEach(function (row, idx) {
      [["maNL", row.maNL], ["soLuong", row.soLuongRaw]].forEach(function (pair) {
        var inp = document.createElement("input");
        inp.type = "hidden";
        inp.name = "lines-" + idx + "-" + pair[0];
        inp.value = pair[1];
        pdfExportForm.appendChild(inp);
      });
    });
    pdfExportForm.submit();
  }

  if (btnModalPrintNow) {
    btnModalPrintNow.addEventListener("click", function () {
      var validated = validateLines();
      if (!validated) {
        return;
      }
      triggerPdfDownload(validated);
    });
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

  function addLine(item, qty) {
    hideFormError();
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
    var stepVal = getUnitStep(item.donVi);
    node.dataset.ma = String(item.maNL);
    node.dataset.step = String(stepVal);
    node.querySelector(".nl-name").textContent = item.tenNL;
    node.querySelector(".nl-unit").textContent = item.donVi;
    var qtyInput = node.querySelector(".line-qty");
    qtyInput.setAttribute("min", String(stepVal));
    qtyInput.setAttribute("step", String(stepVal));
    qtyInput.value = qty !== undefined && qty !== null && String(qty) !== "" ? qty : "1";
    qtyInput.addEventListener("input", function () {
      qtyInput.classList.remove("is-invalid");
      hideFormError();
    });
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

  try {
    var prefill = JSON.parse(document.getElementById("prefillData").textContent || "[]");
    prefill.forEach(function (row) {
      addLine({ maNL: row.maNL, tenNL: row.tenNL, donVi: row.donVi }, row.soLuong);
    });
  } catch (err) {
    /* bỏ qua dữ liệu khôi phục lỗi */
  }
  refreshEmptyState();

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

  phieuForm.addEventListener("submit", function (e) {
    hiddenBox.innerHTML = "";
    var validated = validateLines();
    if (!validated) {
      e.preventDefault();
      return;
    }
    validated.forEach(function (row, idx) {
      [["maNL", row.maNL], ["soLuong", row.soLuongRaw]].forEach(function (pair) {
        var input = document.createElement("input");
        input.type = "hidden";
        input.name = "lines-" + idx + "-" + pair[0];
        input.value = pair[1];
        hiddenBox.appendChild(input);
      });
    });
    var submitBtn = document.getElementById("btnSubmitPhieu");
    if (submitBtn) {
      setTimeout(function () { submitBtn.disabled = true; }, 0);
    }
  });
})();
