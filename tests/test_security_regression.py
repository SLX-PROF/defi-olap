from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from api.deps import get_current_user
from api.main import app
from api.schemas import TokenData
from api.routers import compare, protocols


@pytest.fixture
def client(monkeypatch):
    app.dependency_overrides[get_current_user] = lambda: TokenData(username='test', role='analyst')
    monkeypatch.setattr(compare, 'log_query', lambda *args: None)
    monkeypatch.setattr(protocols, 'log_query', lambda *args: None)
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_compare_passes_apostrophe_in_slug_as_data(client, monkeypatch):
    slug = "protocol's-test"
    ch = Mock()
    ch.query.return_value = SimpleNamespace(result_rows=[])
    monkeypatch.setattr(compare, 'get_ch_client', lambda: ch)
    response = client.get('/compare', params={'slugs': slug, 'start_date':'2026-11-01', 'end_date':'2026-11-02'})
    assert response.status_code == 404
    sql = ch.query.call_args.args[0]
    assert slug not in sql
    assert ch.query.call_args.kwargs['parameters'] == {'slugs':[slug]}


def test_invalid_date_range(client):
    response = client.get('/compare', params={'slugs':'aave', 'start_date':'2026-12-01', 'end_date':'2026-11-01'})
    assert response.status_code == 400


def test_negative_limit(client):
    assert client.get('/protocols?limit=-1').status_code == 422


def test_unknown_chain_is_reported(client, monkeypatch):
    ch = Mock()
    ch.query.return_value = SimpleNamespace(result_rows=[])
    monkeypatch.setattr(protocols, 'get_ch_client', lambda: ch)
    assert client.get('/protocols?chain=Unknown').status_code == 404
