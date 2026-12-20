"""Recording links: one posted in Jira opens whatever the repository; one in a pull request
follows the team's picture setting."""

from testninja_backend import media


def test_jira_and_pull_request_links_are_signed_apart(monkeypatch):
    monkeypatch.setenv("TESTNINJA_CREDENTIALS_KEY", "a-test-key-for-signing-links-only")
    media._key.cache_clear()
    monkeypatch.setattr("testninja_backend.previews.public_url", lambda: "https://svc")
    run = "0f8b3c2e-1d2c-4a5b-9c8d-7e6f5a4b3c2d"
    jira = media.watch_url(run)
    pr = media.watch_url(run, 2, for_pr=True)
    assert jira == f"https://svc/watch/{run}?k={media.sign(run, media.WATCH)}"
    assert pr == f"https://svc/watch/{run}?k={media.sign(run, media.WATCH_PR)}&c=2"
    assert media.sign(run, media.WATCH) != media.sign(run, media.WATCH_PR)


def test_live_page_keeps_the_phone_picture_between_polls():
    from testninja_backend.live import PAGE
    # The screen is built once per tab; later polls swap a preloaded picture in.
    assert "function refreshPhone()" in PAGE
    assert "if(shown!==key)" in PAGE
    assert 'class="island"' in PAGE


def test_live_tabs_keep_the_run_order():
    from testninja_backend.live import PAGE, _frames  # noqa: F401
    assert "order by screen" in __import__("inspect").getsource(_frames)
    assert "rank(a)-rank(b)" in PAGE
