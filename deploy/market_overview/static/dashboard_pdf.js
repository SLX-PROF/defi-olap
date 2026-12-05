(() => {
  const menuSelector = '[role="menuitem"][data-menu-id$="-download-pdf"]';
  const text = node => (node?.innerText || node?.textContent || "").trim();
  let exporting = false;

  function selectedFilters() {
    const bar = document.querySelector('[data-test="filter-bar"]');
    const filters = ["metric", "network"].flatMap((key, index) => {
      const box = bar?.querySelector(`[aria-label="NATIVE_FILTER-market-${key}"]`);
      const selected = box?.closest(".ant-select")?.querySelector(".ant-select-selection-item");
      const value = selected?.getAttribute("title") || text(selected);
      return value ? [`${["Показатель", "Сеть"][index]}: ${value}`] : [];
    });
    const period = text(bar?.querySelector('[data-test="time-range-trigger"]'));
    if (period) filters.push(`Период: ${period.replace("col", "дата")}`);
    return filters;
  }

  async function captureChart(holder) {
    const title = text(holder.querySelector('[data-test="slice-header"] a')) ||
      text(holder.querySelector('[data-test="slice-header"]')).replace(/\s+\d+$/, "") || "Диаграмма";
    const number = holder.querySelector(".header-line");
    if (number) {
      return {kind: "metric", title, value: text(number), note: text(holder.querySelector(".subtitle-line"))};
    }

    const table = holder.querySelector("table");
    if (table) {
      const columns = [...table.querySelectorAll("thead tr:last-child th")].map(cell => text(cell));
      const rows = [...table.querySelectorAll("tbody tr")].map(row => [...row.cells].map(cell => text(cell) || "—"));
      if (columns.length && rows.every(row => row.length === columns.length)) {
        return {kind: "table", title, columns, rows};
      }
    }

    const layers = [...holder.querySelectorAll("canvas")].filter(layer => layer.width && layer.height);
    if (layers.length) {
      const frame = layers[0];
      const factor = Math.min(1, 1800 / frame.width, 1800 / frame.height);
      const canvas = document.createElement("canvas");
      canvas.width = Math.ceil(frame.width * factor);
      canvas.height = Math.ceil(frame.height * factor);
      const context = canvas.getContext("2d");
      const origin = frame.getBoundingClientRect();
      const scale = canvas.width / origin.width;
      layers.forEach(layer => {
        const bounds = layer.getBoundingClientRect();
        context.drawImage(layer, (bounds.left - origin.left) * scale, (bounds.top - origin.top) * scale,
          bounds.width * scale, bounds.height * scale);
      });
      return {kind: "image", title, image: canvas.toDataURL("image/png")};
    }

    const svg = [...holder.querySelectorAll("svg")].find(node => {
      const rect = node.getBoundingClientRect();
      return rect.width >= 120 && rect.height >= 75;
    });
    if (svg) {
      const clone = svg.cloneNode(true);
      const bounds = svg.getBoundingClientRect();
      clone.setAttribute("width", Math.min(1800, Math.ceil(bounds.width)));
      clone.setAttribute("height", Math.min(1800, Math.ceil(bounds.height)));
      const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(clone)], {type: "image/svg+xml"}));
      try {
        const bitmap = new Image();
        bitmap.src = url;
        await bitmap.decode();
        const canvas = document.createElement("canvas");
        canvas.width = bitmap.width;
        canvas.height = bitmap.height;
        canvas.getContext("2d").drawImage(bitmap, 0, 0);
        return {kind: "image", title, image: canvas.toDataURL("image/png")};
      } finally {
        URL.revokeObjectURL(url);
      }
    }
    const status = text(holder);
    if (/Нет данных|No data/.test(status)) return {kind: "text", title, value: "Нет данных для выбранных фильтров"};
    throw new Error(`Не удалось выгрузить «${title}». Дождитесь загрузки диаграмм и повторите.`);
  }

  async function exportPdf() {
    const notification = document.createElement("div");
    notification.className = "defi-pdf-status";
    notification.setAttribute("role", "status");
    notification.textContent = "Готовим PDF…";
    document.body.append(notification);
    let downloadUrl;
    try {
      const apply = document.querySelector('[data-test="filter-bar__apply-button"]');
      if (apply && !apply.disabled) throw new Error("Сначала примените выбранные фильтры.");
      const holders = [...document.querySelectorAll('[data-test="dashboard-component-chart-holder"]')]
        .filter(holder => holder.getClientRects().length);
      if (!holders.length) throw new Error("На дашборде пока нет загруженных диаграмм.");
      const filters = selectedFilters();
      const blocks = await Promise.all(holders.map(captureChart));
      const tokenResponse = await fetch("/api/v1/security/csrf_token/");
      if (!tokenResponse.ok) throw new Error("Обновите страницу и войдите в Superset.");
      const {result: token} = await tokenResponse.json();
      const response = await fetch("/defi/dashboard.pdf", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-CSRFToken": token},
        body: JSON.stringify({filters, blocks}),
      });
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.error || "Superset не смог сформировать PDF.");
      }
      downloadUrl = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = downloadUrl;
      link.download = "Обзор рынка.pdf";
      link.textContent = "Скачать ещё раз";
      notification.replaceChildren("PDF готов. ", link);
      link.click();
    } catch (error) {
      notification.textContent = error.message;
      notification.classList.add("defi-pdf-error");
    } finally {
      exporting = false;
      window.setTimeout(() => {
        notification.remove();
        if (downloadUrl) URL.revokeObjectURL(downloadUrl);
      }, downloadUrl ? 30000 : 6500);
    }
  }

  function handleExport(event) {
    if (!(event.target instanceof Element) || !event.target.closest(menuSelector) ||
        (event.type === "keydown" && !["Enter", " "].includes(event.key))) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (exporting) return;
    exporting = true;
    document.querySelector('[data-test="actions-trigger"][aria-expanded="true"]')?.click();
    exportPdf();
  }

  document.addEventListener("click", handleExport, true);
  document.addEventListener("keydown", handleExport, true);
})();
