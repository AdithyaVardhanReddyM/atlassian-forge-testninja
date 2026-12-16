# The TestNinja step

One step, added after a team's existing deploy, tells TestNinja where a commit is running. TestNinja then tests the pull request with that commit at that address. It works for any hosting: the team's own servers, Kubernetes, AWS, a shared QA server, or a host TestNinja doesn't recognise.

Create the key under **Previews** in TestNinja settings (Jira settings > Apps > TestNinja) and store it as a secured variable: a Bitbucket workspace or repository variable, or a GitHub secret. One key serves every repository in the workspaces connected to that Jira site.

By default the step never fails your pipeline. If TestNinja can't be reached or the key is wrong, it prints a warning and carries on. Set `FAIL_ON_ERROR: "true"` (or `fail-on-error: true`) to fail the step instead.

## Bitbucket Pipelines

With the pipe (`bitbucket-pipe/`):

```yaml
- step:
    name: Deploy preview
    script:
      - ./deploy-preview.sh                     # your deploy, unchanged
      - pipe: docker://us-docker.pkg.dev/testninjs/public/testninja-report:2
        variables:
          TESTNINJA_KEY: $TESTNINJA_KEY
          PREVIEW_URL: "https://pr-$BITBUCKET_PR_ID.preview.acme.com"
          ENVIRONMENT: "preview"                # optional: qa2, staging...
```

Without the pipe, with curl in any build image:

```yaml
      - >-
        curl -sS -X POST "https://testninja-backend-958932356400.us-east4.run.app/report/deployment"
        -H "Authorization: Bearer $TESTNINJA_KEY" -H "Content-Type: application/json"
        -d "{\"url\": \"https://pr-$BITBUCKET_PR_ID.preview.acme.com\", \"commit\": \"$BITBUCKET_COMMIT\",
        \"repository\": \"$BITBUCKET_REPO_FULL_NAME\", \"workspaceUuid\": \"$BITBUCKET_REPO_OWNER_UUID\"}"
        || true
```

`BITBUCKET_PR_ID` is only set in `pull-requests:` pipelines. In a branch pipeline, use whatever address your deploy produced.

## GitHub Actions

Often no step is needed on GitHub: Vercel, Netlify and Render write a deployment record for each commit, and so does any workflow job that deploys with an `environment` that has a `url`. TestNinja reads those. Add the step when a deploy creates no deployment record.

With curl (works today):

```yaml
- name: Tell TestNinja where this commit runs
  run: >-
    curl -sS -X POST "https://testninja-backend-958932356400.us-east4.run.app/report/deployment"
    -H "Authorization: Bearer $TESTNINJA_KEY" -H "Content-Type: application/json"
    -d "{\"url\": \"https://pr-${{ github.event.number }}.preview.acme.com\",
    \"commit\": \"${{ github.event.pull_request.head.sha || github.sha }}\",
    \"repository\": \"${{ github.repository }}\", \"host\": \"github\"}"
    || true
  env:
    TESTNINJA_KEY: ${{ secrets.TESTNINJA_KEY }}
```

With the action, once it is published from a public repository (this one is private until submission):

```yaml
- uses: AdithyaVardhanReddyM/atlassian-forge-testninja/integrations/github-action@main
  with:
    key: ${{ secrets.TESTNINJA_KEY }}
    url: https://pr-${{ github.event.number }}.preview.acme.com
```

The action reports the pull request's head commit (`github.event.pull_request.head.sha`), not the merge commit that `GITHUB_SHA` names in `pull_request` workflows.

## Mobile apps

For a mobile app, the same step hands TestNinja the app builds of a commit instead of an address. TestNinja installs them on a cloud Android emulator and iPhone simulator (Limrun) and tests the pull request's acceptance criteria with real taps, swipes, long presses and pinches, recording each phone.

- **Android:** the `.apk` (a debug build is fine). An `.aab` cannot be installed; build an `.apk` or use `bundletool build-apks --mode universal`.
- **iPhone:** a simulator build, the `.app` folder from `xcodebuild -sdk iphonesimulator` (the step zips it), or a `.zip` of it. An `.ipa` only runs on real iPhones.

GitHub Actions:

```yaml
- uses: AdithyaVardhanReddyM/atlassian-forge-testninja/integrations/github-action@main
  with:
    key: ${{ secrets.TESTNINJA_KEY }}
    android-build: android/app/build/outputs/apk/debug/app-debug.apk
    ios-build: ios/build/Build/Products/Debug-iphonesimulator/MyApp.app
```

Bitbucket Pipelines (Android; Bitbucket has no Macs to build the iPhone app):

```yaml
- pipe: docker://us-docker.pkg.dev/testninjs/public/testninja-report:2
  variables:
    TESTNINJA_KEY: $TESTNINJA_KEY
    ANDROID_BUILD: app/build/outputs/apk/debug/app-debug.apk
```

Any other CI, in three calls: ask for an upload link, PUT the file, say it is complete.

```bash
R=$(curl -sS -X POST "$TESTNINJA/report/build" -H "Authorization: Bearer $TESTNINJA_KEY" \
  -H "Content-Type: application/json" \
  -d '{"fileName": "app-debug.apk", "commit": "<sha>", "repository": "acme/tasks", "host": "github"}')
curl -sS -X PUT "$(echo "$R" | jq -r .uploadUrl)" \
  -H "Content-Type: $(echo "$R" | jq -r '.uploadHeaders["Content-Type"]')" --upload-file app-debug.apk
curl -sS -X POST "$(echo "$R" | jq -r .completeUrl)" -H "Authorization: Bearer $TESTNINJA_KEY"
```

`POST /report/build` takes `platform` (`android` or `ios`, else read from the file name), `fileName`, `size`, `commit`, `repository`, `host`, and optionally `pullRequest`, `branch`, `buildUrl`, `name` and `appId`. Instead of a file, send `url`: a download link the phones fetch themselves. The `complete` answer says which pull requests TestNinja will test. A repository that sends builds has each commit wait for its build before testing.

## Any other CI (Jenkins, CircleCI, GitLab, Argo CD)

`POST /report/deployment` with `Authorization: Bearer <key>` and a JSON body:

| Field | Required | Meaning |
|---|---|---|
| `url` | when `status` is `ready` | Where the commit now runs |
| `commit` | yes | The deployed commit's hash (7 to 40 characters) |
| `repository` | yes | `workspace/repo` (Bitbucket) or `owner/repo` (GitHub) |
| `host` | no | `bitbucket` (default) or `github` |
| `repositoryUuid`, `workspaceUuid` | no | Bitbucket's `{…}` ids, when the full name may change |
| `environment` | no | A name for the place: `preview`, `qa2`, `staging` |
| `status` | no | `ready` (default), `building` or `failed` |
| `pullRequest`, `branch`, `buildUrl`, `name` | no | Shown in TestNinja's messages |

The answer is `{"ok": true, "message": "…", "pullRequests": [42]}`. The message says which pull requests TestNinja will test.

When a later report puts another commit at the same address (a shared QA server), earlier reports for that address stop counting. TestNinja never tests a commit at an address that has since moved on.

## Publishing the pipe

The pipe is a small Docker image. Build and push it to a public registry, then use it as `pipe: docker://<image>`:

```bash
gcloud builds submit integrations/bitbucket-pipe \
  --tag us-docker.pkg.dev/testninjs/public/testninja-report:2 --project testninjs
```
