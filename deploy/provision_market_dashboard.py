"""Создать редактируемый дашборд из штатных элементов Superset."""

import argparse
import json
import urllib.error
from pathlib import Path

from verify import bi_port, env, request

SLUG = "market-overview"
TITLE = "Обзор рынка"
THEME = "DeFi · Бирюзовая"

THEME_DATA = {
    "token": {
        "colorPrimary": "#08786c",
        "colorSuccess": "#08786c",
        "colorText": "#172c2c",
        "colorTextSecondary": "#4a625e",
        "colorBgLayout": "#edf2f2",
        "colorBgContainer": "#ffffff",
        "colorBorderSecondary": "#d3e2e0",
        "borderRadius": 8,
        "fontFamily": "Segoe UI, system-ui, sans-serif",
    },
    "echartsOptionsOverrides": {"color": ["#08786c", "#6552a2", "#b46533"]},
}

DASHBOARD_CSS = Path(__file__).with_name("market_dashboard.css").read_text(encoding="utf-8")
CARD_FIELDS = {"header_font_size": 0.4, "subheader_font_size": 0.14}
TABLE_FIELDS = {"show_cell_bars": False, "color_pn": False}

DATASETS = {
    "bi_market_history": "История TVL, объёмов и комиссий с измерениями сети и протокола",
    "bi_market_latest": "Последний снимок по протоколам и изменение за 7 и 30 дней",
}

COLUMNS = {
    "date_key": "Дата",
    "protocol": "Протокол",
    "metric": "Показатель",
    "network": "Сеть",
    "usd": "USD",
    "change_7d": "7 дн.",
    "change_30d": "30 дн.",
}


class Superset:
    def __init__(self):
        self.token = request(bi_port, "/api/v1/security/login", {
            "username": "admin", "password": env["ADMIN_PASSWORD"],
            "provider": "db", "refresh": True,
        })["access_token"]
        self.csrf = self.call("security/csrf_token/")["result"]

    def call(self, endpoint, data=None, method=None):
        try:
            return request(
                bi_port, "/api/v1/" + endpoint, data, token=self.token,
                csrf=getattr(self, "csrf", None), method=method,
            )
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Superset {method or 'GET'} {endpoint}: HTTP {error.code}. {detail[:500]}") from None

    def items(self, resource):
        return self.call(f"{resource}/?q=(page_size:100)")["result"]


def dump(value):
    return json.dumps(value, ensure_ascii=False)


def ensure_dataset(client, database, table, existing):
    if table in existing:
        return existing[table]
    dataset_id = client.call("dataset/", {"database": database, "schema": "analytics", "table_name": table})["id"]
    fields = client.call(f"dataset/{dataset_id}")["result"]["columns"]
    columns = [
        {"id": field["id"], "column_name": field["column_name"], "verbose_name": COLUMNS.get(field["column_name"], field["column_name"])}
        for field in fields
    ]
    client.call(f"dataset/{dataset_id}", {
        "description": DATASETS[table], "main_dttm_col": "date_key", "columns": columns,
    }, method="PUT")
    return dataset_id


def metric(aggregate, column, label):
    return {
        "aggregate": aggregate, "column": {"column_name": column},
        "expressionType": "SIMPLE", "hasCustomLabel": True, "label": label,
        "optionName": "metric_" + aggregate.lower() + "_" + column,
    }


def chart(client, dashboard, dataset, title, viz, fields, existing):
    if title in existing:
        return existing[title]
    params = {
        "datasource": f"{dataset}__table", "viz_type": viz, "dashboards": [dashboard],
        "adhoc_filters": [], "time_range": "No filter", **fields,
    }
    return client.call("chart/", {
        "slice_name": title, "datasource_id": dataset, "datasource_type": "table",
        "viz_type": viz, "dashboards": [dashboard], "params": dump(params),
    })["id"]


def trend_fields():
    return {
        # The source is already daily. Re-truncating date_key generates an
        # ambiguous GROUP BY alias in ClickHouse.
        "x_axis": "date_key", "granularity": "date_key", "time_range": "Last 30 days",
        "metrics": [metric("SUM", "usd", "USD")], "groupby": [],
        "row_limit": 3660, "show_legend": False, "area": True, "opacity": 0.13,
        "markerEnabled": False, "y_axis_format": "$,.3~s",
        "x_axis_time_format": "%d.%m", "zoomable": False,
    }


