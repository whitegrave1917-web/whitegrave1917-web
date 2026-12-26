#!/usr/bin/env python3
"""Select and copy the appropriate original Milo animation.
Public GitHub API only; no AI calls, tokens, user details, or third-party services.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
STATES = ("overheat", "release", "zoomies", "sleeping", "hibernating", "sick", "content", "hungry", "grumpy")
UTC = dt.timezone.utc

def parse_time(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)

def select_state(events, now, *, profile_repo="", offset=480, hibernate_until=None, failed_ci=False, issue_count=0):
    """Pure rule engine, with profile-repo bot activity excluded."""
    useful = []
    for event in events:
        if event.get("public") is not True:
            continue
        if event.get("repo", {}).get("name", "").lower() == profile_repo.lower():
            continue
        if event.get("actor", {}).get("login", "").endswith("[bot]"):
            continue
        try:
            t = parse_time(event["created_at"])
        except (KeyError, ValueError, TypeError):
            continue
        if t <= now:
            useful.append((event, now-t))
    hours = lambda n: dt.timedelta(hours=n)
    if failed_ci:
        return "overheat"
    if any(e.get("type") == "ReleaseEvent" and e.get("payload", {}).get("action") in ("published","released","created") and age <= hours(24) for e, age in useful):
        return "release"
    pushes = [age for e, age in useful if e.get("type") == "PushEvent"]
    recent_pushes = sum(age <= hours(24) for age in pushes)
    merged = any(e.get("type") == "PullRequestEvent" and e.get("payload", {}).get("action") == "closed"
                 and e.get("payload", {}).get("pull_request", {}).get("merged") is True and age <= hours(24)
                 for e, age in useful)
    if merged or recent_pushes >= 3:
        return "zoomies"
    last = min(pushes, default=dt.timedelta.max)
    local = now.astimezone(dt.timezone(dt.timedelta(minutes=offset)))
    if hibernate_until and local.date() <= dt.date.fromisoformat(hibernate_until):
        return "hibernating"
    if 0 <= local.hour < 6 and last > hours(6):
        return "sleeping"
    if issue_count >= 10:
        return "sick"
    if last <= hours(24):
        return "content"
    if last <= hours(96):
        return "hungry"
    return "grumpy"

def get_public(path):
    url = "https://api.github.com" + path
    req = urllib.request.Request(url, headers={"Accept":"application/vnd.github+json", "User-Agent":"Milo-profile-pet", "X-GitHub-Api-Version":"2022-11-28"})
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.load(response)

def read_public_signals(config):
    failed = False
    issues = 0
    for name in config.get("watched_public_repos", []):
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",name):
            continue
        # Public repository metadata only, no authentication.
        repo = get_public("/repos/" + urllib.parse.quote(name, safe="/"))
        if repo.get("private") is not False:
            continue
        issues += int(repo.get("open_issues_count",0))
        try:
            runs = get_public("/repos/" + urllib.parse.quote(name, safe="/") + "/actions/runs?status=completed&per_page=1")
            latest = runs.get("workflow_runs", [])
            if latest:
                run=latest[0]
                recent=dt.datetime.now(UTC)-parse_time(run["updated_at"]) <= dt.timedelta(hours=24)
                failed |= recent and run.get("conclusion") in ("failure","timed_out","action_required")
        except (urllib.error.HTTPError, KeyError, ValueError):
            # Public Actions metadata may be disabled; the other signals still work.
            pass
    return failed, issues

def install(state, root=ROOT):
    source = root / "assets" / "states" / (state+".gif")
    destination = root / "assets" / "milo.gif"
    if not source.is_file():
        raise FileNotFoundError(source)
    if destination.exists() and destination.read_bytes()==source.read_bytes():
        print("Milo remains "+state)
        return False
    shutil.copyfile(source, destination)
    print("Milo is "+state)
    return True

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--state", choices=["auto",*STATES],default="auto")
    ap.add_argument("--user",default=os.environ.get("GITHUB_REPOSITORY_OWNER",""))
    ap.add_argument("--profile-repo",default=os.environ.get("GITHUB_REPOSITORY",""))
    args=ap.parse_args()
    if args.state!="auto":
        install(args.state)
        return
    if not re.fullmatch(r"[A-Za-z0-9-]+",args.user):
        ap.error("automatic mode requires a GitHub username")
    cfg=json.loads((ROOT/"milo-config.json").read_text(encoding="utf-8"))
    try:
        events=get_public("/users/"+urllib.parse.quote(args.user,safe="")+"/events/public?per_page=100")
        if not isinstance(events,list):raise ValueError("unexpected public event response")
        failed,issues=read_public_signals(cfg)
        state=select_state(events,dt.datetime.now(UTC),profile_repo=args.profile_repo or f"{args.user}/{args.user}",
                           offset=int(cfg.get("timezone_offset_minutes",480)),hibernate_until=cfg.get("hibernate_until"),
                           failed_ci=failed,issue_count=issues)
    except (urllib.error.URLError,TimeoutError,ValueError,TypeError,KeyError) as exc:
        # On API failure preserve the last successfully rendered state.
        print("Public activity temporarily unavailable; keeping current Milo.",file=sys.stderr)
        return
    install(state)

if __name__=="__main__":
    main()
