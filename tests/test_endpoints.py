def test_index(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"PhishGuard | Phishing Detector" in response.data
    assert b"upwind" not in response.data.lower()


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
