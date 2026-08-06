"""Orchestration for the development data seeder.

The seeder talks to a running Galaxy over its HTTP API. It uses an admin key
once, to create accounts and mint a key per account, and then does all content
creation as the account that should own it. That keeps the resulting data
indistinguishable from data a real user produced.

Every step is idempotent at the account level: rerunning against an instance
that already has the seed accounts reuses them instead of failing.
"""

import logging
from dataclasses import (
    dataclass,
    field,
)
from typing import Any
from urllib.parse import urlparse

from .catalog import (
    build_workflow,
    dataset_content,
    load_personas,
    recipe_tool_ids,
)
from .client import (
    ApiError,
    GalaxyApiClient,
    JobTimeout,
)

log = logging.getLogger(__name__)

LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "[::1]"}
DEFAULT_EMAIL_DOMAIN = "seed.galaxy.dev"
DEFAULT_PASSWORD = "seedpassword123"
# Tried in order; the first one this instance actually ships wins.
PREFERRED_VISUALIZATIONS = ["nvd3_bar", "jqplot_bar", "tabulator", "csv", "h5web"]


@dataclass
class SeedConfig:
    url: str = "http://localhost:8080"
    api_key: str = ""
    email_domain: str = DEFAULT_EMAIL_DOMAIN
    password: str = DEFAULT_PASSWORD
    limit: int | None = None
    wait_for_jobs: bool = True
    job_timeout: int = 120
    dry_run: bool = False
    force_remote: bool = False
    fetch_eu: bool = False
    eu_url: str = "https://usegalaxy.eu"
    eu_workflows: int = 5

    def is_local(self) -> bool:
        return (urlparse(self.url).hostname or "") in LOCAL_HOSTNAMES


@dataclass
class SeededUser:
    username: str
    email: str
    password: str
    user_id: str
    created: bool
    histories: int = 0
    workflows: int = 0
    pages: int = 0
    visualizations: int = 0
    profile: str = "skipped"


@dataclass
class SeedResult:
    users: list[SeededUser] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    profile_api: bool = False
    visualization_type: str | None = None


class RemoteTargetRefused(RuntimeError):
    """The target instance is not local and --force-remote was not passed."""


