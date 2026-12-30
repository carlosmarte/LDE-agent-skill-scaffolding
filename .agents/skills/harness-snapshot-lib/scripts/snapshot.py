#!/usr/bin/env python3
"""Validate, compare and accept harness snapshots. Contains no vendor facts."""
import argparse
import datetime
import functools
import html
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

TEMPLATE = (Path(__file__).resolve().parents[2]
            / "harness-snapshot" / "assets" / "snapshot.template.json")
STATUSES = {"supported", "deprecated", "unsupported", "not_found"}
SCOPES = {"project", "user", "managed", "plugin"}
# Hosts shared by many owners: the owner is part of what makes a page official.
SHARED_HOSTS = {"github.com", "raw.githubusercontent.com", "gitlab.com"}
MAX_PAGE_BYTES = 8_000_000

# How to match entries between two versions of a list of objects.
LIST_KEYS = {
    "locations": ("scope", "path", "surface"),
    "formats": ("file", "part"),
    "fields": ("path",),
    "project": ("path",),
    "user": ("path",),
    "managed": ("path",),
    "local_checks": ("command",),
}
PROSE = {"summary", "invocation", "precedence", "notes", "purpose", "description", "example"}
ATOMIC = {"default", "example"}  # vendor data: compare whole, never key by key
EVIDENCE = {"sources", "docs_root", "local_versions"}
GROUPS = [
    ("breaking", "Breaking"),
    ("fact", "Changed facts"),
    ("prose", "Reworded text (check whether the meaning changed)"),
    ("evidence", "Sources and local versions"),
]


class InputError(Exception):
    pass


