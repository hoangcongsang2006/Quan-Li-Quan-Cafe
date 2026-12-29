function showAvatarToast(message, isError) {
  var box = document.getElementById("avatarToast");
  var txt = document.getElementById("avatarToastText");
  if (!box || !txt) { return; }
  txt.textContent = message;
  box.classList.remove("d-none", "alert-success", "alert-danger");
  box.classList.add("show", isError ? "alert-danger" : "alert-success");
  setTimeout(function () {
    box.classList.add("d-none");
  }, 3200);
}

function updateAvatar(obj) {
  var file = obj && obj.files ? obj.files[0] : null;
  if (!file) { return; }

  var formData = new FormData();
  formData.append("avatar", file);

  fetch("/api/user/avatar", {
    method: "PATCH",
    credentials: "same-origin",
    body: formData
  })
    .then(function (res) { return res.json(); })
    .then(function (data) {
      if (data.avatar_url) {
        document.querySelectorAll(".user-avatar").forEach(function (img) {
          img.src = data.avatar_url;
        });
        showAvatarToast("Cập nhật ảnh đại diện thành công!", false);
      } else {
        showAvatarToast(data.err_msg || "Upload hình ảnh thất bại!", true);
      }
    })
    .catch(function () {
      showAvatarToast("Không thể kết nối máy chủ khi tải ảnh!", true);
    });
}

setTimeout(function () {
  document.querySelectorAll(".flash-container .alert").forEach(function (msg) {
    msg.style.transition = "opacity 0.5s ease";
    msg.style.opacity = "0";
    setTimeout(function () { msg.remove(); }, 500);
  });
}, 3000);
