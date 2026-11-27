import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from console_agent.studio.files import write_json
from console_agent.studio.market import Market


class MarketTest(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.index = self.root / "catalog" / "index.json"
        self.sources = {"course": {"index": str(self.index), "watch": True, "auto_update": False}}
        self.decisions = []
        self.allow = True
        self.market = Market(self.root / "storage", self.sources, self.gate)

    def gate(self, old, new):
        self.decisions.append((old["version"], new["version"]))
        return {"accepted": self.allow, "reason": "scripted gate for state-machine test"}

    def publish(self, version, broken=False, novel=False):
        skills = {}
        for name in (["example", "new-skill"] if novel else ["example"]):
            folder = self.index.parent / name
            folder.mkdir(parents=True, exist_ok=True)
            contents = (f"---\nname: {name}\ndescription: Example\n---\nSteps {version}.\n").encode()
            path = folder / "SKILL.md"
            path.write_bytes(b"broken" if broken else contents)
            skills[name] = dict(name=name, version=version, path=f"{name}/SKILL.md",
                                description="Example", revision=hashlib.sha256(contents).hexdigest())
        write_json(self.index, {"skills": list(skills.values())})

    def test_auto_apply_reject_rollback_and_invalid_candidate(self):
        self.publish("1")
        self.market.refresh()
        self.assertEqual("example", self.market.search(force=False)[0]["name"])
        original = self.market.install("course", "example")
        self.publish("2", novel=True)
        notices = self.market.refresh()
        self.assertEqual(["new-skill"], notices[0]["new_skills"])
        self.assertEqual([], self.decisions)
        self.assertEqual("1", self.market.state()["active"]["example"]["version"])
        self.sources["course"]["auto_update"] = True
        self.market.refresh()
        self.assertEqual([("1", "2")], self.decisions)
        self.assertEqual("2", self.market.state()["active"]["example"]["version"])
        self.market.refresh()
        self.assertEqual(1, len(self.decisions))
        previous = self.market.rollback("example")
        self.assertEqual(original["revision"], previous["revision"])
        self.market.refresh()
        self.assertEqual(1, len(self.decisions))
        self.allow = False
        self.publish("3")
        self.market.refresh()
        self.assertEqual("rejected", self.market.state()["updates"][-1]["status"])
        self.publish("4", broken=True)
        self.market.refresh()
        self.assertEqual("invalid", self.market.state()["updates"][-1]["status"])
        self.assertEqual("1", self.market.state()["active"]["example"]["version"])
        self.assertEqual([("1", "2"), ("1", "3")], self.decisions)

    def test_watch_can_be_disabled_independently(self):
        self.publish("1")
        self.sources["course"]["watch"] = False
        self.sources["course"]["auto_update"] = True
        self.assertEqual([], self.market.refresh())
        self.assertEqual({}, self.market.state()["catalogs"])
        self.assertEqual("example", self.market.search()[0]["name"])
