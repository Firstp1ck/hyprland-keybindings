"""Portable keymap data and pure import planning. No command execution or file IO."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import hashlib
import json
import math
import re

MAX_BYTES = 2_000_000
MAX_DEPTH = 20
FORMAT = "omarchy-keybindings-map"


class MapError(ValueError):
    pass


def encoded(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def loads(raw):
    if len(raw) > MAX_BYTES:
        raise MapError("Map or request exceeds the 2 MB limit.")
    # Check structural depth before the JSON decoder can exhaust its recursion limit.
    depth, quoted, escaped = 0, False, False
    for byte in raw:
        if quoted:
            if escaped: escaped = False
            elif byte == 92: escaped = True
            elif byte == 34: quoted = False
        elif byte == 34: quoted = True
        elif byte in (91, 123):
            depth += 1
            if depth > MAX_DEPTH: raise MapError("JSON nesting is too deep.")
        elif byte in (93, 125): depth -= 1

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result: raise MapError("Duplicate JSON object key.")
            result[key] = value
        return result

    def constant(_):
        raise MapError("Non-finite JSON numbers are not supported.")

    def number(value):
        result = float(value)
        if not math.isfinite(result): raise MapError("Non-finite JSON numbers are not supported.")
        return result

    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant, parse_float=number)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise MapError("Invalid UTF-8 JSON map or request.") from exc


def fields(value, required, label):
    if not isinstance(value, dict) or set(value) != set(required):
        raise MapError(f"Invalid {label} fields.")


class Codec:
    def __init__(self, validate_state, text, keys, flags):
        self.validate_state, self.text, self.keys, self.flags = validate_state, text, keys, flags

    def target(self, value):
        fields(value, ("kind", "path", "occurrence", "keys", "submap", "description", "options", "action", "command"), "target")
        if value["kind"] not in ("omarchy", "config", "unknown"):
            raise MapError("Invalid source kind.")
        path = self.text(value["path"], "Source path", 1000)
        if path.startswith("/") or any(p in (".", "..", "") for p in path.split("/")) and path:
            raise MapError("Source path must be relative without dot segments.")
        if value["kind"] == "unknown" and path or value["kind"] != "unknown" and not path:
            raise MapError("Invalid source path for source kind.")
        if type(value["occurrence"]) is not int or not 1 <= value["occurrence"] <= 5000:
            raise MapError("Invalid duplicate occurrence.")
        submap = self.text(value["submap"], "Submap", 100)
        if submap and not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", submap):
            raise MapError("Invalid submap.")
        options = value["options"]
        if not isinstance(options, dict) or len(options) > 100:
            raise MapError("Invalid target options.")
        for key, item in options.items():
            self.text(key, "Option name", 100, False)
            if isinstance(item, str): self.text(item, "Option value", 4096)
            elif type(item) not in (bool, int) or type(item) is int and abs(item) > 2**53:
                raise MapError("Invalid target option value.")
        if value["action"] not in ("command", "opaque"):
            raise MapError("Invalid action kind.")
        if value["action"] == "command": self.text(value["command"], "Original command", 4096, False)
        elif value["command"] is not None: raise MapError("Opaque actions cannot contain commands.")
        result = deepcopy(value)
        result["keys"] = self.keys(value["keys"])
        result["description"] = self.text(value["description"], "Original description", 200)
        return result

    def local_target(self, row):
        origin = row.get("portable")
        if not isinstance(origin, dict):
            return None
        return self.target({**origin, "keys": row["keys"], "submap": row.get("submap", ""),
            "description": row.get("description", ""), "options": row.get("options", {}),
            "action": "command" if row.get("command") else "opaque", "command": row.get("command") or None})

    def validate(self, value):
        fields(value, ("format", "version", "name", "producer", "overrides", "additions"), "map")
        if value["format"] != FORMAT or type(value["version"]) is not int or value["version"] != 1:
            raise MapError("Unsupported keymap format or version.")
        self.text(value["name"], "Map name", 200, False)
        fields(value["producer"], ("app", "version"), "producer")
        if value["producer"]["app"] != "firstpick.keybindings": raise MapError("Unsupported map producer.")
        self.text(value["producer"]["version"], "Producer version", 80, False)
        if not isinstance(value["overrides"], list) or not isinstance(value["additions"], list):
            raise MapError("Map collections must be arrays.")
        if len(value["overrides"]) + len(value["additions"]) > 5000:
            raise MapError("Map has more than 5000 entries.")
        result = deepcopy(value)
        for entry in result["overrides"]:
            fields(entry, ("target", "patch"), "override")
            entry["target"] = self.target(entry["target"])
            entry["patch"] = self.validate_state({"version": 1, "overrides": {"entry": entry["patch"]}, "additions": []})["overrides"]["entry"]
        result["additions"] = self.validate_state({"version": 1, "overrides": {}, "additions": result["additions"]})["additions"]
        if len(encoded(result)) > MAX_BYTES: raise MapError("Encoded map exceeds the file size limit.")
        return result

    def export(self, state, rows, name, version):
        state = self.validate_state(state)
        by_id = {r["id"]: r for r in rows}
        overrides = []
        for ident, patch in sorted(state["overrides"].items()):
            if ident not in by_id:
                raise MapError("Resolve stale overrides before exporting a complete map.")
            target = self.local_target(by_id[ident])
            if target is None:
                raise MapError("Catalog lacks portable metadata. Reload after updating the plugin before exporting inherited edits.")
            overrides.append({"target": target, "patch": patch})
        # IDs in exported additions are document-local, not source installation identities.
        additions = [{**row, "id": f"custom-entry-{i + 1}"} for i, row in enumerate(state["additions"])]
        return self.validate({"format": FORMAT, "version": 1, "name": name,
            "producer": {"app": "firstpick.keybindings", "version": version}, "overrides": overrides, "additions": additions})

    def compatible(self, source, target):
        def native(options):
            return {k: v for k, v in options.items() if k not in self.flags and k != "description"}
        return source["submap"] == target["submap"] and native(source["options"]) == native(target["options"])

    def plan(self, document, draft, rows, mode, resolutions):
        document, draft = self.validate(document), self.validate_state(draft)
        if mode not in ("merge", "replace"): raise MapError("Choose Merge or Replace.")
        if not isinstance(resolutions, dict): raise MapError("Invalid resolutions.")
        allowed = {f"{kind}-{i}" for kind, entries in (("override", document["overrides"]), ("addition", document["additions"])) for i in range(len(entries))}
        if set(resolutions) - allowed: raise MapError("Resolution refers to an unknown entry.")
        resolution_fields = {"keys", "description", "category", "command", "disabled"} | {"options." + flag for flag in self.flags}
        for choice in resolutions.values():
            if not isinstance(choice, dict) or set(choice) - {"skip", "target", "fields", "allowSubmap"}:
                raise MapError("Invalid resolution fields.")
            for flag in ("skip", "allowSubmap"):
                if flag in choice and type(choice[flag]) is not bool: raise MapError("Resolution flags must be booleans.")
            if "target" in choice and not isinstance(choice["target"], str): raise MapError("Invalid manual target.")
            if not isinstance(choice.get("fields", {}), dict) or set(choice.get("fields", {})) - resolution_fields or any(v not in ("local", "import") for v in choice.get("fields", {}).values()):
                raise MapError("Choose Keep local or Use imported for conflicting fields.")
        candidate = deepcopy(draft) if mode == "merge" else {"version": 1, "overrides": {}, "additions": []}
        local, signatures = {}, defaultdict(list)
        for row in rows:
            target = self.local_target(row)
            if target is not None:
                local[row["id"]] = target
                signatures[digest({k: v for k, v in target.items() if k != "occurrence"})].append(row["id"])
        def effective(target, patch):
            result = {k: deepcopy(target[k]) for k in ("keys", "description", "submap", "options", "action", "command")}
            result.update(disabled=False, category="Inferred locally")
            for field, value in patch.items():
                if field == "options": result["options"].update(value)
                else: result[field] = value
            if "command" in patch: result["action"] = "command"
            return result

        entries, used_targets = [], set()
        warnings = ["Commands and paths may need adjustment on this machine. Imported commands are never run as a preview."]
        for index, entry in enumerate(document["overrides"]):
            key = f"override-{index}"
            choice = resolutions.get(key, {})
            target, patch = entry["target"], entry["patch"]
            item = {"key": key, "label": target["description"] or target["keys"], "kind": "override", "status": "ready", "conflicts": [], "before": None, "after": patch, "imported": entry}
            entries.append(item)
            if choice.get("skip"):
                item["status"] = "skipped"; continue
            signature = digest({k: v for k, v in target.items() if k != "occurrence"})
            matches = signatures[signature] if target["kind"] != "unknown" else []
            ident = choice.get("target") or (matches[0] if len(matches) == 1 else None)
            if not ident or ident not in local or not self.compatible(target, local[ident]):
                item.update(status="unresolved", message="Select a compatible local action or skip. Submap and native/device restrictions must match.",
                    targets=[{"id": r["id"], "label": r.get("description", "") + " · " + r["keys"]} for r in rows if r["id"] in local and self.compatible(target, local[r["id"]])])
                continue
            if ident in used_targets:
                item.update(status="unresolved", message="Two imported overrides target the same local action. Select a different action or skip.",
                    targets=[{"id": r["id"], "label": r.get("description", "") + " · " + r["keys"]} for r in rows if r["id"] in local and r["id"] not in used_targets and self.compatible(target, local[r["id"]])])
                continue
            used_targets.add(ident)
            if local[ident]["action"] == "opaque" and "command" not in patch:
                item["warning"] = "Uses this machine's original Lua action. Its implementation cannot be compared across machines."
            before = deepcopy(candidate["overrides"].get(ident, {}))
            after = deepcopy(before)
            for field, value in patch.items():
                parts = [("options." + k, v) for k, v in value.items()] if field == "options" else [(field, value)]
                for name, new in parts:
                    dest = after.setdefault("options", {}) if name.startswith("options.") else after
                    dest_key = name.split(".", 1)[1] if name.startswith("options.") else name
                    if dest_key in dest and dest[dest_key] != new:
                        resolution = choice.get("fields", {}).get(name)
                        item["conflicts"].append({"field": name, "local": dest[dest_key], "imported": new, "choice": resolution or ""})
                        if not resolution: item["status"] = "conflict"
                        if resolution != "import": continue
                    dest[dest_key] = new
            item.update(target=ident, before=effective(local[ident], draft["overrides"].get(ident, {})), after=effective(local[ident], after))
            if before == after and item["status"] == "ready": item["status"] = "duplicate"
            candidate["overrides"][ident] = after
        # Match additions as a multiset: importing N identical actions retains exactly N
        # occurrences, without deleting extra local actions in Merge mode.
        available = defaultdict(list)
        for row in draft["additions"]:
            available[digest({k: v for k, v in row.items() if k != "id"})].append(row)
        used_ids = {r["id"] for r in draft["additions"]}
        occurrences = defaultdict(int)
        submaps = {r.get("submap", "") for r in rows} | {""}
        for index, row in enumerate(document["additions"]):
            key = f"addition-{index}"
            choice = resolutions.get(key, {})
            item = {"key": key, "label": row["description"], "kind": "addition", "status": "ready", "conflicts": [], "before": None, "after": row}
            entries.append(item)
            if choice.get("skip"):
                item["status"] = "skipped"; continue
            if row["submap"] not in submaps and not choice.get("allowSubmap"):
                item.update(status="submap", message="Submap is not in the local base catalog. Review its entry/exit bindings before accepting.")
                continue
            signature = digest({k: v for k, v in row.items() if k != "id"})
            occurrences[signature] += 1
            if available[signature]:
                found = available[signature].pop(0)
                item.update(status="duplicate", before=found, after=found)
                if mode == "replace": candidate["additions"].append(deepcopy(found))
                continue
            ident = "custom-map-" + digest([signature, occurrences[signature]])[:32]
            suffix = 0
            while ident in used_ids:
                suffix += 1
                ident = "custom-map-" + digest([signature, occurrences[signature], suffix])[:32]
            used_ids.add(ident)
            new = {**row, "id": ident}
            candidate["additions"].append(new)
            item["after"] = new
        candidate = self.validate_state(candidate)
        removals = []
        if mode == "replace":
            for ident, patch in draft["overrides"].items():
                if candidate["overrides"].get(ident) != patch:
                    removals.append({"kind": "override", "id": ident, "before": patch, "after": candidate["overrides"].get(ident), "restored": ident not in candidate["overrides"]})
            # Compare content/multiplicity rather than imported custom IDs.
            remaining = defaultdict(int)
            for row in candidate["additions"]: remaining[digest({k: v for k, v in row.items() if k != "id"})] += 1
            for row in draft["additions"]:
                sig = digest({k: v for k, v in row.items() if k != "id"})
                if remaining[sig]: remaining[sig] -= 1
                else: removals.append({"kind": "addition", "id": row["id"], "before": row, "after": None})
        return {"state": candidate, "entries": entries, "removals": removals, "warnings": warnings,
            "blocked": sum(e["status"] in ("unresolved", "conflict", "submap") for e in entries),
            "skipped": sum(e["status"] == "skipped" for e in entries), "name": document["name"], "producer": document["producer"], "mode": mode}