def load(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not isinstance(data, dict):
        raise InputError(f"{path} is not a JSON object")
    return data


def write_atomic(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def dump(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def show(value):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = " ".join(text.split())
    fence = "``" if "`" in text else "`"
    pad = " " if "`" in text else ""
    return f"{fence}{pad}{text}{pad}{fence}"


# --- Profile ---------------------------------------------------------------

def origin(url):
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host in SHARED_HOSTS:
        owner = parts.path.strip("/").split("/")[0].lower()
        return f"{host}/{owner}"
    return host


def cited_urls(snap):
    """All source URLs, in order, without duplicates."""
    urls = [snap["docs_root"]]
    for faculty in snap["faculties"].values():
        urls += faculty["sources"]
    urls += snap["vendor"].get("doc_urls", [])
    urls += [c["source"] for c in snap["vendor"].get("local_checks", [])]
    return list(dict.fromkeys(urls))


def all_formats(snap):
    """Every recorded format, as (where, format)."""
    for name, faculty in snap["faculties"].items():
        for i, fmt in enumerate(faculty["formats"]):
            yield f"faculties.{name}.formats[{i}]", fmt
    for i, fmt in enumerate(snap["vendor"].get("formats", [])):
        yield f"vendor.formats[{i}]", fmt


def schema_urls(snap):
    urls = [fmt["schema_url"] for _, fmt in all_formats(snap) if fmt["schema_url"]]
    return list(dict.fromkeys(urls))


def skill_fields(snap):
    """SKILL.md frontmatter fields documented for project skills."""
    return sorted({field["path"] for fmt in snap["faculties"]["skills"]["formats"]
                   if fmt["file"] == "SKILL.md" and "frontmatter" in (fmt["part"] or "")
                   and "in a plugin" not in fmt["part"] for field in fmt["fields"]})


def build_profile(snap):
    """Everything vendor-specific in a generated skill, derived from a snapshot."""
    return {
        "derived_from_snapshot": snap["captured_on"],
        "id": snap["id"],
        "vendor_name": snap["vendor_name"],
        "product": snap["product"],
        "surfaces": snap["surfaces"],
        "docs_root": snap["docs_root"],
        "doc_urls": cited_urls(snap),
        "schema_urls": schema_urls(snap),
        "official_origins": sorted({origin(u) for u in cited_urls(snap)}),
        "scaffolding": {scope: [entry["path"] for entry in entries]
                        for scope, entries in snap["scaffolding"].items()},
        "faculties": {
            name: {
                "status": f["status"],
                "vendor_term": f["vendor_term"],
                "locations": f["locations"],
                "doc_urls": f["sources"],
            } for name, f in snap["faculties"].items()
        },
        "skill_fields": skill_fields(snap),
        "local_checks": snap["vendor"].get("local_checks", []),
    }


# --- Validation ------------------------------------------------------------

class Findings:
    def __init__(self):
        self.items = []

    def add(self, level, where, message):
        self.items.append((level, where, message))

    def count(self, level):
        return sum(1 for item in self.items if item[0] == level)

    def print(self):
        for level in ("error", "review", "warning"):
            for found, where, message in self.items:
                if found == level:
                    print(f"{level}: {where}: {message}")
        print(self.summary())

    def summary(self):
        return ", ".join(f"{self.count(level)} {level}(s)"
                         for level in ("error", "review", "warning"))


def leaves(value, where=""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from leaves(item, f"{where}.{key}" if where else key)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from leaves(item, f"{where}[{index}]")
    else:
        yield where, value


def check_keys(found, where, value, expected):
    if not isinstance(value, dict):
        found.add("error", where, "must be an object")
        return False
    for key in expected - value.keys():
        found.add("error", where, f"missing key {key!r}")
    for key in value.keys() - expected:
        found.add("error", where, f"unknown key {key!r}; vendor data goes under 'vendor'")
    return expected <= value.keys()


def check_strings(found, where, value):
    if isinstance(value, list) and all(isinstance(v, str) and v for v in value):
        return True
    found.add("error", where, "must be a list of non-empty strings")
    return False


def check_url(found, where, url):
    if not isinstance(url, str) or urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        found.add("error", where, f"not an https URL: {url!r}")


def check_path(found, where, scope, path):
    if not isinstance(path, str) or not path:
        found.add("error", where, "path must be a non-empty string")
    elif scope == "user" and not path.startswith("~/"):
        found.add("error", where, f"user path must start with ~/: {path}")
    elif scope == "project" and re.match(r"[/~]|[A-Za-z]:\\", path):
        found.add("error", where, f"project path must be relative to the project root: {path}")


def check_unique(found, where, items, keys):
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        ident = tuple(json.dumps(item.get(key)) for key in keys)
        if ident in seen:
            found.add("error", where, f"duplicate entry {' '.join(ident)}")
        seen.add(ident)


def check_entries(found, where, items, expected, keys):
    """Check a list of objects. Return the entries that are safe to read."""
    if not isinstance(items, list):
        found.add("error", where, "must be a list")
        return []
    good = [(i, item) for i, item in enumerate(items)
            if check_keys(found, f"{where}[{i}]", item, expected)]
    check_unique(found, where, items, keys)
    return good


def check_shape(found, snap):
    template = load(TEMPLATE)
    if not check_keys(found, "snapshot", snap, set(template)):
        return
    if snap["schema_version"] != template["schema_version"]:
        found.add("error", "schema_version", f"must be {template['schema_version']}")
    placeholders = {v for _, v in leaves(template) if isinstance(v, str) and v.startswith("<")}
    for where, value in leaves(snap):
        if isinstance(value, str) and value in placeholders:
            found.add("error", where, f"template placeholder left in: {value}")
    if not isinstance(snap["id"], str) or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", snap["id"]):
        found.add("error", "id", "must be lowercase letters, numbers and single hyphens")
    for key in ("vendor_name", "product"):
        if not isinstance(snap[key], str) or not snap[key].strip():
            found.add("error", key, "must be a non-empty string")
    check_strings(found, "surfaces", snap["surfaces"])
    check_strings(found, "other_features", snap["other_features"])
    if not isinstance(snap["local_versions"], dict):
        found.add("error", "local_versions", "must be an object")
    check_url(found, "docs_root", snap["docs_root"])
    try:
        if datetime.date.fromisoformat(snap["captured_on"]) > datetime.date.today():
            found.add("error", "captured_on", "is in the future")
    except (TypeError, ValueError):
        found.add("error", "captured_on", "must be a date in YYYY-MM-DD form")

    if check_keys(found, "scaffolding", snap["scaffolding"], set(template["scaffolding"])):
        for scope, entries in snap["scaffolding"].items():
            where = f"scaffolding.{scope}"
            for i, entry in check_entries(found, where, entries, {"path", "purpose"}, ("path",)):
                check_path(found, f"{where}[{i}]", scope, entry["path"])

    shape = template["faculties"]["instructions"]
    if check_keys(found, "faculties", snap["faculties"], set(template["faculties"])):
        for name, faculty in snap["faculties"].items():
            check_faculty(found, f"faculties.{name}", faculty, shape)

    vendor = snap["vendor"]
    if not isinstance(vendor, dict):
        found.add("error", "vendor", "must be an object")
        return
    if check_strings(found, "vendor.doc_urls", vendor.get("doc_urls", [])):
        for url in vendor.get("doc_urls", []):
            check_url(found, "vendor.doc_urls", url)
    check_formats(found, "vendor.formats", vendor.get("formats", []),
                  template["faculties"]["instructions"]["formats"][0])
    where = "vendor.local_checks"
    for i, check in check_entries(found, where, vendor.get("local_checks", []),
                                  {"command", "purpose", "source"}, ("command",)):
        check_url(found, f"{where}[{i}].source", check["source"])


def check_formats(found, where, formats, shape):
    for i, fmt in check_entries(found, where, formats, set(shape), LIST_KEYS["formats"]):
        spot = f"{where}[{i}]"
        if fmt["part"] is not None and not (isinstance(fmt["part"], str) and fmt["part"]):
            found.add("error", f"{spot}.part", "must be null or a non-empty string")
        if fmt["schema_url"] is not None:
            check_url(found, f"{spot}.schema_url", fmt["schema_url"])
        fields = check_entries(found, f"{spot}.fields", fmt["fields"],
                               set(shape["fields"][0]), LIST_KEYS["fields"])
        for j, field in fields:
            for key, kinds, rule in (("path", str, "a string"),
                                     ("type", (str, type(None)), "a string or null"),
                                     ("required", (bool, type(None)), "true, false or null"),
                                     ("values", list, "a list"),
                                     ("description", (str, type(None)), "a string or null")):
                if not isinstance(field[key], kinds) or (key == "path" and not field[key]):
                    found.add("error", f"{spot}.fields[{j}].{key}", f"must be {rule}")
        if not fields:
            found.add("warning", spot, "no fields recorded")
        untyped = [str(field["path"]) for _, field in fields if field["type"] is None]
        if untyped:
            found.add("warning", spot, f"fields without a type: {', '.join(untyped)}")


def check_faculty(found, where, faculty, shape):
    if not check_keys(found, where, faculty, set(shape)):
        return
    status = faculty["status"]
    if status not in STATUSES:
        found.add("error", f"{where}.status", f"must be one of {sorted(STATUSES)}")
    locations = check_entries(found, f"{where}.locations", faculty["locations"],
                              set(shape["locations"][0]), LIST_KEYS["locations"])
    for i, location in locations:
        spot = f"{where}.locations[{i}]"
        if location["scope"] not in SCOPES:
            found.add("error", spot, f"scope must be one of {sorted(SCOPES)}")
        check_path(found, spot, location["scope"], location["path"])
    check_formats(found, f"{where}.formats", faculty["formats"], shape["formats"][0])
    if status == "supported" and not faculty["formats"]:
        found.add("warning", f"{where}.formats", "supported, but no file format is recorded")
    check_strings(found, f"{where}.notes", faculty["notes"])
    if check_strings(found, f"{where}.sources", faculty["sources"]):
        for url in faculty["sources"]:
            check_url(found, f"{where}.sources", url)
        if status != "not_found" and not faculty["sources"]:
            found.add("error", f"{where}.sources", f"status {status!r} needs an official URL")
    if status == "deprecated" and not faculty["notes"]:
        found.add("error", f"{where}.notes", "name the replacement for a deprecated faculty")
    if status == "supported" and not faculty["locations"]:
        found.add("warning", f"{where}.locations", "supported, but no location is recorded")
    if status in ("unsupported", "not_found") and faculty["locations"]:
        found.add("warning", f"{where}.locations", f"status is {status!r}, but locations are recorded")


def check_against(found, snap, current):
    """Flag what a run may have missed, as opposed to what the vendor removed."""
    if snap["id"] != current["id"]:
        found.add("error", "id", f"{snap['id']!r} is not the current snapshot's {current['id']!r}")
    if snap["captured_on"] < current["captured_on"]:
        found.add("error", "captured_on", "is older than the current snapshot")
    for change in compare(current, snap):
        if change["group"] == "breaking":
            found.add("review", change["where"], describe(change))


def check_profile(found, snap, profile):
    if snap["id"] != profile["id"]:
        found.add("error", "id", f"{snap['id']!r} is not the profile's {profile['id']!r}")
    for url in cited_urls(snap):
        if origin(url) not in profile["official_origins"]:
            found.add("review", "sources", f"new origin {origin(url)}; confirm it is official: {url}")
    for url in profile["doc_urls"]:
        if url not in cited_urls(snap):
            found.add("warning", "sources", f"known page no longer cited: {url}")


def fetch(url, accept="text/markdown, text/html;q=0.9, */*;q=0.5"):
    """Return (searchable text, final URL, HTTP status or None, problem or None)."""
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; harness-snapshot)",
        "Accept": accept,
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read(MAX_PAGE_BYTES).decode("utf-8", "replace")
            final = response.geturl()
            markdown = response.headers.get_content_type() == "text/markdown"
    except urllib.error.HTTPError as exc:
        return "", url, exc.code, f"HTTP {exc.code}"
    except Exception as exc:  # network, TLS and URL failures of any kind
        return "", url, None, str(exc) or type(exc).__name__
    # Highlighters split one path over several tags, so join the text around them.
    # JSON-escaped page data is unescaped for the same reason.
    joined = re.sub(r"<[^<>]*>", "", body)
    text = html.unescape(body + "\n" + joined).replace("\\/", "/")
    if markdown and "text/markdown" in accept and not urlsplit(url).path.endswith((".md", ".txt")):
        # The Markdown copy of a page can lag behind the HTML one, so read both.
        text += "\n" + fetch(url, "text/html")[0]
    return text, final, 200, None


def fetch_schema(url):
    """Return (fields of a published JSON Schema, HTTP status or None, problem or None)."""
    base, _, pointer = url.partition("#")
    root, status, problem = fetch_json(base)
    if problem:
        return [], status, problem
    try:
        return schema_fields(root, pointer), status, None
    except (KeyError, TypeError, AttributeError) as exc:
        return [], status, f"not a usable JSON Schema ({type(exc).__name__})"


@functools.lru_cache(maxsize=None)
def fetch_json(base):
    """Return (document, HTTP status or None, problem or None). One request per document."""
    request = urllib.request.Request(base, headers={
        "User-Agent": "Mozilla/5.0 (compatible; harness-snapshot)", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read(MAX_PAGE_BYTES)), 200, None
    except urllib.error.HTTPError as exc:
        return None, exc.code, f"HTTP {exc.code}"
    except ValueError:
        return None, 200, "not JSON"
    except Exception as exc:  # network and TLS failures of any kind
        return None, None, str(exc) or type(exc).__name__


def schema_fields(root, pointer=""):
    """List the properties of a JSON Schema in the snapshot's `fields` form."""
    def resolve(pointer):
        node = root
        for part in pointer.lstrip("#").strip("/").split("/"):
            if part:
                node = node[part.replace("~1", "/").replace("~0", "~")]
        return node

    def variants(node, refs):
        """Follow $ref, anyOf and oneOf. Return the alternatives as (schema, refs)."""
        if not isinstance(node, dict):
            return [({}, refs)]
        if str(node.get("$ref", "")).startswith("#"):
            ref = node["$ref"]
            if ref in refs:
                return [({}, refs)]  # recursive schema: stop here
            rest = {k: v for k, v in node.items() if k != "$ref"}
            target = resolve(ref)
            return variants({**(target if isinstance(target, dict) else {}), **rest}, refs | {ref})
        options = node.get("oneOf") or node.get("anyOf")
        if not options:
            return [(node, refs)]
        rest = {k: v for k, v in node.items() if k not in ("oneOf", "anyOf")}
        return [pair for option in options if isinstance(option, dict)
                for pair in variants({**rest, **option}, refs)]

    def type_name(node, refs):
        names = []
        for option, seen in variants(node, refs):
            kind = option.get("type")
            if kind is None and ("const" in option or option.get("enum")):
                value = option["const"] if "const" in option else option["enum"][0]
                kind = {bool: "boolean", str: "string", int: "integer", float: "number"}.get(type(value))
            if kind is None and "properties" in option:
                kind = "object"
            if kind == "array":
                kind = f"array of {type_name(option.get('items'), seen)}"
            names += kind if isinstance(kind, list) else [kind or "any"]
        return " or ".join(dict.fromkeys(names))

    out = []

    def walk(options, prefix):
        objects = [(o, r) for o, r in options if "properties" in o]
        for name in dict.fromkeys(n for o, _ in objects for n in o["properties"]):
            holders = [(o, r) for o, r in objects if name in o["properties"]]
            inner = [pair for o, r in holders for pair in variants(o["properties"][name], r)]
            values, text, default = [], None, None
            for option, _ in inner:
                items = [o for o, _ in variants(option.get("items"), frozenset())]
                for choice in [option, *items]:  # a list's values are those of its items
                    values += choice.get("enum", [choice["const"]] if "const" in choice else [])
                text = text or option.get("description")
                default = option["default"] if default is None and "default" in option else default
            kinds = [type_name(o["properties"][name], r) for o, r in holders]
            path = f"{prefix}.{name}" if prefix else name
            out.append({"path": path, "type": " or ".join(dict.fromkeys(kinds)),
                        "required": all(name in o.get("required", []) for o, _ in objects),
                        "default": default, "values": list(dict.fromkeys(values)),
                        "description": text})
            descend(inner, path)

    def descend(options, path):
        walk(options, path)
        for option, refs in options:
            if isinstance(option.get("items"), dict):
                descend(variants(option["items"], refs), f"{path}[]")
            if isinstance(option.get("additionalProperties"), dict):
                descend(variants(option["additionalProperties"], refs), f"{path}.<key>")

    descend(variants(resolve(pointer), frozenset()), "")
    return list({field["path"]: field for field in reversed(out)}.values())[::-1]


def field_names(path):
    """The literal names in a field path, without placeholders and list marks."""
    parts = re.sub(r"<[^<>]*>|\[\]", "", path).split(".")
    return [part for part in parts if part]


def path_pattern(path):
    """Match a documented path however the page spells its variable parts."""
    core = re.sub(r"^~/", "", path).rstrip("/")
    parts = re.split(r"<[^<>]*>|\{[^{}]*\}|\[[^\[\]]*\]|\*+", core)
    return re.compile(r"[^\s\"'`]*?".join(re.escape(part) for part in parts))


def check_online(found, snap, current):
    urls = cited_urls(snap)
    with ThreadPoolExecutor(max_workers=6) as pool:
        pages = dict(zip(urls, pool.map(fetch, urls)))
    official = {origin(url) for url in urls}
    for url, (_, final, status, problem) in pages.items():
        if status in (404, 410):
            found.add("error", "sources", f"{problem}: {url}")
        elif problem:
            found.add("review", "sources", f"could not open ({problem}): {url}")
        elif origin(final) not in official:
            found.add("review", "sources", f"{url} redirects to another origin: {final}")

    check_schemas(found, snap)

    known = set()
    if current:
        known = {loc["path"] for f in current["faculties"].values() for loc in f["locations"]}
        known |= {e["path"] for entries in current["scaffolding"].values() for e in entries}

    def check_paths(where, paths, sources):
        text = "\n".join(pages[url][0] for url in sources)
        if not text.strip():
            return  # already reported as unreachable
        for path in dict.fromkeys(paths):
            if not path_pattern(path).search(text):
                found.add("warning" if path in known else "review", where,
                          f"path is not written this way on the cited pages: {path}")

    for name, faculty in snap["faculties"].items():
        where, sources = f"faculties.{name}", faculty["sources"]
        check_paths(where, [loc["path"] for loc in faculty["locations"]], sources)
        text = "\n".join(pages[url][0] for url in sources)
        check_field_text(found, where, faculty["formats"], text)
    check_field_text(found, "vendor", snap["vendor"].get("formats", []),
                     "\n".join(pages[url][0] for url in snap["vendor"].get("doc_urls", [])))
    check_paths("scaffolding",
                [e["path"] for entries in snap["scaffolding"].values() for e in entries], urls)


def check_field_text(found, where, formats, text):
    """Formats with a published schema are checked against that instead."""
    if not text.strip():
        return  # already reported as unreachable
    for fmt in formats:
        if fmt["schema_url"]:
            continue
        words = {name for field in fmt["fields"] for name in field_names(field["path"])}
        words |= {v for field in fmt["fields"] for v in field["values"] if isinstance(v, str)}
        missing = sorted(word for word in words if word not in text)
        if missing:
            label = " ".join(filter(None, (fmt["file"], fmt["part"])))
            found.add("review", where, f"{label}: not on the cited pages: {', '.join(missing)}")


def check_schemas(found, snap):
    """Compare recorded fields with the schemas the vendor publishes."""
    recorded = {}
    for _, fmt in all_formats(snap):
        if fmt["schema_url"]:
            recorded.setdefault(fmt["schema_url"], {}).update({f["path"]: f for f in fmt["fields"]})
    failed = set()
    for url in recorded:
        fields, status, problem = fetch_schema(url)
        if problem:
            where = url if status == 200 else url.partition("#")[0]  # one finding per document
            if where not in failed:
                failed.add(where)
                found.add("error" if status in (200, 404, 410) else "review", "schema_url",
                          f"could not check ({problem}): {where}")
            continue
        published, ours = {f["path"]: f for f in fields}, recorded[url]
        extra = [path for path in ours if path not in published]
        if extra:
            found.add("review", "schema_url", f"not in {url}: {', '.join(extra)}")
        for key in ("type", "required", "default", "values"):
            wrong = [p for p in ours if p in published and ours[p][key] != published[p][key]]
            if wrong:
                found.add("review", "schema_url", f"{key} differs from {url}: {', '.join(wrong)}")
        # Depth is the author's choice, but a level that is recorded must be complete.
        levels = {re.sub(r"\.?[^.]*$", "", path) for path in ours} | {""}
        absent = [path for path in published
                  if path not in ours and re.sub(r"\.?[^.]*$", "", path) in levels]
        if absent:
            found.add("review", "schema_url", f"in {url} but not recorded: {', '.join(absent)}")


def validate(snap, current=None, profile=None, offline=False):
    found = Findings()
    check_shape(found, snap)
    if found.count("error"):
        return found  # the later checks rely on the shape
    if current:
        check_against(found, snap, current)
    if profile:
        check_profile(found, snap, profile)
    if not offline:
        check_online(found, snap, current)
    return found


# --- Comparison ------------------------------------------------------------

def same_format(old, new):
    return old.get("schema_version") == new.get("schema_version")


def compare(old, new):
    if not same_format(old, new):
        raise InputError("the snapshots use different schema versions and cannot be compared")
    changes = []

    def add(kind, trail, before, after):
        names = [re.sub(r"\[.*", "", part, flags=re.S) for part in trail]
        leaf = names[-1]
        if names[0] == "vendor" and names[1:2] != ["formats"]:
            group = "evidence" if leaf == "doc_urls" else "fact"
        elif leaf in PROSE:
            group = "prose"
        elif names[0] in EVIDENCE or leaf in EVIDENCE:
            group = "evidence"
        elif leaf == "status" and before == "supported":
            group = "breaking"
        elif kind == "removed" and leaf in {
                "locations", "formats", "fields", "values",
                "project", "user", "managed"}:
            group = "breaking"
        elif kind == "added" and leaf == "fields" and after["required"]:
            group = "breaking"
        elif leaf == "required" and after:
            group = "breaking"
        else:
            group = "fact"
        changes.append({"group": group, "kind": kind, "where": ".".join(trail),
                        "before": before, "after": after})

    def walk(a, b, trail):
        if a == b:
            return
        name = trail[-1] if trail else ""
        if name in ATOMIC:
            add("changed", trail, a, b)
        elif isinstance(a, dict) and isinstance(b, dict):
            for key in list(a) + [k for k in b if k not in a]:
                if not trail and key == "captured_on":
                    continue
                if key not in b:
                    add("removed", trail + [key], a[key], None)
                elif key not in a:
                    add("added", trail + [key], None, b[key])
                else:
                    walk(a[key], b[key], trail + [key])
        elif isinstance(a, list) and isinstance(b, list):
            keys = LIST_KEYS.get(name)
            if all(isinstance(v, str) for v in a + b):
                for value in a:
                    if value not in b:
                        add("removed", trail, value, None)
                for value in b:
                    if value not in a:
                        add("added", trail, None, value)
            elif keys and all(isinstance(v, dict) for v in a + b):
                def index(items):
                    return {tuple(json.dumps(i.get(k)) for k in keys): i for i in items}
                left, right = index(a), index(b)
                for ident, item in left.items():
                    if ident in right:
                        label = ":".join(str(item[k]) for k in keys if item.get(k))
                        walk(item, right[ident], trail[:-1] + [f"{name}[{label}]"])
                    else:
                        add("removed", trail, item, None)
                for ident, item in right.items():
                    if ident not in left:
                        add("added", trail, None, item)
            else:
                add("changed", trail, a, b)
        else:
            add("changed", trail, a, b)

    walk(old, new, [])
    return changes


def describe(change):
    if change["kind"] == "added":
        return f"added {show(change['after'])}"
    if change["kind"] == "removed":
        return f"removed {show(change['before'])}"
    return f"{show(change['before'])} → {show(change['after'])}"


def render(changes, level=2):
    if not changes:
        return "No differences.\n"
    out = []
    for group, title in GROUPS:
        rows = [c for c in changes if c["group"] == group]
        if rows:
            out.append(f"{'#' * level} {title}\n")
            out += [f"- {c['where']}: {describe(c)}" for c in rows]
            out.append("")
    return "\n".join(out)


# --- Log and accept --------------------------------------------------------

def append_log(current_path, snap, body):
    path = Path(current_path).parent / f"{snap['id']}.changelog.md"
    text = (path.read_text(encoding="utf-8") if path.exists()
            else f"# {snap['product']} harness changelog\n\nOldest first.\n")
    write_atomic(path, f"{text.rstrip()}\n\n## {snap['captured_on']}\n\n{body.rstrip()}\n")
    return path


def archive(current_path, current):
    folder = Path(current_path).parent / "history" / current["id"]
    target, number = folder / f"{current['captured_on']}.json", 2
    while target.exists():
        target = folder / f"{current['captured_on']}-{number}.json"
        number += 1
    write_atomic(target, Path(current_path).read_text(encoding="utf-8"))
    return target


def accept(args):
    candidate, target = Path(args.candidate), Path(args.current)
    if candidate.resolve() == target.resolve():
        raise InputError("CANDIDATE and CURRENT must be different files")
    snap = load(candidate)
    current = load(target) if target.exists() else None
    upgrade = current is not None and not same_format(current, snap)
    if current and not upgrade:
        broken = validate(current, offline=True)
        if broken.count("error"):
            broken.print()
            raise InputError(f"fix the current snapshot first: {target}")
    profile = load(args.profile) if args.profile else None
    found = validate(snap, None if upgrade else current, profile, args.offline)
    if upgrade and (current.get("id") != snap.get("id")):
        found.add("error", "id", "is not the current snapshot's")
    found.print()
    reason = " ".join((args.reason or "").split())
    if found.count("error") or (found.count("review") and not reason):
        print("Not accepted. Nothing was changed.")
        if not found.count("error"):
            print("Recheck each review item, then pass --reason saying how you checked.")
        return 1

    mode = "offline, cited pages not opened" if args.offline else "cited pages opened"
    lines = [f"Validation: {found.summary()} ({mode})."]
    if reason:
        lines.append(f"Review: {reason}")
    if current:
        old = archive(target, current)
        lines.append(f"Previous snapshot: `{old.relative_to(target.parent).as_posix()}`.")
        body = (f"Snapshot format changed from version {current.get('schema_version')} to "
                f"{snap['schema_version']}. Not compared." if upgrade
                else render(compare(current, snap), 3))
    else:
        body = "First snapshot. Nothing to compare."
    log = append_log(target, snap, "\n\n".join(lines + [body]))
    os.replace(candidate, target)
    if args.profile:
        write_atomic(args.profile, dump(build_profile(snap)))
    print(f"\n{body.rstrip()}\n\nAccepted: {target}\nLog: {log}")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("validate")
    cmd.add_argument("file")
    cmd.add_argument("--against", help="the current snapshot")
    cmd.add_argument("--profile")
    cmd.add_argument("--offline", action="store_true")
    cmd = commands.add_parser("show", help="print one part of a snapshot")
    cmd.add_argument("file")
    cmd.add_argument("part", help="dotted keys, such as faculties.hooks or vendor.formats")
    cmd = commands.add_parser("fields", help="print a JSON Schema's properties as snapshot fields")
    cmd.add_argument("schema_url", help="URL, with #/pointer to select a part")
    cmd = commands.add_parser("compare")
    cmd.add_argument("old")
    cmd.add_argument("new")
    cmd.add_argument("--json", action="store_true")
    cmd = commands.add_parser("accept")
    cmd.add_argument("candidate")
    cmd.add_argument("current")
    cmd.add_argument("--profile")
    cmd.add_argument("--reason", help="how the review items were checked")
    cmd.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "show":
            value = load(args.file)
            for key in args.part.split("."):
                if not isinstance(value, dict) or key not in value:
                    raise InputError(f"no such part: {args.part}")
                value = value[key]
            print(dump(value), end="")
            return 0
        if args.command == "fields":
            fields, _, problem = fetch_schema(args.schema_url)
            if problem:
                raise InputError(f"{problem}: {args.schema_url}")
            print(dump(fields), end="")
            return 0
        if args.command == "compare":
            changes = compare(load(args.old), load(args.new))
            print(dump(changes) if args.json else render(changes), end="")
            return 0
        if args.command == "accept":
            return accept(args)
        snap, current = load(args.file), load(args.against) if args.against else None
        if current and not same_format(current, snap):
            print("note: --against uses another schema version, so it is not compared")
            current = None
        found = validate(snap, current, load(args.profile) if args.profile else None, args.offline)
        found.print()
        return 1 if found.count("error") or found.count("review") else 0
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
