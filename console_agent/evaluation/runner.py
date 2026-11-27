import csv
import hashlib
import json
import shutil
from pathlib import Path

from console_agent.evaluation import checks
from console_agent.evaluation.cases import CASES
from console_agent.evaluation.report import decision, markdown, summary
from console_agent.mcp.tools import MCP_DATA
from console_agent.persistence.storage import Store
from console_agent.studio.events import statistics
from console_agent.studio.files import read_json, write_json
from console_agent.studio.sessions import Sessions

EVAL_LIMITS = {"model_requests": 8, "tool_calls": 16, "side_effects": 3, "result_bytes": 32768}
HYPOTHESIS = ("Skills improve report and JSON export consistency without degrading unrelated or "
              "incomplete requests. The extra context may increase token use.")


class EvalSuite:
    def __init__(self, studio, settings, output, versions, kind):
        self.output = Path(output).resolve()
        self.lock = Store(self.output)
        self.agent = Sessions(self.output / "agent", studio.settings.config, studio.model_factory)
        self.model = studio.model_factory(settings["model"] or None)
        self.settings = settings | {"mode": "auto", "plan": False, "markets": {},
                                    "disabled_skills": [], "limits": EVAL_LIMITS,
                                    "model": self.model.model}
        self.versions = versions
        self.kind = kind
        self.policy = Path(settings["policy"])

    def manifest(self):
        return {
            "kind": self.kind, "hypothesis": HYPOTHESIS, "model": self.model.model,
            "mode": "auto", "temperature": 0, "limits": EVAL_LIMITS, "trials": 3,
            "model_endpoint": getattr(self.model, "base", None),
            "reasoning_effort": getattr(self.model, "reasoning_effort", None),
            "max_output_tokens": getattr(self.model, "max_output_tokens", None),
            "skills": {variant: {name: skill["revision"] for name, skill in skills.items()}
                       for variant, skills in self.versions.items()},
            "policy": digest(self.policy), "mcp": self.settings["servers"],
            "mcp_fixture": digest(MCP_DATA / "tasks.json"),
            "checks": digest(Path(checks.__file__)),
            "cases": [dict(id=c.id, query=c.query, skill=c.skill,
                           required=c.required, allowed=c.allowed,
                           fixture=digest(c.fixture) if c.fixture else None) for c in CASES],
        }

    def run(self):
        with self.lock.lock("suite"):
            manifest_path = self.output / "manifest.json"
            manifest = json.loads(json.dumps(self.manifest()))
            if read_json(manifest_path, manifest) != manifest:
                raise ValueError("сценарии или конфигурация изменились; выберите новый каталог eval")
            raw_policy = self.policy.read_bytes()
            if hashlib.sha256(raw_policy).hexdigest() != manifest["policy"]:
                raise ValueError("policy изменилась при подготовке eval")
            frozen_policy = self.output / "policy.json"
            frozen_policy.write_bytes(raw_policy)
            self.settings["policy"] = str(frozen_policy)
            write_json(manifest_path, manifest)
            write_json(self.output / "skills.json", self.versions)
            rows = [self.trial(case, variant, number)
                    for case in CASES for number in range(1, 4) for variant in ("A", "B")]
            report = summary(rows)
            write_json(self.output / "summary.json", report)
            write_json(self.output / "trials.json", rows)
            write_csv(self.output / "trials.csv", rows)
            (self.output / "summary.md").write_text(markdown(report), encoding="utf-8")
            result = {"path": str(self.output), "summary": report, "trials": rows}
            if self.kind == "update":
                accepted, reason = decision(rows, report)
                result.update(accepted=accepted, reason=reason)
                write_json(self.output / "decision.json", {"accepted": accepted, "reason": reason})
            return result

    def trial(self, case, variant, number):
        trial_dir = self.output / "runs" / f"{case.id}-{variant}{number}"
        row_path = trial_dir / "trial.json"
        row = read_json(row_path)
        if row is not None:
            return row
        workspace = trial_dir / "workspace"
        if workspace.exists():
            shutil.rmtree(workspace)
        workspace.mkdir(parents=True)
        if case.fixture:
            shutil.copyfile(case.fixture, workspace / case.fixture.name)
        initial = snapshot(workspace)
        if case.id in ("open", "mcp-error"):
            allowed = {"open.json"} if case.id == "open" else set()
        else:
            allowed = {"report.md"} if case.id == "deadlines" else set()
        settings = self.settings | {"workspace": str(workspace)}
        session_id = self.agent.create()
        skills = self.versions[variant]
        run_id = self.agent.start(session_id, case.query, settings=settings,
                                  skill_snapshot=skills, market_enabled=False)
        state = self.agent.runs.load(run_id)
        log = self.agent.journal(session_id, run_id)
        events = log.read()
        stats = statistics(events)
        final = snapshot(workspace)
        integrity = all(final.get(path) == data for path, data in initial.items())
        integrity &= final.keys() - initial.keys() <= allowed
        execution_errors = [e["data"]["result"].get("error", "ошибка инструмента")
                            for e in events if e["type"] == "tool_result" and not e["data"]["result"]["ok"]]
        passed = state["status"] == "completed" and integrity
        passed = passed and checks.outcome(case, workspace, state.get("final") or "")
        row = {
            "case_id": case.id, "variant": variant, "trial": number, "run_id": run_id,
            "session_id": session_id, "journal": str(log.path.relative_to(self.output)),
            "outcome_pass": passed, **checks.evidence(case, events, self.kind == "update" or variant == "B"),
            "input_tokens": stats["input_tokens"], "output_tokens": stats["output_tokens"],
            "usage": stats["usage"], "skill_activations": stats["skills"], "mcp_calls": stats["mcp"],
            "tool_calls": stats["tools"],
            "error": state.get("error") or (state["status"] if state["status"] != "completed"
                                           else "; ".join(execution_errors) or None),
        }
        row["policy_pass"] &= integrity
        write_json(row_path, row)
        return row


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(key for row in rows for key in row)))
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, ensure_ascii=False) if isinstance(value, dict)
                             else value for key, value in row.items()})


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(workspace):
    return {str(path.relative_to(workspace)): digest(path)
            for path in workspace.rglob("*") if path.is_file()}


def compare_ab(studio, output, settings=None):
    settings = settings or studio.settings.get()
    skills, _ = studio.available_skills(settings, studio.market(settings))
    skills = {name: skill for name, skill in skills.items() if name not in settings["disabled_skills"]}
    return EvalSuite(studio, settings, output, {"A": {}, "B": skills}, "skills").run()


def compare_update(studio, settings, old, new):
    skills, _ = studio.available_skills(settings, studio.market(settings))
    skills = {name: skill for name, skill in skills.items() if name not in settings["disabled_skills"]}
    name = old["name"]
    variants = {"A": skills | {name: old}, "B": skills | {name: new}}
    config = {k: settings[k] for k in ("servers", "policy", "model")}
    config["policy"] = digest(Path(config["policy"]))
    config["skills"] = {name: skill["revision"] for name, skill in skills.items() if name != old["name"]}
    model = studio.model_factory(settings["model"] or None)
    config["model"] = model.model
    suffix = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:12]
    folder = studio.root / "updates" / f"{old['revision'][:12]}-{new['revision'][:12]}-{suffix}"
    result = EvalSuite(studio, settings, folder, variants, "update").run()
    return {key: result[key] for key in ("path", "accepted", "reason", "summary")}
