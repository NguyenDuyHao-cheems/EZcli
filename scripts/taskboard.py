#!/usr/bin/env python3
"""GitHub Issues are canonical; optional Projects is a synchronized view."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from datetime import date
from typing import Any

REPO = "NguyenDuyHao-cheems/EZcli"
OWNER = REPO.split("/")[0]
TITLE = "EZcli — Implementation"
STATUS = {
    "todo": ("Todo", "b8cdec"),
    "in-progress": ("In Progress", "1d76db"),
    "blocked": ("Blocked", "d73a4a"),
    "in-review": ("In Review", "fbca04"),
    "done": ("Done", "0e8a16"),
}
PREFIX = "status:"
DEPENDENCY_LABEL = "blocked:dependency"


def gh(*args: str) -> str:
    return subprocess.run(
        ["gh", *args], check=True, text=True, stdout=subprocess.PIPE
    ).stdout


def data(*args: str) -> Any:
    return json.loads(gh(*args))


def labels(issue: dict[str, Any]) -> set[str]:
    return {label["name"] for label in issue["labels"]}


def completed(issue: dict[str, Any]) -> bool:
    return issue["state"] == "closed" and issue.get("state_reason") == "completed"


def current(issue: dict[str, Any]) -> str:
    if completed(issue):
        return "done"
    for name in STATUS:
        if name != "done" and PREFIX + name in labels(issue):
            return name
    return "todo"


def dependencies(issue: dict[str, Any]) -> list[int]:
    match = re.search(
        r"(?m)^## Dependencies\s*\n(.*?)(?=^## |\Z)",
        issue.get("body") or "",
        re.S,
    )
    if not match:
        return []
    return [int(n) for n in re.findall(r"(?m)^-\s+#(\d+)\b", match.group(1))]


def all_tasks() -> list[dict[str, Any]]:
    raw = gh(
        "api",
        "--paginate",
        f"repos/{REPO}/issues?state=all&labels=ezcli-task&per_page=100",
    )
    # Older gh releases concatenate JSON pages instead of supporting --slurp.
    decoder = json.JSONDecoder()
    pages = []
    while raw.strip():
        page, end = decoder.raw_decode(raw.lstrip())
        pages.extend(page)
        raw = raw.lstrip()[end:]
    return [issue for issue in pages if "pull_request" not in issue]


def edit_status(
    issue: dict[str, Any], status: str, *, dependency: bool = False
) -> None:
    old = labels(issue)
    wanted = {PREFIX + status}
    if dependency:
        wanted.add(DEPENDENCY_LABEL)
    managed = {
        name for name in old if name.startswith(PREFIX) or name == DEPENDENCY_LABEL
    }
    args = ["issue", "edit", str(issue["number"]), "--repo", REPO]
    if add := wanted - old:
        args += ["--add-label", ",".join(sorted(add))]
    if remove := managed - wanted:
        args += ["--remove-label", ",".join(sorted(remove))]
    if len(args) > 5:
        gh(*args)


def create_labels() -> None:
    for status, (name, color) in STATUS.items():
        gh(
            "label",
            "create",
            PREFIX + status,
            "--repo",
            REPO,
            "--color",
            color,
            "--description",
            name,
            "--force",
        )
    gh(
        "label",
        "create",
        DEPENDENCY_LABEL,
        "--repo",
        REPO,
        "--color",
        "d93f0b",
        "--description",
        "Waiting on task dependencies",
        "--force",
    )
    gh(
        "label",
        "create",
        "ezcli-task",
        "--repo",
        REPO,
        "--color",
        "5319e7",
        "--description",
        "Tracked implementation task",
        "--force",
    )


def outstanding(
    issue: dict[str, Any], by_number: dict[int, dict[str, Any]]
) -> list[int]:
    pending = []
    for number in dependencies(issue):
        dep = by_number.get(number)
        if dep is None:
            dep = data("api", f"repos/{REPO}/issues/{number}")
        if not completed(dep):
            pending.append(number)
    return pending


def refresh(issues: list[dict[str, Any]]) -> None:
    by_number = {issue["number"]: issue for issue in issues}
    for issue in issues:
        if completed(issue):
            edit_status(issue, "done")
        elif issue["state"] == "open":
            status = current(issue)
            dep_only = DEPENDENCY_LABEL in labels(issue)
            if (status == "todo" or dep_only) and outstanding(issue, by_number):
                edit_status(issue, "blocked", dependency=True)
            elif dep_only or PREFIX + "done" in labels(issue):
                edit_status(issue, "todo")


def project_number(number: int | None, *, create: bool) -> int:
    if number is not None:
        return number
    projects = data(
        "project", "list", "--owner", OWNER, "--limit", "200", "--format", "json"
    )["projects"]
    matches = [p for p in projects if p["title"] == TITLE and not p.get("closed")]
    if len(matches) > 1:
        raise SystemExit("Multiple matching Projects; supply --project NUMBER.")
    if matches:
        return int(matches[0]["number"])
    if not create:
        raise SystemExit("Project not found. Run setup-project first.")
    project = data(
        "project", "create", "--owner", OWNER, "--title", TITLE, "--format", "json"
    )
    return int(project["number"])


def sync_project(issues: list[dict[str, Any]], number: int, *, setup: bool) -> None:
    owner = ["--owner", OWNER]
    project = data("project", "view", str(number), *owner, "--format", "json")
    if setup:
        gh("project", "link", str(number), *owner, "--repo", REPO)
    fields = data(
        "project",
        "field-list",
        str(number),
        *owner,
        "--limit",
        "100",
        "--format",
        "json",
    )["fields"]
    field_map = {field["name"]: field for field in fields}
    for name, kind, extra in (
        (
            "Task status",
            "SINGLE_SELECT",
            ["--single-select-options", ",".join(x[0] for x in STATUS.values())],
        ),
        ("Deadline", "DATE", []),
    ):
        if name not in field_map:
            if not setup:
                raise SystemExit(f"Missing project field {name}; run setup-project.")
            data(
                "project",
                "field-create",
                str(number),
                *owner,
                "--name",
                name,
                "--data-type",
                kind,
                *extra,
                "--format",
                "json",
            )
    fields = data(
        "project",
        "field-list",
        str(number),
        *owner,
        "--limit",
        "100",
        "--format",
        "json",
    )["fields"]
    field_map = {field["name"]: field for field in fields}
    status_field = field_map["Task status"]
    options = {option["name"]: option["id"] for option in status_field["options"]}
    if any(value[0] not in options for value in STATUS.values()):
        raise SystemExit("Task status field lacks required options.")
    items = data(
        "project",
        "item-list",
        str(number),
        *owner,
        "--limit",
        "500",
        "--format",
        "json",
    )["items"]
    item_map = {(item.get("content") or {}).get("url"): item for item in items}
    for issue in issues:
        url = issue["html_url"]
        item = item_map.get(url)
        if item is None:
            item = data(
                "project",
                "item-add",
                str(number),
                *owner,
                "--url",
                url,
                "--format",
                "json",
            )
        common = [
            "project",
            "item-edit",
            "--id",
            item["id"],
            "--project-id",
            project["id"],
        ]
        status = current(issue)
        gh(
            *common,
            "--field-id",
            status_field["id"],
            "--single-select-option-id",
            options[STATUS[status][0]],
        )
        match = re.search(
            r"(?m)^- Deadline: (\d{2})/(\d{2})/(\d{4})", issue.get("body") or ""
        )
        if match:
            day, month, year = map(int, match.groups())
            deadline = date(year, month, day).isoformat()
            gh(*common, "--field-id", field_map["Deadline"]["id"], "--date", deadline)
        print(f"#{issue['number']} {status}")
    print(project.get("url", f"https://github.com/users/{OWNER}/projects/{number}"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("refresh")
    commands.add_parser("labels")
    change = commands.add_parser("status")
    change.add_argument("issue", type=int)
    change.add_argument("status", choices=list(STATUS))
    for name in ("setup-project", "sync-project"):
        p = commands.add_parser(name)
        p.add_argument("--project", type=int)
    args = parser.parse_args()
    if args.command == "labels":
        create_labels()
        return
    issues = all_tasks()
    if args.command == "list":
        for issue in sorted(issues, key=lambda row: row["number"]):
            owner = ",".join(a["login"] for a in issue["assignees"]) or "-"
            print(
                f"#{issue['number']:<4} {current(issue):<12} "
                f"{owner:<26} {issue['title']}"
            )
        print(dict(Counter(current(issue) for issue in issues)))
    elif args.command == "refresh":
        refresh(issues)
    elif args.command == "status":
        by_number = {issue["number"]: issue for issue in issues}
        issue = by_number.get(args.issue)
        if issue is None:
            raise SystemExit("Not a tracked EZcli Issue.")
        if args.status == "done" and not completed(issue):
            raise SystemExit("Done requires completed closure after integration.")
        if args.status != "done" and issue["state"] != "open":
            raise SystemExit("Cannot change an already closed Issue to active status.")
        if args.status in ("todo", "in-progress", "in-review") and outstanding(
            issue, by_number
        ):
            raise SystemExit("Unfinished dependencies. Review them before working.")
        # User-created labels may not yet exist in a new installation.
        gh(
            "label",
            "create",
            PREFIX + args.status,
            "--repo",
            REPO,
            "--color",
            STATUS[args.status][1],
            "--description",
            STATUS[args.status][0],
            "--force",
        )
        edit_status(issue, args.status)
    elif args.command in ("setup-project", "sync-project"):
        setup = args.command == "setup-project"
        if setup:
            create_labels()
            refresh(issues)
            issues = all_tasks()
        sync_project(issues, project_number(args.project, create=setup), setup=setup)


if __name__ == "__main__":
    main()
