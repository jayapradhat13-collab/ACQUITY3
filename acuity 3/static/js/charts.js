(function () {
  function setup(canvas) {
    const ratio = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    canvas.width = Math.max(1, Math.floor(rect.width * ratio));
    canvas.height = Math.max(1, Math.floor((canvas.getAttribute("height") || rect.height || 240) * ratio));
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    return { ctx, width: rect.width, height: canvas.height / ratio };
  }

  function clear(ctx, width, height) {
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, width, height);
  }

  function drawGrid(ctx, width, height, padding) {
    ctx.strokeStyle = "#edf0ed";
    ctx.lineWidth = 1;
    for (let i = 0; i < 5; i += 1) {
      const y = padding.top + ((height - padding.top - padding.bottom) * i) / 4;
      ctx.beginPath();
      ctx.moveTo(padding.left, y);
      ctx.lineTo(width - padding.right, y);
      ctx.stroke();
    }
  }

  function drawLine(canvas, series, options = {}) {
    const { ctx, width, height } = setup(canvas);
    const padding = { top: 18, right: 20, bottom: 34, left: 44 };
    clear(ctx, width, height);
    drawGrid(ctx, width, height, padding);
    if (!series || series.length === 0) {
      return;
    }

    const values = series.map((item) => Number(item.value || item.profit || 0));
    const min = Math.min(...values) * 0.92;
    const max = Math.max(...values) * 1.08 || 1;
    const plotWidth = width - padding.left - padding.right;
    const plotHeight = height - padding.top - padding.bottom;
    const xFor = (index) => padding.left + (plotWidth * index) / Math.max(1, series.length - 1);
    const yFor = (value) => padding.top + plotHeight - ((value - min) / Math.max(1, max - min)) * plotHeight;

    const gradient = ctx.createLinearGradient(0, padding.top, 0, height - padding.bottom);
    gradient.addColorStop(0, "rgba(46, 158, 130, 0.28)");
    gradient.addColorStop(1, "rgba(46, 158, 130, 0)");

    ctx.beginPath();
    series.forEach((item, index) => {
      const x = xFor(index);
      const y = yFor(Number(item.value || item.profit || 0));
      if (index === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.lineTo(xFor(series.length - 1), height - padding.bottom);
    ctx.lineTo(xFor(0), height - padding.bottom);
    ctx.closePath();
    ctx.fillStyle = gradient;
    ctx.fill();

    ctx.beginPath();
    series.forEach((item, index) => {
      const x = xFor(index);
      const y = yFor(Number(item.value || item.profit || 0));
      if (index === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = options.color || "#2e9e82";
    ctx.lineWidth = 3;
    ctx.stroke();

    ctx.fillStyle = "#667386";
    ctx.font = "12px system-ui";
    series.forEach((item, index) => {
      if (index % Math.ceil(series.length / 6) === 0 || index === series.length - 1) {
        ctx.fillText(String(item.label || item.price), xFor(index) - 14, height - 12);
      }
    });
  }

  function drawBars(canvas, items) {
    const { ctx, width, height } = setup(canvas);
    const padding = { top: 18, right: 20, bottom: 42, left: 34 };
    clear(ctx, width, height);
    drawGrid(ctx, width, height, padding);
    if (!items || items.length === 0) return;
    const plotWidth = width - padding.left - padding.right;
    const plotHeight = height - padding.top - padding.bottom;
    const gap = 10;
    const barWidth = Math.max(16, (plotWidth - gap * (items.length - 1)) / items.length);

    items.forEach((item, index) => {
      const value = Math.max(0, Math.min(1, Number(item.health || 0)));
      const x = padding.left + index * (barWidth + gap);
      const barHeight = plotHeight * value;
      const y = padding.top + plotHeight - barHeight;
      ctx.fillStyle = value > 0.78 ? "#2e9e82" : value > 0.48 ? "#d9a441" : "#e76f51";
      ctx.fillRect(x, y, barWidth, barHeight);
      ctx.fillStyle = "#667386";
      ctx.font = "12px system-ui";
      ctx.save();
      ctx.translate(x + barWidth / 2, height - 10);
      ctx.rotate(-Math.PI / 7);
      ctx.fillText(String(item.sku || ""), -22, 0);
      ctx.restore();
    });
  }

  function drawPriceCurve(canvas, curve) {
    drawLine(
      canvas,
      (curve || []).map((item) => ({
        label: `$${Number(item.price).toFixed(0)}`,
        value: item.profit,
      })),
      { color: "#6f5cc2" },
    );
  }

  window.AcuityCharts = {
    drawLine,
    drawBars,
    drawPriceCurve,
  };
})();
