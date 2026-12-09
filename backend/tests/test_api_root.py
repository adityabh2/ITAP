"""Opening the API port in a browser sends people to the web app instead of a bare 404."""
from app.core.config import settings


def test_root_redirects_to_web_app(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307)
    assert r.headers["location"] == settings.frontend_url


def test_favicon_is_empty_not_404(client):
    assert client.get("/favicon.ico").status_code == 204
