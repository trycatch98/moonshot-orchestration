#!/usr/bin/env python3
"""Check repository layout, portable Markdown instructions, and routing examples."""

import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
NAME = "moonshot-orchestration"
SKILL = Path("skills") / NAME / "SKILL.md"
RULE = Path("rules") / (NAME + ".md")
PROFILE_TEMPLATE = Path("profiles/profile.example.md")
REFERENCES = SKILL.parent / "references"
ADAPTERS = REFERENCES / "adapters"
CASES = Path("evals/trigger-cases.json")
REQUIRED = (
    Path("README.md"), Path("README.ko.md"), PROFILE_TEMPLATE,
    RULE, SKILL, REFERENCES / "verification.md",
    ADAPTERS / "orca.md", ADAPTERS / "native-subagents.md",
    ADAPTERS / "single-agent-fallback.md", Path("scripts/sync.py"),
    CASES, Path("evals/validate_repo.py"), Path("evals/test_sync.py"),
)
PORTABLE = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
CATEGORIES = {"direct", "split", "compete", "evolve", "user_override", "recursion_guard"}
ROUTES = {"direct", "split", "compete", "evolve", "worker_execute_only"}
GUARDS = {
    "recursion guard": r"\b(?:never|do not)\s+(?:spawn|launch|trigger)\b",
    "execute-only": r"\bexecute-only\b",
    "user override priority": r"user override|(?:honor|respect|prioritize) (?:the )?user(?:'s)? (?:choice|request|instructions)",
    "reply in the user's language": r"user(?:'s|s'|’s)? (?:own |preferred )?language|language of the user",
}
SKILL_GUARDS = {
    "never guess a model": r"\bnever\s+guess\s+a\s+model\b",
    "never weaken existing tests": r"\bnever\s+weaken\s+existing\s+tests\b",
}
FORBIDDEN_DELEGATION = re.compile(
    r"(?<!do not )(?<!never )\balways\s+(?:spawn|launch|trigger)\s+(?:nested|orchestration)\b"
)
MODEL_ID = re.compile(r"gpt-\d|claude-(?:opus|sonnet|haiku)|gemini-\d", re.I)
PROFILE_RUNTIMES = {"auto", "orca", "native-subagents", "single-agent"}
COUPLING = re.compile(r"worker-start|orca\s+orchestration|ORCA_CLI_COMMAND|--worktree\s+new-child", re.I)
LINK = re.compile(
    r"\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|((?:\\.|[^\s()\\]|\([^()\n]*\))+))"
    r"""(?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?\s*\)"""
)


def scalar(raw):
    """Accept the portable plain and quoted string forms used in frontmatter."""
    raw = raw.strip()
    if raw.startswith('"'):
        value, end = json.JSONDecoder().raw_decode(raw)
        if raw[end:] and not re.fullmatch(r"\s+#.*", raw[end:]):
            raise ValueError("unexpected text after a quoted string")
        return value
    if raw.startswith("'"):
        match = re.fullmatch(r"'((?:[^']|'')*)'(?:\s+#.*)?", raw)
        if not match:
            raise ValueError("invalid single-quoted string")
        return match[1].replace("''", "'")
    value = re.sub(r"\s+#.*", "", raw)
    if (not value or value[0] in "#[]{}&*!|>@%,`" or value.startswith(("- ", "? "))
            or re.search(r":(?:\s|$)", value)
            or re.fullmatch(r"null|true|false|~|[-+]?\d+(?:\.\d+)?", value, re.I)):
        raise ValueError("expected a string (quote special characters)")
    return value


def frontmatter(lines):
    """Parse a restricted YAML mapping with string fields, block text and metadata."""
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("expected a YAML block delimited by ---")
    end = lines.index("---", 1)
    fields = {}
    i = 1
    while i < end:
        line = lines[i]
        i += 1
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z][\w-]*):(?: +(.*))?", line)
        if not match:
            raise ValueError(f"invalid YAML field on line {i}")
        key, raw = match.groups()
        if key in fields:
            raise ValueError(f"duplicate field {key!r}")
        raw = (raw or "").strip()
        if key == "metadata" and raw:
            raise ValueError("expected an indented metadata mapping")
        if re.fullmatch(r"[>|][-+]?(?:\s+#.*)?", raw) or key == "metadata":
            block = []
            indent = None
            while i < end and (not lines[i].strip() or lines[i].startswith(" ")):
                if lines[i].strip():
                    spaces = len(lines[i]) - len(lines[i].lstrip(" "))
                    if indent is None:
                        indent = spaces
                    if spaces < indent or (key == "metadata" and spaces != indent):
                        raise ValueError(f"inconsistent indentation on line {i + 1}")
                    block.append(lines[i])
                i += 1
            if key == "metadata":
                metadata = {}
                for entry in block:
                    pair = re.fullmatch(r" +([^: ]+): +(.+)", entry)
                    if not pair or pair[1] in metadata:
                        raise ValueError("expected unique metadata string pairs")
                    metadata[pair[1]] = scalar(pair[2])
                if not metadata:
                    raise ValueError("empty metadata mapping")
                fields[key] = metadata
            else:
                fields[key] = " ".join(s.strip() for s in block)
        else:
            fields[key] = scalar(raw)
    return fields, "\n".join(lines[end + 1:])


