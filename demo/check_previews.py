"""Check the live Ninja Tasks fixtures in fresh browsers with the public demo account.

From the repo root, with the backend workspace and Chromium installed:
    uv run --all-packages --with playwright python demo/check_previews.py
"""

from playwright.sync_api import expect, sync_playwright
from testninja_backend.criteria import parse_description
from testninja_backend.sample import SAMPLE_ACCOUNT, SAMPLE_URL, TICKETS, ticket_adf


def check(browser, url, *, broken_search=False, help_page=False):
    page = browser.new_page()
    try:
        page.goto(url, wait_until="domcontentloaded")
        page.locator('input[type="email"]').fill(SAMPLE_ACCOUNT["username"])
        page.locator('input[type="password"]').fill(SAMPLE_ACCOUNT["password"])
        page.get_by_role("button", name="Sign in").click()
        if help_page:
            expect(page.get_by_text("Ask Ninja", exact=True).first).to_be_visible()
            expect(page.get_by_role("button", name="Send")).to_be_visible()
            print("Help page and Ask Ninja loaded")
            return

        search = page.get_by_role("searchbox")
        search.fill("release")
        expect(page.get_by_text("Sharpen the release checklist")).to_be_visible()
        plan = page.get_by_text("Plan sprint demo")
        expect(plan).to_have_count(0)
        search.fill("PLAN")
        if broken_search:
            expect(page.get_by_text("No tasks match")).to_be_visible()
            expect(plan).to_have_count(0)
        else:
            expect(plan).to_be_visible()
        search.clear()
        expect(plan).to_be_visible()
        print("Search bug reproduced" if broken_search else "Search fix verified")
        if not broken_search:
            expect(page.get_by_role("button", name="Archive completed")).to_have_count(0)
            page.get_by_label("Task title").fill("Check the release")
            page.get_by_label("Priority", exact=True).select_option("high")
            page.get_by_role("button", name="Add task", exact=True).click()
            page.get_by_role("checkbox", name="Complete Check the release").check()
            print("Task creation, completion and disabled archive flag verified")
    finally:
        page.close()


if __name__ == "__main__":
    urls = {t["summary"]: parse_description(ticket_adf(t)).preview_url for t in TICKETS}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        check(browser, urls["Search tasks by title"], broken_search=True)
        check(browser, SAMPLE_URL)
        check(browser, urls["Ask Ninja: a help assistant on the Help page"], help_page=True)
        browser.close()
