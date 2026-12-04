import logging
import os
from datetime import date as calendar_date
from urllib.parse import quote

import requests

from ingestion.base import BaseAdapter

logger = logging.getLogger(__name__)


class CoinGeckoAdapter(BaseAdapter):
    BASE_URL = "https://api.coingecko.com/api/v3"

    def __init__(self, raw_data_dir: str = "data/raw") -> None:
        super().__init__(source_name="coingecko", raw_data_dir=raw_data_dir)

    def fetch_protocols(self) -> list[dict]:
        logger.warning("CoinGecko не поддерживает список протоколов DeFi")
        return []

    def fetch_tvl_history(self, slug: str) -> list[dict]:
        logger.warning("CoinGecko не поддерживает историю TVL протоколов")
        return []

    def fetch_volumes(self, protocol: str) -> list[dict]:
        logger.warning("CoinGecko не поддерживает объёмы торгов протоколов")
        return []

    def fetch_prices(self, assets: list[str], date: str) -> dict:
        """Исторические цены в USD по идентификаторам CoinGecko на заданную дату."""
        day = calendar_date.fromisoformat(date)
        api_key = os.getenv("COINGECKO_API_KEY")
        headers = {"x-cg-demo-api-key": api_key} if api_key else {}
        result = {}
        for asset in assets:
            asset_id = quote(asset.lower(), safe="")
            response = requests.get(
                f"{self.BASE_URL}/coins/{asset_id}/history", headers=headers,
                params={"date": day.strftime("%d-%m-%Y"), "localization": "false"}, timeout=10,
            )
            response.raise_for_status()
            price = response.json().get("market_data", {}).get("current_price", {}).get("usd")
            if price is not None:
                result[asset] = price

        self._save_raw_response(f"prices/{day.isoformat()}", result)
        return result
