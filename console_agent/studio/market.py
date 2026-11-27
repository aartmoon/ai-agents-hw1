from pathlib import Path

from console_agent.persistence.storage import Store
from console_agent.studio.events import Journal
from console_agent.studio.files import read_json, write_json
from console_agent.studio.skills import NAME, public, read_skill


class Market:
    """Configured local catalog, immutable skill revisions and atomic active pointers."""

    def __init__(self, directory, sources, gate=None):
        self.store = Store(directory)
        self.sources = sources
        self.gate = gate
        self.path = self.store.root / "market.json"
        self.journal = Journal(self.store.root / "market.jsonl", "market", "market")

    def state(self):
        return read_json(self.path, {"active": {}, "history": {}, "catalogs": {}, "updates": []})

    def catalog(self, source):
        index = Path(self.sources[source]["index"]).resolve(strict=True)
        rows = read_json(index)["skills"]
        packages = {}
        for row in rows:
            name = row["name"]
            if not NAME.fullmatch(name) or name in packages:
                raise ValueError("некорректное или повторное имя в каталоге")
            if not isinstance(row["version"], str) or not row["version"].strip():
                raise ValueError("в каталоге нужна версия")
            raw_path = Path(row["path"])
            path = (index.parent / raw_path).resolve(strict=True)
            if (raw_path.is_absolute() or not path.is_relative_to(index.parent)
                    or path.name != "SKILL.md" or path.parent.name != name):
                raise ValueError("пакет должен находиться внутри каталога")
            if not isinstance(row["revision"], str) or len(row["revision"]) != 64:
                raise ValueError("пакет требует SHA-256")
            packages[name] = {"name": name, "source": source, "version": row["version"],
                              "description": row["description"], "revision": row["revision"],
                              "path": str(path)}
        return packages

    def candidate(self, entry):
        skill = read_skill(Path(entry["path"]), source=entry["source"], version=entry["version"])
        if skill["revision"] != entry["revision"]:
            raise ValueError("SHA-256 пакета не совпадает с каталогом")
        write_json(self.store.root / "versions" / (skill["revision"] + ".json"), skill)
        return skill

    def refresh(self, force=False):
        messages = []
        with self.store.lock("market"):
            state = self.state()
            for source, spec in self.sources.items():
                if not force and not spec.get("watch"):
                    continue
                self.journal.emit("market_check", source=source)
                old_catalog = state["catalogs"].get(source, {})
                try:
                    catalog = self.catalog(source)
                except (OSError, ValueError, KeyError, TypeError) as error:
                    data = {"source": source, "error": str(error)}
                    self.journal.emit("market_error", **data)
                    messages.append(data)
                    continue
                state["catalogs"][source] = catalog
                novel = sorted(catalog.keys() - old_catalog.keys())
                if novel:
                    data = {"source": source, "new_skills": novel}
                    self.journal.emit("market_news", **data)
                    messages.append(data)
                for name, entry in catalog.items():
                    old = state["active"].get(name)
                    if not old or old["source"] != source or old["revision"] == entry["revision"]:
                        continue
                    data = {"source": source, "name": name, "old": old["revision"],
                            "new": entry["revision"]}
                    self.journal.emit("market_update_available", **data)
                    if spec.get("auto_update"):
                        attempt = self.compare(state, old, entry)
                        if attempt:
                            messages.append(attempt)
            write_json(self.path, state)
        return messages

    def compare(self, state, old, entry):
        data = {"source": entry["source"], "name": entry["name"], "old": old["revision"],
                "new": entry["revision"], "version": entry["version"]}
        checked = ("accepted", "rejected", "rolled_back", "invalid")
        if any(stored["status"] in checked and all(stored.get(k) == v for k, v in data.items())
               for stored in state["updates"]):
            return None
        self.journal.emit("market_candidate", **data)
        status, report = "invalid", {}
        try:
            skill = self.candidate(entry)
            if self.gate is None:
                raise RuntimeError("проверка обновлений через eval не настроена")
            report = self.gate(old, skill)
            status = "accepted" if report["accepted"] else "rejected"
            if status == "accepted":
                state["history"].setdefault(skill["name"], []).append(old)
                state["active"][skill["name"]] = skill
        except (ValueError, OSError, KeyError, RuntimeError) as error:
            status = "invalid" if isinstance(error, ValueError) else "error"
            report = {"reason": str(error)}
        outcome = dict(data, status=status, report=report)
        self.journal.emit("market_update", **outcome)
        state["updates"].append(outcome)
        return outcome

    def search(self, query="", force=True):
        if force:
            self.refresh(force=True)
        state = self.state()
        words = query.casefold().split()
        return [
            {k: v for k, v in row.items() if k != "path"}
            for source, catalog in state["catalogs"].items() if source in self.sources
            for name, row in catalog.items()
            if name not in state["active"]
            and any(word in f"{name} {row['description']}".casefold() for word in words or [""])
        ]

    def install(self, source, name):
        with self.store.lock("market"):
            state = self.state()
            current = state["active"].get(name)
            if current:
                if current["source"] != source:
                    raise ValueError("скилл с таким именем уже установлен из другого источника")
                return current
            try:
                entry = self.catalog(source)[name]
                skill = self.candidate(entry)
            except (KeyError, OSError, ValueError, TypeError) as error:
                self.journal.emit("market_install_error", source=source, name=name, error=str(error))
                raise ValueError(f"пакет маркета недоступен: {error}") from None
            state["active"][name] = skill
            write_json(self.path, state)
            self.journal.emit("market_installed", **public(skill))
            return skill

    def rollback(self, name):
        with self.store.lock("market"):
            state = self.state()
            history = state["history"].get(name, [])
            if not history:
                raise ValueError("предыдущей установленной версии нет")
            current = state["active"][name]
            previous = history.pop()
            state["active"][name] = previous
            data = {"source": current["source"], "name": name, "old": previous["revision"],
                    "new": current["revision"], "version": current["version"]}
            state["updates"].append(dict(data, status="rolled_back", report={"reason": "откат пользователя"}))
            write_json(self.path, state)
            self.journal.emit("market_rollback", **data)
            return public(previous)
