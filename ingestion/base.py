import gzip
import json
import logging
import os
import tempfile
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


class BaseAdapter(ABC):
    """
    Абстрактный базовый класс для всех адаптеров источников данных.
    """

    def __init__(self, source_name: str, raw_data_dir: str = "data/raw") -> None:
        self.source_name = source_name
        self.raw_data_dir = raw_data_dir
        os.makedirs(self.raw_data_dir, exist_ok=True)

    def _save_raw_response(self, endpoint: str, data: Any) -> None:
        """Сохраняет сырой ответ API для воспроизводимости."""
        date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        safe_endpoint = endpoint.replace("/", "_").strip("_")
        dir_path = os.path.join(self.raw_data_dir, self.source_name, safe_endpoint)
        os.makedirs(dir_path, exist_ok=True)

        file_path = os.path.join(dir_path, f"{date_str}.json.gz")
        with tempfile.NamedTemporaryFile(dir=dir_path, delete=False) as file:
            temporary = file.name
        try:
            with gzip.open(temporary, "wt", encoding="utf-8", compresslevel=3) as raw:
                json.dump(data, raw, ensure_ascii=False, separators=(",", ":"))
            os.replace(temporary, file_path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        logger.debug(f"Сырые данные сохранены в {file_path}")

    @abstractmethod
    def fetch_protocols(self) -> list[dict]:
        """Получить список протоколов."""

    @abstractmethod
    def fetch_tvl_history(self, slug: str) -> list[dict]:
        """Получить историю TVL для протокола."""

    @abstractmethod
    def fetch_volumes(self, protocol: str) -> list[dict]:
        """Получить объёмы торгов."""

    @abstractmethod
    def fetch_prices(self, assets: list[str], date: str) -> dict:
        """Получить цены активов на дату."""
