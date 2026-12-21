# TestNinja judging checklist

The [official rules](https://codegeist2026.devpost.com/rules) require installation access and setup instructions. The [public walkthrough](https://testninja-backend-958932356400.us-east4.run.app/) lives in `services/backend/src/testninja_backend/static/start.html`. It is also the GitHub App homepage.

## Before submitting

- Use the complete **Installation link** from the [Jira distribution page](https://developer.atlassian.com/console/myapps/96424488-2630-4fe7-8071-39121ca49ec1/manage/distribution) for the main install. Keep the optional [Bitbucket companion](https://developer.atlassian.com/console/myapps/f7c5f8f1-b44a-476d-a5a5-143277699c76/manage/distribution) separate. These console URLs are for maintainers. Only send judges the signed installer URLs. Keep them out of Git and the public walkthrough.
- Confirm each link opens **Get app** for the intended product. If the form has a single link field, put the companion link in the judge instructions. Check the entire URL survives pasting and saving.
- Select **Apps for Software Teams** and **Best Agents**. Include the Forge implementation and agent descriptions. The coding-agent MCP endpoint is separate from the Atlassian MCP bonus.
- Check that the English video is public on YouTube, ideally under five minutes, and that you have permission to use its third-party material. Review all required fields. Deadline is 22 December 2026 at noon Pacific.
- On a site without an existing installation, run the public walkthrough. Verify the Jira recording and result for both builds, then try the assigned agent if available. The sample creates four work items tagged `testninja-sample` and a demo account. Repeating setup skips existing items with matching summaries. Use a fresh project to test changed fixture descriptions.

## Keep available through 3 February 2027 at 5 pm Pacific

Leave both signed links active. Keep the hosted sample deployments, database, Cloud Run service and runner, browser service, storage and model credits available. Check the [health endpoint](https://testninja-backend-958932356400.us-east4.run.app/health) and the install screen’s support inbox. The health endpoint checks database connectivity only.

Run the following from the repository root to check the sample previews in isolated Chromium after installing the matching Playwright browser. This exercises the live demo apps directly. A Jira run is still needed to check Forge, the test agent and recording playback together.

```sh
uv run --frozen --all-packages --with playwright==1.66.1 python demo/check_previews.py
```