def layout(tiles):
    position = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"id": "ROOT_ID", "type": "ROOT", "children": ["GRID_ID"]},
        "GRID_ID": {"id": "GRID_ID", "type": "GRID", "children": []},
        "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": TITLE}},
    }
    for index, row in enumerate(tiles):
        row_id = f"ROW-market-{index}"
        position["GRID_ID"]["children"].append(row_id)
        position[row_id] = {
            "id": row_id, "type": "ROW", "parents": ["ROOT_ID", "GRID_ID"],
            "children": [], "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        for chart_id, width, height, title in row:
            tile_id = f"CHART-market-{chart_id}"
            position[row_id]["children"].append(tile_id)
            position[tile_id] = {
                "id": tile_id, "type": "CHART", "parents": ["ROOT_ID", "GRID_ID", row_id],
                "children": [],
                "meta": {"chartId": chart_id, "width": width, "height": height, "sliceName": title},
            }
    return position


def select_filter(dataset, column, name, default, parents=()):
    return {
        "id": "NATIVE_FILTER-market-" + column,
        "name": name, "filterType": "filter_select", "type": "NATIVE_FILTER",
        "description": "", "targets": [{"datasetId": dataset, "column": {"name": column}}],
        "controlValues": {"enableEmptyFilter": True, "multiSelect": False, "searchAllOptions": True},
        "defaultDataMask": {
            "extraFormData": {"filters": [{"col": column, "op": "IN", "val": [default]}]},
            "filterState": {"value": [default], "label": default}, "ownState": {},
        },
        "scope": {"rootPath": ["ROOT_ID"], "excluded": []},
        "cascadeParentIds": list(parents),
    }


def provision(publish):
    client = Superset()
    existing = next((row for row in client.items("dashboard") if row["slug"] == SLUG), None)
    if existing:
        dash = existing["id"]
        details = client.call(f"dashboard/{dash}")["result"]
        position = json.loads(details.get("position_json") or "{}") or {}
        if "GRID_ID" in position:
            if publish and not details["published"]:
                client.call(f"dashboard/{dash}", {"published": True}, method="PUT")
            print(f"Дашборд сохранён без перезаписи: /superset/dashboard/{SLUG}/ (#{dash})")
            return
    else:
        dash = client.call("dashboard/", {"dashboard_title": TITLE, "slug": SLUG, "published": False})["id"]

    database = next(row["id"] for row in client.items("database") if row["database_name"] == "Хранилище DeFi")
    datasets = {row["table_name"]: row["id"] for row in client.items("dataset") if row.get("schema") == "analytics"}
    history = ensure_dataset(client, database, "bi_market_history", datasets)
    latest = ensure_dataset(client, database, "bi_market_latest", datasets)
    theme = next((row["id"] for row in client.items("theme") if row["theme_name"] == THEME), None)
    if theme is None:
        theme = client.call("theme/", {"theme_name": THEME, "json_data": dump(THEME_DATA)})["id"]
    tiles = {row["slice_name"]: row["id"] for row in client.call(f"dashboard/{dash}/charts")["result"]}

    usd = metric("SUM", "usd", "USD")
    total_title = "Сумма по выборке"
    total = chart(client, dash, latest, total_title, "big_number_total", {
        **CARD_FIELDS, "metric": usd, "subheader": "Последний снимок · USD", "y_axis_format": "$,.0f",
    }, tiles)
    coverage_title = "Протоколы с данными"
    coverage = chart(client, dash, latest, coverage_title, "big_number_total", {
        **CARD_FIELDS, "metric": metric("COUNT", "protocol", "Протоколы"), "subheader": "В последнем снимке", "y_axis_format": ",d",
    }, tiles)
    trend_title = "Динамика показателя"
    trend = chart(client, dash, history, trend_title, "echarts_timeseries_line", trend_fields(), tiles)
    ranking_title = "Протоколы · последний снимок"
    ranking = chart(client, dash, latest, ranking_title, "table", {
        **TABLE_FIELDS, "query_mode": "raw", "all_columns": ["protocol", "usd", "change_7d", "change_30d", "date_key"],
        "order_by_cols": [dump(["usd", False])], "row_limit": 200, "page_length": 15,
        "table_timestamp_format": "%d.%m.%Y",
        "column_config": {
            "usd": {"d3NumberFormat": "$,.0f"},
            "change_7d": {"d3NumberFormat": "+.1%"},
            "change_30d": {"d3NumberFormat": "+.1%"},
        },
    }, tiles)
    filters = [
        select_filter(history, "metric", "Показатель", "TVL"),
        select_filter(history, "network", "Сеть", "Все сети", ["NATIVE_FILTER-market-metric"]),
        {
            "id": "NATIVE_FILTER-market-time", "name": "Период", "type": "NATIVE_FILTER",
            "filterType": "filter_time", "controlValues": {}, "targets": [{}],
            "description": "Период графика. Карточки и таблица показывают последний доступный снимок.",
            "defaultDataMask": {
                "extraFormData": {"time_range": "Last 30 days"},
                "filterState": {"value": "Last 30 days"}, "ownState": {},
            },
            "cascadeParentIds": [],
            "scope": {"rootPath": ["ROOT_ID"], "excluded": [total, coverage, ranking]},
        },
    ]
    position = layout([
        [(total, 7, 18, total_title), (coverage, 5, 18, coverage_title)],
        [(trend, 12, 35, trend_title)],
        [(ranking, 12, 78, ranking_title)],
    ])
    client.call(f"dashboard/{dash}", {
        "position_json": dump(position), "theme_id": theme, "css": DASHBOARD_CSS,
        "json_metadata": dump({
            "native_filter_configuration": filters, "filter_bar_orientation": "HORIZONTAL",
            "show_native_filters": True, "cross_filters_enabled": False, "label_colors": {"USD": "#08786c"},
        }),
        "published": publish,
    }, method="PUT")
    print(f"Создан дашборд /superset/dashboard/{SLUG}/ (#{dash}), 4 диаграммы и 3 фильтра")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--publish", action="store_true", help="Опубликовать дашборд в закрытом Superset")
    provision(parser.parse_args().publish)
