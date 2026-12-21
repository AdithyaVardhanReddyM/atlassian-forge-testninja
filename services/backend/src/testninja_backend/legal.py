"""Privacy policy, terms of service and support: the pages linked from TestNinja's install screen.

Plain HTML, no sign-in. Keep the privacy page in step with what the service actually stores and
where it sends data (models, browsers, phones).
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

SUPPORT_EMAIL = "mavr10.7.004@gmail.com"
UPDATED = "21 December 2026"

STYLE = """
body{font:15px/1.6 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#172b4d;
margin:0;background:#f7f8f9}
main{max-width:720px;margin:48px auto;padding:40px 48px;background:#fff;border:1px solid #dcdfe4;
border-radius:16px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 6px}
p,li{color:#44546f}.muted{color:#626f86;font-size:13px}a{color:#c2410c}
nav{margin-top:32px;font-size:13px}nav a{margin-right:16px}
"""


def page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{title} · TestNinja</title><link rel='icon' href='/assets/testninja-icon-64.png'>"
        f"<style>{STYLE}</style></head><body><main><h1>{title}</h1>"
        f"<p class='muted'>TestNinja for Jira, Confluence and Bitbucket · Updated {UPDATED}</p>"
        f"{body}<nav><a href='/'>Getting started</a><a href='/privacy'>Privacy</a><a href='/terms'>Terms</a>"
        f"<a href='/support'>Support</a></nav></main></body></html>")


@router.get("/privacy", include_in_schema=False)
async def privacy() -> HTMLResponse:
    return page("Privacy policy", f"""
<p>TestNinja tests a work item's acceptance criteria on a running copy of your app, in a real
browser or phone, and reports the results in Jira, Confluence and your code host. This page says
what it keeps, where, and who else sees it.</p>
<h2>What TestNinja stores</h2>
<ul>
<li>Your site's address and cloud ID, and the settings your admins choose.</li>
<li>Atlassian account IDs of people who start runs, approve or request changes, and appear in
TestNinja's activity log. Names are read from Atlassian when shown, not stored.</li>
<li>Work item keys, summaries and acceptance criteria that TestNinja tests, and pull request
details (repository, branch, commit, author) from connected Bitbucket or GitHub accounts.</li>
<li>Run results: each step, screenshots and recordings of the app under test, and the model's
notes.</li>
<li>Test accounts your admins save for signing in to the app under test. Passwords are encrypted
at rest and are only typed on the addresses your admins allow.</li>
</ul>
<h2>Where it is kept</h2>
<p>On Google Cloud in the United States (Cloud Run, Cloud Storage) and in a Neon Postgres
database. Data is sent over HTTPS and access is limited to the TestNinja service.</p>
<h2>Who else processes it</h2>
<ul>
<li>AI models: the steps and pages of a run are sent to a model to drive the browser and judge
results (OpenRouter and Google Vertex AI by default, or the provider your admins connect in
TestNinja's settings).</li>
<li>Browsers and phones: runs happen in Daytona sandboxes and on Limrun cloud phones, which are
deleted after each run.</li>
<li>Atlassian, Bitbucket and GitHub, where TestNinja writes its results.</li>
</ul>
<p>TestNinja does not sell data, show ads, or use your data to train models.</p>
<h2>How long it is kept, and deleting it</h2>
<p>Results stay while TestNinja is installed so your team can see history. To delete your site's
data, email <a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a>; we delete it within 30 days.</p>
<h2>Contact</h2>
<p><a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a></p>""")


@router.get("/terms", include_in_schema=False)
async def terms() -> HTMLResponse:
    return page("Terms of service", f"""
<p>TestNinja is offered free of charge, as is, while it is evaluated (including for Atlassian
Codegeist 2026). By installing it you agree to these terms.</p>
<h2>Using TestNinja</h2>
<ul>
<li>Point TestNinja only at apps you are allowed to test. It clicks, types and submits forms the
way a person would.</li>
<li>Use test accounts and test data. Don't give it real payment details or production
credentials.</li>
<li>Its results come from automated agents and AI models; review them before relying on them.
An approval in TestNinja is your team's decision, not TestNinja's.</li>
</ul>
<h2>No warranty</h2>
<p>TestNinja is provided without warranty of any kind. To the extent the law allows, we are not
liable for any loss arising from its use.</p>
<h2>Changes</h2>
<p>We may change or stop the service. We'll update this page when the terms change.</p>
<p>Questions: <a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a>. See also the
<a href="/privacy">privacy policy</a>.</p>""")


@router.get("/support", include_in_schema=False)
async def support() -> HTMLResponse:
    return page("Support", f"""
<p>Questions, problems, or something TestNinja got wrong? Email
<a href="mailto:{SUPPORT_EMAIL}">{SUPPORT_EMAIL}</a> with your site address and the work item
key, and we'll reply within a day.</p>
<h2>Getting started</h2>
<p>After installing, open <b>Apps &gt; TestNinja</b> in Jira and choose <b>Try it on the sample
project</b>: it adds four work items and a test account for a small demo app. Open one and
press <b>Run test</b>.</p>""")
