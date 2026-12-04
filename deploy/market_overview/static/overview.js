(() => {
  const root = document.getElementById("market-overview");
  const field = name => root.querySelector("[data-" + name + "]");
  const chart = field("chart");
  const networkPicker = field("chain");
  const table = field("table");
  const metricButtons = root.querySelectorAll("button[data-metric]");
  const periodButtons = root.querySelectorAll("button[data-period]");
  const metrics = {
    tvl: ["TVL", "Сумма TVL в выборке"],
    volume: ["Объём", "Суточный объём в выборке"],
    fees: ["Комиссии", "Суточные комиссии в выборке"],
  };
  const categories = {
    Lending: "Кредитование", "Liquid Staking": "Ликвидный стейкинг",
    Bridge: "Мост", Dexs: "Децентрализованная биржа",
    Yield: "Доходность", Staking: "Стейкинг", "Staking Pool": "Пул стейкинга",
    "Basis Trading": "Торговля базисом",
  };
  const values = new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 2});
  const percentages = new Intl.NumberFormat("ru-RU", {
    style: "percent", signDisplay: "exceptZero", maximumFractionDigits: 1,
  });
  const dates = new Intl.DateTimeFormat("ru-RU", {day: "numeric", month: "short", timeZone: "UTC"});
  const state = {metric: "tvl", period: "30", chain: "0"};
  const svgNs = "http://www.w3.org/2000/svg";
  let latestData, requestInProgress;

  function money(amount, currency = true) {
    if (!Number.isFinite(amount)) return "Нет данных";
    const units = [[1e9, "млрд"], [1e6, "млн"], [1e3, "тыс."]];
    const [factor, unit] = units.find(([threshold]) => Math.abs(amount) >= threshold) || [1, ""];
    const formatted = values.format(amount / factor);
    return unit ? formatted + " " + unit + (currency ? "\u00A0$" : "") : formatted + (currency ? "\u00A0$" : "");
  }

  function percent(amount) {
    return Number.isFinite(amount) ? percentages.format(amount) : "—";
  }

  function deltaClass(amount) {
    if (!Number.isFinite(amount)) return "blank";
    return amount < 0 ? "loss" : "gain";
  }

  function dateLabel(iso) {
    return dates.format(new Date(iso + "T00:00:00Z"));
  }

  function svgElement(tag, attributes, label) {
    const node = document.createElementNS(svgNs, tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    if (label !== undefined) node.textContent = label;
    return node;
  }

  function renderChart() {
    if (!latestData) return;
    const series = latestData.series;
    const populated = series.filter(point => Number.isFinite(point.value));
    if (!populated.length) {
      const empty = document.createElement("div");
      empty.className = "empty";
      empty.textContent = "Нет данных за выбранный период";
      chart.replaceChildren(empty);
      return;
    }

    const width = chart.clientWidth;
    const height = chart.clientHeight;
    if (width < 100) return;
    const left = 73, right = width - 10, top = 14, bottom = height - 23;
    const dataValues = populated.map(point => point.value);
    const low = Math.min(...dataValues) * .96;
    const high = Math.max(Math.max(...dataValues) * 1.06, low + 1);
    const x = step => left + (right - left) * step / Math.max(1, series.length - 1);
    const y = value => bottom - (bottom - top) * (value - low) / (high - low);
    const svg = svgElement("svg", {
      viewBox: "0 0 " + width + " " + height, role: "img",
      "aria-label": "Динамика показателя " + metrics[state.metric][0] + " за " + state.period + " дней в долларах США",
    });

    for (const tick of [0, .5, 1]) {
      const amount = low + (high - low) * tick;
      svg.append(
        svgElement("line", {class: "gridline", x1: left, x2: right, y1: y(amount), y2: y(amount)}),
        svgElement("text", {x: left - 6, y: y(amount) + 4, "text-anchor": "end"}, money(amount, false)),
      );
    }
    const end = series.length - 1;
    for (const index of new Set(width < 365 ? [0, end] : [0, Math.round(end / 2), end])) {
      const anchor = index === 0 ? "start" : index === end ? "end" : "middle";
      svg.append(svgElement("text", {x: x(index), y: height - 5, "text-anchor": anchor}, dateLabel(series[index].date)));
    }
    const segments = [];
    let segment = [];
    series.forEach((point, index) => {
      if (Number.isFinite(point.value)) {
        segment.push({x: x(index), y: y(point.value), ...point});
      } else if (segment.length) {
        segments.push(segment);
        segment = [];
      }
    });
    if (segment.length) segments.push(segment);
    for (const points of segments) {
      const first = points[0], last = points.at(-1);
      const path = "M" + points.map(point => point.x + " " + point.y).join(" L");
      if (points.length > 1) {
        const area = path + " L" + last.x + " " + bottom + " L" + first.x + " " + bottom + " Z";
        svg.append(svgElement("path", {class: "area", d: area}), svgElement("path", {class: "trace", d: path}));
      }
      const mark = svgElement("circle", {class: "point", cx: last.x, cy: last.y, r: 4});
      mark.append(svgElement("title", {}, dateLabel(last.date) + " · " + money(last.value)));
      svg.append(mark);
    }
    chart.replaceChildren(svg);
  }

  function renderTable(rows) {
    const fragment = document.createDocumentFragment();
    for (const row of rows) {
      const tr = document.createElement("tr");
      const name = document.createElement("td");
      name.textContent = row.name;
      const category = document.createElement("span");
      category.className = "category";
      category.textContent = categories[row.category] || row.category;
      name.append(category);
      tr.append(name);
      const entries = [
        [money(row.value), Number.isFinite(row.value) ? "" : "blank"],
        [percent(row.week), deltaClass(row.week)],
        [percent(row.month), deltaClass(row.month)],
      ];
      for (const [text, className] of entries) {
        const td = document.createElement("td");
        td.textContent = text;
        td.className = className;
        tr.append(td);
      }
      fragment.append(tr);
    }
    table.replaceChildren(fragment);
  }

  function render(data) {
    latestData = data;
    if (networkPicker.options.length === 1) {
      for (const network of data.networks) networkPicker.add(new Option(network.name, String(network.id)));
    }
    networkPicker.disabled = false;
    field("total").textContent = money(data.total);
    field("move").textContent = Number.isFinite(data.change)
      ? percent(data.change) + " за " + state.period + " дн." : "";
    field("move").className = "delta " + deltaClass(data.change);
    field("coverage").textContent = "Покрытие " + data.coverage + " из " + data.protocols.length + " протоколов";
    const datePrefix = state.metric === "tvl" ? "На " : "Полный день · ";
    field("date").textContent = data.date ? datePrefix + dateLabel(data.date) + " · USD · UTC" : "USD · UTC";
    field("method").hidden = state.metric !== "tvl";
    renderTable(data.protocols);
    renderChart();
  }

  async function load() {
    requestInProgress?.abort();
    const activeRequest = new AbortController();
    requestInProgress = activeRequest;
    latestData = null;
    field("total-label").textContent = metrics[state.metric][1];
    field("table-metric").textContent = metrics[state.metric][0];
    field("total").textContent = "—";
    field("move").textContent = "";
    field("coverage").textContent = "Загружаем данные…";
    field("date").textContent = "USD · UTC";
    field("method").hidden = true;
    field("problem").hidden = true;
    chart.replaceChildren();
    table.replaceChildren();
    for (const button of metricButtons) {
      button.setAttribute("aria-pressed", String(button.dataset.metric === state.metric));
      button.disabled = state.chain !== "0" && button.dataset.metric !== "tvl";
    }
    for (const button of periodButtons) button.setAttribute("aria-pressed", String(button.dataset.period === state.period));
    try {
      const res = await fetch(root.dataset.source + "?" + new URLSearchParams(state), {
        signal: activeRequest.signal, headers: {Accept: "application/json"},
      });
      if (res.status === 401) {
        window.location.assign("/login/?next=/defi/");
        return;
      }
      if (!res.ok) throw new Error("Сервис временно недоступен.");
      const data = await res.json();
      if (requestInProgress === activeRequest) render(data);
    } catch (error) {
      if (activeRequest.signal.aborted) return;
      field("coverage").textContent = "Данные недоступны";
      field("error").textContent = "Не удалось получить данные. Попробуйте ещё раз.";
      field("problem").hidden = false;
    }
  }
  for (const button of metricButtons) button.addEventListener("click", () => {
    state.metric = button.dataset.metric;
    load();
  });
  for (const button of periodButtons) button.addEventListener("click", () => {
    state.period = button.dataset.period;
    load();
  });
  networkPicker.addEventListener("change", () => {
    state.chain = networkPicker.value;
    if (state.chain !== "0") state.metric = "tvl";
    load();
  });
  field("retry").addEventListener("click", load);
  new ResizeObserver(renderChart).observe(chart);
  load();
})();
