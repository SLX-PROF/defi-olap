import logging

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from ingestion.base import BaseAdapter

logger = logging.getLogger(__name__)


class DefiLlamaAdapter(BaseAdapter):
    """Адаптер для DeFi Llama (https://defillama.com/docs/api)."""

    BASE_URL = "https://api.llama.fi"
    DAILY_METRICS = {"volume": ("dexs", "dailyVolume"), "fees": ("fees", "dailyFees")}

    def __init__(self, raw_data_dir: str = "data/raw") -> None:
        super().__init__(source_name="defillama", raw_data_dir=raw_data_dir)
        self.session = self._create_session()

    def _create_session(self) -> requests.Session:
        """Создает сессию с retry-политикой (экспоненциальная задержка)."""
        session = requests.Session()
        retries = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
        )
        session.mount("https://", HTTPAdapter(max_retries=retries))
        return session

    def _get(self, endpoint: str, params: dict | None = None) -> dict | list:
        url = f"{self.BASE_URL}{endpoint}"
        logger.info(f"GET {url}")
        try:
            response = self.session.get(url, params=params, timeout=15)
            response.raise_for_status()
            data = response.json()
            self._save_raw_response(endpoint, data)
            return data
        except requests.RequestException as e:
            logger.error(f"Ошибка при запросе к DeFi Llama: {e}")
            raise

    def fetch_protocols(self) -> list[dict]:
        return self._get("/protocols")

    def fetch_tvl_history(self, slug: str) -> dict:
        return self._get(f"/protocol/{slug}")

    def metric_coverage(self, kind: str) -> set[str]:
        resource, data_type = self.DAILY_METRICS[kind]
        data = self._get(f"/overview/{resource}", {
            "dataType": data_type, "excludeTotalDataChart": "true", "excludeTotalDataChartBreakdown": "true",
        })
        return {row["slug"] for row in data["protocols"] if row.get("slug")}

    def fetch_daily_metric(self, protocol: str, kind: str) -> list:
        resource, data_type = self.DAILY_METRICS[kind]
        try:
            data = self._get(f"/summary/{resource}/{protocol}", {
                "dataType": data_type, "excludeTotalDataChartBreakdown": "true",
            })
        except requests.HTTPError as error:
            if error.response is not None and error.response.status_code == 404:
                return []
            raise
        if data.get("slug") != protocol:
            return []  # Не подставляем данные родительского протокола.
        return data["totalDataChart"] or []

    def fetch_volumes(self, protocol: str) -> list:
        return self.fetch_daily_metric(protocol, "volume")

    def fetch_prices(self, assets: list[str], date: str) -> dict:
        coins = ",".join(assets)
        data = self._get(f"/prices/current/{coins}")
        return data.get("coins", {})