def check_instructions(path, text):
    lines = text.splitlines()
    limit = 105 if path == SKILL else 25
    if len(lines) > limit:
        yield f"{len(lines)} lines exceed the {limit}-line limit"
    for match in COUPLING.finditer(text):
        yield f"move host-specific command {match[0]!r} to an adapter"
    try:
        fields, body = frontmatter(lines)
    except ValueError as error:
        yield f"invalid frontmatter: {error}"
        return
    if path == SKILL:
        for key in sorted(fields.keys() - PORTABLE):
            yield f"unsupported skill field {key!r}"
        if fields.get("name") != NAME:
            yield f"expected name: {NAME}"
        if not 1 <= len(fields.get("description", "").strip()) <= 1024:
            yield "description must contain 1 to 1024 characters"
    elif fields.get("trigger") != "always_on":
        yield "expected trigger: always_on"
    body = " ".join(body.lower().split())
    plain = re.sub(r"[*_`]+", "", body)
    if path == SKILL and "profile.md" not in body:
        yield "missing instruction: read profile.md"
    if FORBIDDEN_DELEGATION.search(plain):
        yield "recursion guard must not require nested delegation"
    guards = {**GUARDS, **(SKILL_GUARDS if path == SKILL else {})}
    for guard, pattern in guards.items():
        if not re.search(pattern, plain):
            yield f"missing instruction: {guard}"


def check_profile(text):
    """Check the example's flat YAML mapping without a third-party parser."""
    block = re.search(r"^```yaml[ \t]*\n(.*?)^```[ \t]*$", text, re.M | re.S)
    if not block:
        yield "expected a closed profile YAML block"
        return
    fields = {}
    for line in block[1].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        pair = re.fullmatch(r"([a-z][a-z_]*):[ \t]+(.+)", line)
        if not pair or pair[1] in fields:
            yield f"invalid or duplicate profile YAML field: {line!r}"
            return
        key, raw = pair.groups()
        if key == "max_workers":
            if not re.fullmatch(r"[1-9][0-9]*(?:\s+#.*)?", raw.strip()):
                yield "profile YAML max_workers must be a positive integer"
            fields[key] = raw
        else:
            try:
                fields[key] = scalar(raw)
            except ValueError as error:
                yield f"invalid profile YAML value for {key}: {error}"
    if "max_workers" not in fields:
        yield "profile YAML requires max_workers"
    if fields.get("runtime") != "auto":
        yield "profile YAML requires runtime: auto"
    for role in ("worker", "moonshot"):
        for setting in ("agent", "model", "effort"):
            key = f"{role}_{setting}"
            if fields.get(key) != "inherit":
                yield f"profile YAML requires {key}: inherit"


def exists_as_written(root, relative, directory=False):
    """Catch case mismatches even on case-insensitive filesystems."""
    current = root
    for part in relative.parts:
        if part == "..":
            current = current.parent
        elif current.is_dir() and any(child.name == part for child in current.iterdir()):
            current /= part
        else:
            return False
    return current.is_dir() if directory else current.is_file()


