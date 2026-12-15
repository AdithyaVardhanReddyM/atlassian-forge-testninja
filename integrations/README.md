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
      - pipe: docker://us-docker.pkg.dev/testninjs/public/testninja-report:1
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
docker build -t us-docker.pkg.dev/testninjs/public/testninja-report:1 integrations/bitbucket-pipe
docker push us-docker.pkg.dev/testninjs/public/testninja-report:1
```
