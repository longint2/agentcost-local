"""Price data only. Never send log paths, model names or user settings."""

import json
import math
import os
import re
import sys
import tempfile
import time
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".agentcost-cache"
SOURCES = {
    "models": "https://models.dev/api.json",
    "github": "https://docs.github.com/api/article/body?pathname=/en/copilot/get-started/plans",
    "kiro": "https://kiro.dev/pricing/",
    "personal": "https://ai.geekindata.com/data/plans.json",
    "teams": "https://ai.geekindata.com/data/team-plans.json",
}
# Bare IDs are resolved only for a matching first-party provider. Other tools
# can use provider/model for exact routing, including custom rate overrides.
OWNERS = {
    "openai": ("gpt-", "o1", "o3", "o4", "codex-"),
    "anthropic": ("claude-",),
    "google": ("gemini-",),
    "deepseek": ("deepseek-",),
    "mistral": ("mistral-", "codestral-", "devstral-", "ministral-"),
    "xai": ("grok-",),
    "moonshotai": ("kimi-",),
    "zai": ("glm-",),
    "alibaba": ("qwen",),
    "minimax": ("minimax-",),
    "cohere": ("command-",),
}


def amount(value):
    return type(value) in (int, float) and 0 <= value <= 1000000 and math.isfinite(value)


def rates(cost):
    if not isinstance(cost, dict):
        return None
    base = cost.get("input")
    result = [
        base,
        cost.get("cache_read", base),
        cost.get("cache_write", base),
        cost.get("output"),
    ]
    if all(amount(v) for v in result):
        return result


def models(source, bundled=False):
    result = {}
    for vendor, provider in source.items():
        if bundled and vendor not in OWNERS:
            continue
        for name, model in provider.get("models", {}).items():
            key = vendor + "/" + name
            if not re.fullmatch(r"[a-zA-Z0-9_+:./@-]{1,180}", key):
                continue
            cost = model.get("cost")
            quote = rates(cost)
            if not quote:
                continue
            # Only explicit thresholds, never infer from a generic over-200k label.
            tiers = []
            for level in cost.get("tiers", []):
                rule = level.get("tier", {})
                size = rule.get("size")
                if (
                    rule.get("type") == "context"
                    and type(size) is int
                    and size > 0
                    and rates(level)
                ):
                    tiers.append([size, rates(level)])
            result[key] = [quote, sorted(tiers)]
    if not all(x in result for x in ("openai/gpt-6.3-astra", "anthropic/claude-opus-4-6")):
        raise ValueError("Incomplete model catalog")
    return {"date": datetime.now(timezone.utc).date().isoformat(), "items": result}


def plans(source):
    stamp = date.fromisoformat(source["lastChecked"])
    if source["currency"] != "USD" or stamp > datetime.now(timezone.utc).date():
        raise ValueError("Unexpected plan currency or date")
    result = {}
    for p in source["plans"]:
        key = p["id"]
        name = p["vendorName"] + " " + p["plan"]
        monthly, annual = p.get("monthlyUSD"), p.get("annualTotalUSD")
        if annual is None and amount(p.get("annualMonthlyUSD")):
            annual = round(12 * p["annualMonthlyUSD"], 2)
        if (
            key in result
            or not re.fullmatch(r"[a-z0-9-]{1,80}", key)
            or not name.isprintable()
            or len(name) > 120
            or any(v is not None and not amount(v) for v in (annual, monthly))
        ):
            raise ValueError("Invalid plan")
        result[key] = [name, monthly, annual]
    if not result:
        raise ValueError("No plans")
    return {"date": stamp.isoformat(), "items": result}


class _PriceText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tokens = []

    def handle_data(self, data):
        if 0 < len(data.strip()) < 100:
            self.tokens.append(data.strip())


def developer_plans(key, page):
    """Accept only labeled monthly prices. A changed layout keeps the last snapshot."""
    result = {}
    if key == "github":
        for name in ("Free", "Student", "Pro", "Pro+", "Max", "Business", "Enterprise"):
            pattern = (
                r"^\|\s*Copilot "
                + re.escape(name)
                + r"\s*\|\s*(Free|\$[0-9]+(?:\.\d{1,2})? USD per (?:granted seat per )?month)(?=[. |<])"
            )
            hits = re.findall(pattern, page, re.MULTILINE)
            if len(hits) != 1:
                raise ValueError("GitHub pricing format changed")
            price = 0 if hits[0] == "Free" else float(hits[0].split()[0][1:])
            result["github-" + name] = ["GitHub Copilot " + name, price, None]
    elif key == "kiro":
        parser = _PriceText()
        parser.feed(page)
        fields = parser.tokens
        for name in ("Free", "Pro", "Pro+", "Pro Max", "Power", "Team pool"):
            label = (
                "Credit pooling for teams of 2 or more"
                if name == "Team pool"
                else "KIRO " + name.upper()
            )
            if fields.count(label) != 1:
                raise ValueError("Kiro pricing format changed")
            i = fields.index(label)
            if (
                i + 2 >= len(fields)
                or not re.fullmatch(r"\$[0-9]+(?:\.\d{1,2})?", fields[i + 1])
                or fields[i + 2] not in ("per user / month", "per month", "per seat / month")
            ):
                raise ValueError("Missing Kiro monthly price")
            result["kiro-" + name] = ["Kiro " + name, float(fields[i + 1][1:]), None]
    if not result or not all(amount(item[1]) for item in result.values()):
        raise ValueError("Invalid developer pricing")
    return {"date": datetime.now(timezone.utc).date().isoformat(), "items": result}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Unexpected redirect")


