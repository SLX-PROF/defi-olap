import responses

from ingestion.coingecko_adapter import CoinGeckoAdapter
from ingestion.defillama_adapter import DefiLlamaAdapter
from ingestion.graph_adapter import GraphAdapter


@responses.activate
def test_defillama_fetch_protocols(tmp_path):
    # Мокаем (имитируем) ответ API
    responses.add(
        responses.GET,
        "https://api.llama.fi/protocols",
        json=[{"name": "Aave", "slug": "aave"}],
        status=200,
    )

    adapter = DefiLlamaAdapter(raw_data_dir=str(tmp_path))
    adapter.raw_data_dir = str(tmp_path)  # Временно сохраняем в tmp

    result = adapter.fetch_protocols()
    assert len(result) == 1
    assert result[0]["name"] == "Aave"


@responses.activate
def test_coingecko_fetch_prices(tmp_path):
    responses.add(
        responses.GET,
        "https://api.coingecko.com/api/v3/coins/ethereum/history",
        match=[responses.matchers.query_param_matcher({"date": "01-10-2023", "localization": "false"})],
        json={"market_data": {"current_price": {"usd": 2000}}},
        status=200,
    )

    adapter = CoinGeckoAdapter(raw_data_dir=str(tmp_path))
    adapter.raw_data_dir = str(tmp_path)

    result = adapter.fetch_prices(["ethereum"], "2023-10-01")
    assert result.get("ethereum") == 2000


def test_graph_adapter_without_key(tmp_path):
    adapter = GraphAdapter(api_key=None, raw_data_dir=str(tmp_path))
    adapter.raw_data_dir = str(tmp_path)

    # Без ключа должен вернуть пустой список, а не упасть с ошибкой
    assert adapter.fetch_protocols() == []
