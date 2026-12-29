/* Hàm vẽ biểu đồ Chart.js dùng chung cho Thống kê - Báo cáo (giống ccapp/static/js/draw.js) */
function drawChart(data, labels, title, type = "pie", canvasId = "myChart", colors = null) {
  const ctx = document.getElementById(canvasId);
  if (!ctx || typeof Chart === "undefined") return;

  const palette = colors || [
    "#7B3A10",
    "#C98B5E",
    "#1E5B3A",
    "#D64550",
    "#8E4E24",
    "#5A7D5A",
    "#D99B52",
    "#6B3E26",
    "#A65E2E",
  ];

  let options = { responsive: true };
  if (type === "bar") {
    options = {
      responsive: true,
      scales: {
        y: {
          beginAtZero: true,
          ticks: {
            callback: function (value) {
              return Number(value).toLocaleString("vi-VN") + " đ";
            },
          },
        },
      },
      plugins: {
        tooltip: {
          callbacks: {
            label: function (context) {
              return title + ": " + Number(context.parsed.y).toLocaleString("vi-VN") + " đ";
            },
          },
        },
      },
    };
  } else if (type === "pie" || type === "doughnut") {
    options = {
      responsive: true,
      plugins: {
        legend: { position: "bottom" },
      },
    };
  }

  return new Chart(ctx, {
    type: type,
    data: {
      labels: labels,
      datasets: [
        {
          label: title,
          data: data,
          borderWidth: 1,
          backgroundColor: data.map((_, idx) => palette[idx % palette.length]),
        },
      ],
    },
    options: options,
  });
}