def fetch(name):
    limit = 32 * 1024 * 1024 if name == "models" else 1024 * 1024
    request = Request(
        SOURCES[name],
        headers={"User-Agent": "AgentCost-Local/1.0 (https://github.com/longint2/agentcost-local)"},
    )
    with build_opener(NoRedirect).open(request, timeout=12) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Oversized price source")
    return raw.decode("utf-8") if name in ("github", "kiro") else json.loads(raw)


def store(path, content):
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def refresh(action=None):
    flag = CACHE / "enabled"
    if action == "off":
        flag.unlink(missing_ok=True)
        return
    if action == "on":
        store(flag, "automatic daily price checks\n")
    if not action and not flag.is_file():
        return
    for key in SOURCES:
        path = CACHE / (key + ".json")
        if not action and path.exists() and 0 <= time.time() - path.stat().st_mtime < 86400:
            continue
        try:
            raw = fetch(key)
            if key in ("github", "kiro"):
                parsed = developer_plans(key, raw)
            else:
                parsed = models(raw) if key == "models" else plans(raw)
            previous = read_part(key)
            if (
                parsed["date"] < previous["date"]
                or len(parsed["items"]) < len(previous["items"]) * 0.8
            ):
                raise ValueError("Older or partial catalog")
            store(path, json.dumps(parsed, allow_nan=False))
            if action:
                print(f"{key}: {len(parsed['items'])} entries, {parsed['date']}")
        except (
            OSError,
            HTTPException,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OverflowError,
            RecursionError,
        ) as exc:
            print(
                f"{key}: update failed ({type(exc).__name__}), using offline data.",
                file=sys.stderr,
            )


def read_part(key):
    bundled = json.loads((ROOT / (key + ".json")).read_text(encoding="utf-8"))
    try:
        cached = json.loads((CACHE / (key + ".json")).read_text(encoding="utf-8"))
        if (
            isinstance(cached["items"], dict)
            and cached["items"]
            and cached["date"] >= bundled["date"]
        ):
            return cached
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        pass
    return bundled


def catalog(bundled=False):
    parts = {
        k: json.loads((ROOT / (k + ".json")).read_text(encoding="utf-8"))
        if bundled
        else read_part(k)
        for k in SOURCES
    }
    choices = {
        k: v
        for group in ("personal", "teams", "github", "kiro")
        for k, v in parts[group]["items"].items()
    }
    info = {
        "plans": choices,
        "dates": {k: v["date"] for k, v in parts.items()},
        "auto": not bundled and (CACHE / "enabled").is_file(),
    }
    db = parts["models"]["items"]
    for key, entry in list(db.items()):
        provider, name = key.split("/", 1)
        if "/" not in name and name.lower().startswith(OWNERS.get(provider, ())):
            db[name] = entry
    return db, info


def priced_records(records, db, prices, overrides):
    """Choose a tier per observed request before grouping. Local rates win."""
    for day, tool, project, model, counts in records:
        label = model
        base = model
        if tool == "Antigravity" and model not in db and model not in overrides:
            # Use the catalog's base model only for recognized effort suffixes.
            base = re.sub(r"-(?:tiered-)?(?:low|medium|high|xhigh)$", "", model)
        if base in db:
            rate, tiers = db[base]
            for limit, higher in tiers:
                if sum(counts[:3]) > limit and (
                    model not in overrides or f"{model} [>{limit}]" in overrides
                ):
                    label = f"{model} [>{limit}]"
                    rate = higher
            prices.setdefault(label, dict(zip(("input", "read", "write", "output"), rate)))
        yield day, tool, project, label, counts


def preferences(path):
    # A portable settings file contains no session data or one-off charges.
    doc = json.loads(path.read_text(encoding="utf-8"))
    fields = {"tool", "plan", "billing", "fee", "seats", "renew", "fx"}
    if not isinstance(doc, dict) or set(doc) != fields:
        raise ValueError("Invalid subscription settings")
    if not all(isinstance(doc[k], str) and len(doc[k]) <= 100 for k in fields):
        raise ValueError("Invalid subscription field")
    if (
        doc["billing"] not in ("month", "year")
        or not re.fullmatch(r"[1-9]|[12][0-9]|3[01]", doc["renew"])
        or not re.fullmatch(r"[1-9][0-9]{0,4}|100000", doc["seats"])
        or (doc["fee"] and not re.fullmatch(r"[0-9]+(?:[.][0-9]{1,2})?", doc["fee"]))
        or (doc["fx"] and not re.fullmatch(r"[0-9]+(?:[.][0-9]{1,6})?", doc["fx"]))
    ):
        raise ValueError("Invalid subscription amounts or cycle")
    return doc
