import re

from console_agent.evaluation.runner import compare_ab
from console_agent.studio.events import Journal
from console_agent.studio.files import read_json
from console_agent.studio.skills import public
from console_agent.web_ui.jobs import Jobs


class API:
    def __init__(self, studio):
        self.studio = studio
        self.jobs = Jobs()

    def get(self, route, query):
        studio = self.studio
        session = query.get("session", [""])[0]
        if route == "sessions":
            return studio.list()
        if route == "session":
            return studio.describe(session, max(0, int(query.get("offset", ["0"])[0])))
        if route == "doctor":
            return studio.doctor(session)
        if route == "settings":
            return studio.settings.get()
        if route == "mcp-settings":
            return studio.settings.mcp_connections()
        if route == "inventory":
            return studio.inventory()
        if route == "market":
            market = studio.market()
            state = market.state()
            events = market.journal.read()
            return {
                "installed": [dict(public(s), rollback=bool(state["history"].get(name)))
                              for name, s in state["active"].items()],
                "catalog": market.search(force=False),
                "updates": state["updates"],
                "events": events[-100:],
            }
        if route == "job":
            return self.jobs.get(query["id"][0])
        if route == "reports":
            return self.reports()
        if route == "trial":
            return self.trial(query["suite"][0], query["run"][0])
        raise KeyError(route)

    def post(self, route, data):
        studio = self.studio
        if route == "new":
            return {"session": studio.create()}
        if route == "settings":
            return studio.settings.save(data)
        if route == "mcp-settings":
            return studio.settings.save_mcp_connection(data)
        if route == "message":
            return self.jobs.start(lambda: studio.start(data["session"], data["message"]))
        if route in ("resume", "recover", "decide"):
            if route == "decide" and type(data.get("approve")) is not bool:
                raise ValueError("нужно решение о подтверждении")
            fields = {key: data[key] for key in ("approve", "reason", "choice") if key in data}
            return self.jobs.start(lambda: studio.continue_run(data["session"], route, **fields))
        if route == "eval":
            return self.jobs.start(lambda: self.eval(data["name"]))
        if route == "refresh":
            return self.jobs.start(lambda: studio.market().refresh(force=True))
        if route == "install":
            return public(studio.market().install(data["source"], data["name"]))
        if route == "rollback":
            return studio.market().rollback(data["name"])
        raise KeyError(route)

    def eval(self, name):
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", name):
            raise ValueError("имя сравнения: до 60 букв, цифр, дефисов или подчёркиваний")
        result = compare_ab(self.studio, self.studio.root / "eval" / name)
        return {"summary": result["summary"]}

    def report_paths(self):
        # Both locations are populated by the shared eval runner.
        return sorted(self.studio.root.glob("eval/*/manifest.json")) + sorted(
            self.studio.root.glob("updates/*/manifest.json"))

    def reports(self):
        result = []
        for manifest in self.report_paths():
            folder = manifest.parent
            trials = read_json(folder / "trials.json")
            complete = trials is not None
            if not complete:
                trials = self.partial_trials(folder)
            result.append({
                "name": str(folder.relative_to(self.studio.root)),
                "manifest": read_json(manifest), "summary": read_json(folder / "summary.json"),
                "trials": trials, "complete": complete, "decision": read_json(folder / "decision.json"),
            })
        return result

    @staticmethod
    def partial_trials(folder):
        return [read_json(path) for path in sorted(folder.glob("runs/*/trial.json"))]

    def trial(self, suite, run_id):
        for manifest in self.report_paths():
            folder = manifest.parent
            if str(folder.relative_to(self.studio.root)) == suite:
                rows = read_json(folder / "trials.json")
                for row in rows if rows is not None else self.partial_trials(folder):
                    if row["run_id"] == run_id:
                        log = (folder / row["journal"]).resolve()
                        if not log.is_relative_to(folder.resolve()):
                            raise ValueError("журнал вне каталога eval")
                        return Journal(log, row["session_id"], run_id).read()
        raise KeyError("trial")