def check_links(root, path, text):
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        marker = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence):
                fence = None
            continue
        if fence:
            continue
        for link in LINK.finditer(line):
            href = link[1] or link[2]
            try:
                url = urlsplit(href)
                if url.scheme or url.netloc or not url.path or url.path.startswith("/"):
                    continue
                dest = path.parent / unquote(re.sub(r"\\([()])", r"\1", url.path))
                if not exists_as_written(root, dest, directory=url.path.endswith("/")):
                    yield f"line {number}: missing link target {href!r}"
            except (OSError, ValueError) as error:
                yield f"line {number}: invalid link {href!r} ({error})"


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def check_cases(cases):
    if not isinstance(cases, list):
        yield "expected a JSON array of trigger cases"
        return
    if len(cases) < 20:
        yield f"expected at least 20 cases, found {len(cases)}"
    ids, languages, categories = set(), set(), set()
    for index, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            yield f"case {index}: expected an object"
            continue
        missing = [key for key in ("id", "language", "category", "prompt", "expected_route", "rationale")
                   if not nonempty(case.get(key))]
        if missing:
            yield f"case {index}: expected nonempty strings for {', '.join(missing)}"
            continue
        label = case["id"]
        if label in ids:
            yield f"duplicate id {label!r}"
        ids.add(label)
        language, category, route = case["language"], case["category"], case["expected_route"]
        languages.add(language)
        categories.add(category)
        if language not in ("en", "ko"):
            yield f"{label}: unknown language {language!r}"
        if category not in CATEGORIES:
            yield f"{label}: unknown category {category!r}"
        if route not in ROUTES:
            yield f"{label}: unknown route {route!r}"
        if category in ROUTES and category != "evolve" and route != category:
            yield f"{label}: route does not match category"
        if category == "recursion_guard" and route != "worker_execute_only":
            yield f"{label}: dispatched workers must execute only"
        context = case.get("context")
        if (not isinstance(context, dict) or not nonempty(context.get("runtime"))
                or not isinstance(context.get("is_git_repo"), bool)
                or not isinstance(context.get("is_dispatched_worker"), bool)):
            yield f"{label}: context requires runtime and boolean worker and Git flags"
        else:
            if context["is_dispatched_worker"] != (route == "worker_execute_only"):
                yield f"{label}: worker flag does not match the route"
            for key in ("solo", "parallel_tools_available", "profile_unreadable", "evolve_eligible"):
                if key in context and not isinstance(context[key], bool):
                    yield f"{label}: {key} must be a boolean"
            if category == "evolve":
                expected = "direct" if context.get("evolve_eligible") is False else "evolve"
                if route != expected:
                    yield f"{label}: evolve eligibility requires route {expected}"
            runtime = context.get("profile_runtime", "auto")
            if not nonempty(runtime) or runtime not in PROFILE_RUNTIMES:
                yield f"{label}: unsupported profile_runtime"
            limit = context.get("profile_max_workers")
            if "profile_max_workers" in context and (type(limit) is not int or limit < 0):
                yield f"{label}: profile_max_workers must be a nonnegative integer"
            # A requested worker count or parallel runtime records an explicit prompt override.
            requested = context.get("requested_workers")
            req_runtime = context.get("requested_runtime")
            explicit_parallel = (type(requested) is int and requested > 0
                                 or req_runtime in ("orca", "native-subagents"))
            explicit_solo = (requested == 0
                             or req_runtime in ("solo", "single-agent", "single-agent-fallback"))
            restricted = (runtime == "single-agent" or limit == 0
                          or context.get("profile_unreadable") is True)
            solo = (context.get("solo") is True or explicit_solo
                    or context.get("parallel_tools_available") is False
                    or context["runtime"] in ("solo", "single-agent", "single-agent-fallback")
                    or (restricted and not explicit_parallel))
            spawn = route in ("split", "compete", "evolve") and not solo
            if case.get("expected_spawn") is not spawn:
                yield f"{label}: expected_spawn must match the route and runtime capabilities"
        rules = case.get("must_not_violate")
        if not isinstance(rules, list) or not rules or not all(map(nonempty, rules)):
            yield f"{label}: must_not_violate must be a nonempty list of strings"
    for language in sorted({"en", "ko"} - languages):
        yield f"missing language {language!r}"
    for category in sorted(CATEGORIES - categories):
        yield f"missing category {category!r}"


def validate(root):
    for path in REQUIRED:
        if not exists_as_written(root, path):
            yield f"{path}: missing required file"
    for file in sorted(root.rglob("*")):
        path = file.relative_to(root)
        markdown = path.suffix.lower() == ".md"
        reference = REFERENCES in path.parents
        if not (markdown or reference) or not file.is_file():
            continue
        try:
            text = file.read_text(encoding="utf-8", errors="strict" if markdown else "replace")
        except (OSError, UnicodeError) as error:
            yield f"{path}: cannot read file ({error})"
            continue
        if (path in (SKILL, RULE, PROFILE_TEMPLATE) or reference) and MODEL_ID.search(text):
            yield f"{path}: hardcoded model ID"
        if not markdown:
            continue
        # The compact always-on rule can have fewer than ten lines of substantial prose.
        if (path in REQUIRED and sum(bool(line.strip()) for line in text.splitlines()) < 10
                and len(text.split()) < 50):
            yield f"{path}: expected a nonempty Markdown document with a meaningful body"
        if path in (SKILL, RULE):
            for issue in check_instructions(path, text):
                yield f"{path}: {issue}"
        if path == PROFILE_TEMPLATE:
            for issue in check_profile(text):
                yield f"{path}: {issue}"
        for issue in check_links(root, path, text):
            yield f"{path}: {issue}"
    if (root / CASES).is_file():
        try:
            cases = json.loads((root / CASES).read_text(encoding="utf-8"))
            for issue in check_cases(cases):
                yield f"{CASES}: {issue}"
        except (OSError, ValueError) as error:
            yield f"{CASES}: cannot load JSON ({error})"


def main():
    errors = list(validate(ROOT))
    if errors:
        for error in errors:
            print(f"Error: {error}", file=sys.stderr)
        return 1
    print("Repository validation passed: required files, instructions, links and trigger cases.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
