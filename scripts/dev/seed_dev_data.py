#!/usr/bin/env python
"""Populate a local Galaxy with users, histories, workflows, pages and visualizations.

A fresh development instance has nothing in it, which makes any list, profile
or dashboard view impossible to judge. This script creates a handful of
fictional researchers and gives each of them content with plausible names, so
those views can be looked at, screenshotted and reviewed.

Usage::

    python scripts/dev/seed_dev_data.py --url http://localhost:8080 --api-key <admin key>

The API key must belong to an admin (the bootstrap ``master_api_key`` works).
Accounts are created with a shared password, printed in the summary at the end.
Rerunning is safe: existing seed accounts are reused rather than duplicated.
"""

import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from seed_data.seeder import (  # noqa: E402
    DEFAULT_EMAIL_DOMAIN,
    DEFAULT_PASSWORD,
    RemoteTargetRefused,
    SeedConfig,
    Seeder,
    SeedResult,
)

log = logging.getLogger("seed_dev_data")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:8080", help="Base URL of the target Galaxy.")
    parser.add_argument(
        "--api-key",
        default=os.environ.get("GALAXY_ADMIN_API_KEY", ""),
        help="Admin or bootstrap API key. Defaults to $GALAXY_ADMIN_API_KEY.",
    )
    parser.add_argument("--users", type=int, default=None, dest="limit", help="Seed only the first N personas.")
    parser.add_argument("--email-domain", default=DEFAULT_EMAIL_DOMAIN, help="Email domain for the seed accounts.")
    parser.add_argument("--password", default=DEFAULT_PASSWORD, help="Password given to every seed account.")
    parser.add_argument("--no-wait", action="store_true", help="Do not wait for upload jobs to finish.")
    parser.add_argument("--job-timeout", type=int, default=120, help="Seconds to wait for each upload job.")
    parser.add_argument("--dry-run", action="store_true", help="Report what would be created, change nothing.")
    parser.add_argument(
        "--force-remote",
        action="store_true",
        help="Allow a non-localhost target. This script creates accounts and publishes content.",
    )
    parser.add_argument(
        "--purge",
        action="store_true",
        help="Delete and purge previously seeded accounts instead of creating anything.",
    )
    parser.add_argument(
        "--fetch-eu",
        action="store_true",
        help="Also import published workflows from a public server. Expect missing-tool warnings.",
    )
    parser.add_argument("--eu-url", default="https://usegalaxy.eu", help="Public server used by --fetch-eu.")
    parser.add_argument("--eu-workflows", type=int, default=5, help="How many published workflows to fetch.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Debug logging.")
    return parser.parse_args(argv)


def config_from_args(args: argparse.Namespace) -> SeedConfig:
    return SeedConfig(
        url=args.url,
        api_key=args.api_key,
        email_domain=args.email_domain,
        password=args.password,
        limit=args.limit,
        wait_for_jobs=not args.no_wait,
        job_timeout=args.job_timeout,
        dry_run=args.dry_run,
        force_remote=args.force_remote,
        fetch_eu=args.fetch_eu,
        eu_url=args.eu_url,
        eu_workflows=args.eu_workflows,
    )


def print_failures(failures: list[str]) -> None:
    if not failures:
        return
    print(f"{len(failures)} problem(s):")
    for failure in failures:
        print(f"  - {failure}")
    print()


def print_summary(result: SeedResult, url: str) -> None:
    header = f"{'username':<12} {'password':<18} {'hist':>4} {'wf':>4} {'page':>4} {'viz':>4}  profile"
    print()
    print(header)
    print("-" * len(header))
    for user in result.users:
        print(
            f"{user.username:<12} {user.password:<18} {user.histories:>4} {user.workflows:>4} "
            f"{user.pages:>4} {user.visualizations:>4}  {user.profile}"
        )
    print()
    if result.profile_api:
        published = [user for user in result.users if user.profile == "published"]
        if published:
            print("Public profile pages:")
            for user in published:
                print(f"  {url.rstrip('/')}/profile/{user.username}")
            print()
    else:
        print("Profile API not present on this instance; profile fields were skipped.\n")
    print_failures(result.failures)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )
    if not args.api_key:
        log.error("An admin API key is required (--api-key or $GALAXY_ADMIN_API_KEY).")
        return 2
    seeder = Seeder(config_from_args(args))
    try:
        if args.purge:
            removed = seeder.purge()
            print(f"Purged {len(removed)} seed account(s).")
            for email in removed:
                print(f"  - {email}")
            print_failures(seeder.result.failures)
            return 1 if seeder.result.failures else 0
        result = seeder.run()
    except RemoteTargetRefused as error:
        log.error("%s", error)
        return 2
    print_summary(result, args.url)
    return 1 if result.failures else 0


if __name__ == "__main__":
    sys.exit(main())