class Seeder:
    def __init__(self, config: SeedConfig) -> None:
        self.config = config
        self.admin = GalaxyApiClient(config.url, config.api_key)
        self.result = SeedResult()
        self.available_tools: set[str] = set()

    # -- public entry points --------------------------------------------------

    def run(self) -> SeedResult:
        self._guard_target()
        personas = load_personas()
        if self.config.limit is not None:
            personas = personas[: self.config.limit]
        self._preflight()
        eu_workflows = self._fetch_eu_workflows() if self.config.fetch_eu else []
        for index, persona in enumerate(personas):
            self._seed_persona(persona, eu_workflows[index : index + 1])
        return self.result

    def purge(self) -> list[str]:
        """Delete and purge every account this seeder owns. Local targets only."""
        self._guard_target()
        removed = []
        for persona in load_personas():
            email = self._email_for(persona["username"])
            user = self._find_user(email)
            if user is None:
                continue
            if self.config.dry_run:
                removed.append(email)
                continue
            try:
                self.admin.delete(f"users/{user['id']}", params={"purge": "true"})
                removed.append(email)
            except ApiError as error:
                if error.status_code == 403:
                    self.result.failures.append(
                        f"purge {email}: refused. Set 'allow_user_deletion: true' in galaxy.yml and restart."
                    )
                else:
                    self.result.failures.append(f"purge {email}: {error}")
        return removed

    # -- preflight ------------------------------------------------------------

    def _guard_target(self) -> None:
        if not self.config.is_local() and not self.config.force_remote:
            raise RemoteTargetRefused(
                f"{self.config.url} is not a local instance. This script creates accounts and "
                "publishes content; pass --force-remote only if you are certain."
            )

    def _preflight(self) -> None:
        config = self.admin.get("configuration", params={"keys": "brand,version_major"})
        log.info("Target Galaxy %s", config.get("version_major", "unknown"))
        self.available_tools = self._load_tool_ids()
        self.result.visualization_type = self._pick_visualization_type()
        if self.result.visualization_type is None:
            log.warning("This instance ships no visualization plugins; visualizations will be skipped")

    def _load_tool_ids(self) -> set[str]:
        try:
            tools = self.admin.get("tools", params={"in_panel": "false"})
        except ApiError as error:
            log.warning("Could not list tools (%s); workflow tool checks disabled", error)
            return set()
        return {tool["id"] for tool in tools if isinstance(tool, dict) and "id" in tool}

    def _pick_visualization_type(self) -> str | None:
        try:
            plugins = self.admin.get("plugins")
        except ApiError as error:
            log.warning("Could not list visualization plugins (%s); skipping visualizations", error)
            return None
        names = {plugin.get("name") for plugin in plugins if isinstance(plugin, dict)}
        for preferred in PREFERRED_VISUALIZATIONS:
            if preferred in names:
                return preferred
        return next(iter(sorted(name for name in names if name)), None)

    # -- accounts -------------------------------------------------------------

    def _email_for(self, username: str) -> str:
        return f"{username}@{self.config.email_domain}"

    def _find_user(self, email: str) -> dict[str, Any] | None:
        users = self.admin.get("users", params={"f_email": email})
        for user in users:
            if user.get("email") == email:
                return user
        return None

    def _ensure_user(self, persona: dict[str, Any]) -> tuple[SeededUser, GalaxyApiClient | None]:
        username = persona["username"]
        email = self._email_for(username)
        existing = self._find_user(email)
        if self.config.dry_run:
            return SeededUser(username, email, self.config.password, "dry-run", existing is None), None
        if existing is None:
            created = self.admin.post(
                "users",
                json_body={"username": username, "email": email, "password": self.config.password},
            )
            user_id = created["id"]
            was_created = True
        else:
            user_id = existing["id"]
            was_created = False
        api_key = self.admin.post(f"users/{user_id}/api_key")
        if isinstance(api_key, dict):
            api_key = api_key.get("key", "")
        return (
            SeededUser(username, email, self.config.password, user_id, was_created),
            self.admin.as_user(str(api_key)),
        )

    # -- content --------------------------------------------------------------

    def _seed_persona(self, persona: dict[str, Any], eu_workflows: list[dict[str, Any]]) -> None:
        try:
            seeded, client = self._ensure_user(persona)
        except ApiError as error:
            self.result.failures.append(f"user {persona['username']}: {error}")
            return
        self.result.users.append(seeded)
        if client is None:
            return
        seeded.histories = self._guard(persona, "histories", lambda: self._seed_histories(client, persona))
        seeded.workflows = self._guard(
            persona, "workflows", lambda: self._seed_workflows(client, persona, eu_workflows)
        )
        seeded.pages = self._guard(persona, "pages", lambda: self._seed_pages(client, persona))
        seeded.visualizations = self._guard(
            persona, "visualizations", lambda: self._seed_visualizations(client, persona)
        )
        seeded.profile = self._seed_profile(client, seeded, persona)

    def _guard(self, persona: dict[str, Any], label: str, work: Any) -> int:
        try:
            return work()
        except (ApiError, JobTimeout) as error:
            self.result.failures.append(f"{persona['username']} {label}: {error}")
            return 0

    def _seed_histories(self, client: GalaxyApiClient, persona: dict[str, Any]) -> int:
        count = 0
        for spec in persona.get("histories", []):
            history = client.post("histories", json_body={"name": spec["name"]})
            history_id = history["id"]
            client.put(
                f"histories/{history_id}",
                json_body={"annotation": spec.get("annotation", ""), "tags": spec.get("tags", [])},
            )
            for dataset in spec.get("datasets", []):
                self._upload(client, history_id, dataset)
            if spec.get("published"):
                client.put(f"histories/{history_id}/publish")
            count += 1
        return count

    def _upload(self, client: GalaxyApiClient, history_id: str, dataset: dict[str, Any]) -> None:
        payload = {
            "history_id": history_id,
            "targets": [
                {
                    "destination": {"type": "hdas"},
                    "items": [
                        {
                            "src": "pasted",
                            "paste_content": dataset_content(dataset["sample"], dataset.get("rows", 40)),
                            "name": dataset["name"],
                            "ext": dataset.get("ext", "tabular"),
                        }
                    ],
                }
            ],
        }
        response = client.post("tools/fetch", json_body=payload)
        if not self.config.wait_for_jobs:
            return
        for job in response.get("jobs", []):
            state = client.wait_for_job(job["id"], timeout=self.config.job_timeout)
            if state != "ok":
                log.warning("Upload %s finished in state %s", dataset["name"], state)

    def _seed_workflows(
        self,
        client: GalaxyApiClient,
        persona: dict[str, Any],
        eu_workflows: list[dict[str, Any]],
    ) -> int:
        count = 0
        for spec in persona.get("workflows", []):
            recipe = spec["recipe"]
            missing = recipe_tool_ids(recipe) - self.available_tools if self.available_tools else set()
            if missing:
                self.result.failures.append(
                    f"{persona['username']} workflow '{spec['name']}': tools not installed: {sorted(missing)}"
                )
                continue
            document = build_workflow(
                spec["name"],
                recipe,
                annotation=spec.get("annotation", ""),
                tags=spec.get("tags", []),
            )
            count += self._import_workflow(client, document, spec.get("published", False))
        for imported in eu_workflows:
            count += self._import_workflow(client, imported, published=True)
        return count

    def _import_workflow(self, client: GalaxyApiClient, document: dict[str, Any], published: bool) -> int:
        stored = client.post("workflows", json_body={"workflow": document})
        workflow_id = stored["id"]
        if published:
            client.put(f"workflows/{workflow_id}/publish")
        return 1

    def _seed_pages(self, client: GalaxyApiClient, persona: dict[str, Any]) -> int:
        count = 0
        for spec in persona.get("pages", []):
            page = client.post(
                "pages",
                json_body={
                    "title": spec["title"],
                    "slug": f"{persona['username']}-{spec['slug']}",
                    "content": spec["content"],
                    "content_format": "markdown",
                    "annotation": spec.get("annotation", ""),
                },
            )
            if spec.get("published"):
                client.put(f"pages/{page['id']}/publish")
            count += 1
        return count

    def _seed_visualizations(self, client: GalaxyApiClient, persona: dict[str, Any]) -> int:
        visualization_type = self.result.visualization_type
        specs = persona.get("visualizations", [])
        if not specs:
            return 0
        if visualization_type is None:
            # Reported once during preflight; an instance without visualization
            # plugins is a normal configuration, not a seeding failure.
            return 0
        count = 0
        for index, spec in enumerate(specs):
            created = client.post(
                "visualizations",
                json_body={
                    "type": visualization_type,
                    "title": spec["title"],
                    "slug": f"{persona['username']}-viz-{index + 1}",
                    "annotation": spec.get("annotation", ""),
                    "config": {"dataset_id": None, "title": spec["title"]},
                },
            )
            if spec.get("published"):
                client.put(f"visualizations/{created['id']}/publish")
            count += 1
        return count

    # -- profile (only present on branches that ship the feature) -------------

    def _seed_profile(self, client: GalaxyApiClient, seeded: SeededUser, persona: dict[str, Any]) -> str:
        payload = {
            "published": persona.get("profile_published", False),
            "display_name": persona.get("display_name"),
            "description": persona.get("description"),
            "affiliation": persona.get("affiliation"),
            "research_interests": persona.get("research_interests"),
            "orcid": persona.get("orcid"),
            "avatar_seed": persona.get("avatar_seed"),
            "links": persona.get("links", []),
            "visible_sections": persona.get("visible_sections", {}),
        }
        payload = {key: value for key, value in payload.items() if value is not None}
        try:
            client.put(f"users/{seeded.user_id}/profile", json_body=payload)
        except ApiError as error:
            if error.status_code == 404:
                return "unavailable"
            self.result.failures.append(f"{persona['username']} profile: {error}")
            return "failed"
        self.result.profile_api = True
        return "published" if payload.get("published") else "unpublished"

    # -- optional usegalaxy.eu reference data ---------------------------------

    def _fetch_eu_workflows(self) -> list[dict[str, Any]]:
        """Download a few published workflows from a public server.

        These reference real tool ids from the Tool Shed, which a development
        instance almost certainly does not have installed, so the imported
        workflows will show missing-tool warnings. That is the point of the
        flag: it is how you reproduce what a real user's workflow list looks
        like on a server with a full tool set.
        """
        remote = GalaxyApiClient(self.config.eu_url, api_key=None)
        try:
            listing = remote.get(
                "workflows",
                params={"show_published": "true", "limit": self.config.eu_workflows, "sort_by": "update_time"},
            )
        except ApiError as error:
            self.result.failures.append(f"usegalaxy.eu listing: {error}")
            return []
        documents = []
        for summary in listing[: self.config.eu_workflows]:
            try:
                documents.append(remote.get(f"workflows/{summary['id']}/download"))
            except ApiError as error:
                self.result.failures.append(f"usegalaxy.eu download {summary.get('name')}: {error}")
        log.info("Fetched %d published workflows from %s", len(documents), self.config.eu_url)
        return documents
