"""Стартовый экран DeFi OLAP с авторизацией Superset."""

import os
from contextlib import closing
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

import clickhouse_connect
from flask import Blueprint, current_app, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user

from .dashboard_report import build_report

overview = Blueprint("market_overview", __name__, url_prefix="/defi", static_folder="static", template_folder="templates")
METRICS = {"tvl": 1, "volume": 3, "fees": 4}
PERIODS = {"7", "30"}


def has_overview_access():
    return current_user.is_authenticated and any(role.name == "Admin" for role in current_user.roles)


def install(app):
    app.register_blueprint(overview)
    assets = {
        name: sha256((Path(__file__).parent / "static" / name).read_bytes()).hexdigest()[:12]
        for name in ("dashboard_pdf.css", "dashboard_pdf.js")
    }

    @app.after_request
    def install_dashboard_export(result):
        if (
            request.path.rstrip("/") == "/superset/dashboard/market-overview"
            and result.status_code == 200 and result.mimetype == "text/html" and has_overview_access()
        ):
            style = url_for("market_overview.static", filename="dashboard_pdf.css", v=assets["dashboard_pdf.css"])
            script = url_for("market_overview.static", filename="dashboard_pdf.js", v=assets["dashboard_pdf.js"])
            html = result.get_data(as_text=True)
            addon = f'<link rel="stylesheet" href="{style}"><script src="{script}" defer></script>'
            result.set_data(html.replace("</head>", addon + "</head>", 1))
        return result

    @app.before_request
    def open_overview():
        if request.method != "GET" or request.path not in {"/", "/defi/"} or not has_overview_access():
            return None
        if os.getenv("DEFI_NATIVE_OVERVIEW") == "1":
            return redirect("/superset/dashboard/market-overview/")
        if request.path == "/":
            return redirect(url_for("market_overview.page"))


def get_client():
    return clickhouse_connect.get_client(
        host="clickhouse", username=os.environ["BI_CH_USER"], password=os.environ["BI_CH_PASSWORD"],
        connect_timeout=3, send_receive_timeout=12, settings={"max_execution_time": 8},
        autogenerate_session_id=False,
    )


@overview.get("/legacy/")
@overview.get("/")
def page():
    if not current_user.is_authenticated:
        return redirect(url_for("AuthDBView.login", next=request.path))
    if not has_overview_access():
        return redirect("/superset/welcome/")
    return render_template("market_overview.html"), 200, {"Cache-Control": "no-store"}


def response(payload, status=200):
    return jsonify(payload), status, {"Cache-Control": "no-store"}


@overview.post("/dashboard.pdf")
def dashboard_pdf():
    if not has_overview_access():
        return response({"error": "Недостаточно прав"}, 403)
    if request.content_length is None or request.content_length > 12_000_000:
        return response({"error": "Выгрузка слишком большая"}, 413)
    try:
        payload = request.get_json()
        pdf = build_report(payload)
    except ValueError as error:
        return response({"error": str(error)}, 400)
    result = send_file(pdf, mimetype="application/pdf", download_name="Обзор рынка.pdf", as_attachment=True)
    result.headers["Cache-Control"] = "no-store"
    return result


@overview.get("/data")
def data():
    if not current_user.is_authenticated:
        return response({"error": "Войдите в систему"}, 401)
    if not has_overview_access():
        return response({"error": "Недостаточно прав"}, 403)
    metric = request.args.get("metric", "tvl")
    period = request.args.get("period", "30")
    network = request.args.get("chain", "0")
    if metric not in METRICS or period not in PERIODS or not network.isascii() or not network.isdigit() or len(network) > 5:
        return response({"error": "Недопустимый показатель, период или сеть"}, 400)
    chain_key = int(network)
    if chain_key > 65535 or (chain_key and metric != "tvl"):
        return response({"error": "Разбивка по сетям доступна для TVL"}, 400)
    try:
        with closing(get_client()) as client:
            return response(load_overview(client, METRICS[metric], chain_key, int(period)))
    except Exception:
        current_app.logger.exception("Не удалось загрузить обзор DeFi")
        return response({"error": "Не удалось получить данные. Попробуйте ещё раз."}, 503)


def change(current, previous):
    if current is None or previous is None or previous == 0:
        return None
    return current / previous - 1


def load_overview(client, metric, chain, period):
    networks = client.query("""
        SELECT chain_key, chain_name FROM dim_chain
        WHERE chain_key IN (SELECT DISTINCT chain_key FROM fct_defi_metrics WHERE metric_key = 1)
        ORDER BY chain_name
    """).result_rows
    protocols = client.query(
        "SELECT protocol_key, name, category FROM dim_protocol FINAL WHERE is_active = 1 ORDER BY name"
    ).result_rows
    # One fact query binds the latest date and its historical window to the same snapshot.
    facts = client.query("""
        WITH (SELECT maxOrNull(date_key) FROM fct_defi_metrics
              WHERE metric_key = {metric:UInt8} AND chain_key = {chain:UInt16}
                AND ({metric:UInt8} = 1 OR date_key < toDate(now('UTC')))) AS as_of
        SELECT date_key, protocol_key, value
        FROM fct_defi_metrics
        WHERE metric_key = {metric:UInt8} AND chain_key = {chain:UInt16}
          AND date_key BETWEEN subtractDays(as_of, 30) AND as_of
        ORDER BY date_key
    """, parameters={"metric": metric, "chain": chain}).result_rows

    latest = facts[-1][0] if facts else None
    by_day, by_protocol = {}, {}
    for day, key, value in facts:
        by_day.setdefault(day, {})[key] = value
        by_protocol.setdefault(key, {})[day] = value
    days = [latest - timedelta(days=offset) for offset in range(period, -1, -1)] if latest else []
    current = by_day.get(latest, {})
    previous = by_day.get(days[0], {}) if days else {}
    matched = current.keys() & previous.keys()
    # Compare exactly the same protocols to avoid mislabelling coverage changes as growth.
    change_pct = change(sum(current[key] for key in matched), sum(previous[key] for key in matched)) if matched else None
    rows = []
    for key, name, category in protocols:
        series = by_protocol.get(key, {})
        value = series.get(latest)
        rows.append({
            "name": name, "category": category, "value": value,
            "week": change(value, series.get(latest - timedelta(days=7))) if latest else None,
            "month": change(value, series.get(latest - timedelta(days=30))) if latest else None,
        })
    rows.sort(key=lambda row: (row["value"] is None, -(row["value"] or 0)))
    return {
        "networks": [{"id": key, "name": name} for key, name in networks],
        "date": latest.isoformat() if latest else None,
        "total": sum(current.values()) if current else None,
        "change": change_pct,
        "coverage": len(current),
        "protocols": rows,
        "series": [{
            "date": day.isoformat(),
            "value": sum(by_day[day].values()) if day in by_day else None,
        } for day in days],
    }
