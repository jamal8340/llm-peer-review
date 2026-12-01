from fastapi.testclient import TestClient
from api.main import app
from peer_review.fixtures import load_case


def test_preview_matches_fixture_and_includes_profiles():
    client = TestClient(app)
    response = client.get('/api/peer-review/cases/case_001')
    assert response.status_code == 200
    assert response.json() == {'case_id': 'case_001', **load_case('case_001').model_dump(mode='json')}


def test_preview_missing_case():
    assert TestClient(app).get('/api/peer-review/cases/not_found').status_code == 404


def test_preview_invalid_case():
    assert TestClient(app).get('/api/peer-review/cases/bad.id').status_code == 400
