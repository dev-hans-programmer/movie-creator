from types import SimpleNamespace

from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families

from app.core.config import Settings
from app.main import create_app


def test_metrics_exposes_database_transaction_summary() -> None:
    app = create_app(Settings(environment="testing", database_url=None))
    with TestClient(app) as client:
        app.state.database = SimpleNamespace(
            transaction_count=2, transaction_seconds=0.5
        )
        response = client.get("/metrics")

    assert response.status_code == 200
    samples = {
        sample.name: sample.value
        for family in text_string_to_metric_families(response.text)
        for sample in family.samples
    }
    assert samples["movie_db_transaction_duration_seconds_count"] == 2
    assert samples["movie_db_transaction_duration_seconds_sum"] == 0.5
