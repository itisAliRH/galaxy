# Development data seeder

`seed_dev_data.py` fills a local Galaxy with fictional users and the kind of content they would plausibly own: histories with uploaded datasets, workflows, pages and visualizations, a mix of published and private, with tags and annotations.

It exists because a fresh development database is empty, and an empty database makes list views, dashboards, search and profile pages impossible to evaluate or screenshot.

## Requirements

- A running Galaxy you are willing to write to.
- An admin API key. The bootstrap `master_api_key` from your `galaxy.yml` works.
- `requests` (already a Galaxy dependency).

## Usage

```bash
python scripts/dev/seed_dev_data.py --url http://localhost:8080 --api-key <admin key>
```

The script prints a table of the accounts it created, their shared password, how much content each got, and the URL of each public profile page.

Useful flags:

| Flag | Effect |
| --- | --- |
| `--users N` | Seed only the first N personas. |
| `--dry-run` | Report what would happen, change nothing. |
| `--no-wait` | Do not wait for upload jobs to reach a terminal state. Much faster, datasets stay queued. |
| `--purge` | Delete and purge previously seeded accounts. |
| `--fetch-eu` | Additionally import published workflows from a public server (default `usegalaxy.eu`). |
| `--force-remote` | Required to target anything other than localhost. |

Rerunning is safe. Accounts are matched by email and reused; content is added again, so repeated runs accumulate histories.

## Safety

The script refuses to run against a non-localhost URL unless `--force-remote` is passed, because it creates accounts and publishes content. `--purge` deletes accounts and is subject to the same guard, and additionally needs `allow_user_deletion: true` in your `galaxy.yml` — without it Galaxy rejects the delete and the script says so.

All accounts share the email domain `seed.galaxy.dev` and a fixed password, which is what makes `--purge` able to identify them. Both are configurable with `--email-domain` and `--password`.

## Where the data comes from

`seed_data/personas.json` holds the roster. The names, emails, ORCIDs and links in it are invented; the affiliations, research interests and content titles are modelled on the kind of public work visible on usegalaxy.eu and in the Galaxy Training Network. No real person is described.

Workflows are assembled from recipes in `seed_data/catalog.py` that use only tools shipped in Galaxy's default `tool_conf.xml.sample`, so they import into an out-of-the-box instance without missing-tool warnings. The workflow and step names are domain flavoured; the tools underneath are the generic text manipulation ones.

`--fetch-eu` is the opposite trade: it imports genuinely real published workflows, which reference Tool Shed tools a development instance will not have installed. Use it when you specifically want to see what the UI does with missing tools.

## Optional features

Some content types only exist on some branches. The seeder feature-detects them:

- **User profiles** (`PUT /api/users/{id}/profile`) — if the endpoint returns 404 the profile fields in `personas.json` are skipped and the summary says so.
- **Visualizations** — the script asks `/api/plugins` which visualization types this instance ships and uses the first one it recognises; if none are available it skips visualizations.

## Adding a persona

Add an entry to `seed_data/personas.json`. `recipe` on a workflow must name a key in `RECIPES` in `seed_data/catalog.py`, and `sample` on a dataset must name a key in `SAMPLES` there.
