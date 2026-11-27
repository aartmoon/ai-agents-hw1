from console_agent.mcp.tools import MCPTools
from console_agent.security.schema import STRING, object_schema, validate
from console_agent.studio.skills import public

SKILL = {"description": "Load instructions for one skill by name. Use only a relevant skill.",
         "parameters": object_schema({"name": STRING})}
MARKET = {
    "search_market": {"description": "Search the configured skill catalog for an uninstalled skill.",
                      "parameters": object_schema({"query": STRING})},
    "install_skill": {"description": "Install a selected skill from the configured catalog. It is available next run.",
                      "parameters": object_schema({"source": STRING, "name": STRING})},
}


class Extensions:
    def __init__(self, runtime, market=None):
        self.runtime = runtime
        self.market = market
        state = runtime.state
        self.skills = state.get("skills", {})
        self.mcp = MCPTools(runtime.policy)
        self.mcp.tools = state.get("mcp_tools", {})
        self.mcp.settings = state.get("mcp_settings", {})

    def definitions(self):
        definitions = self.mcp.tools.copy()
        if self.skills:
            definitions["load_skill"] = SKILL
        if self.market:
            definitions.update(MARKET)
        if self.runtime.state["phase"] == "planning":
            return {name: spec for name, spec in definitions.items() if name == "load_skill"}
        if self.runtime.state["tasks"]:
            from console_agent.agent.tasks import model_tools
            allowed = model_tools(self.runtime)
            return {name: spec for name, spec in definitions.items() if name in allowed}
        return definitions

    def check(self, name, args):
        state = self.runtime.state
        policy = self.runtime.policy
        policy.reload()
        if name in self.mcp.tools:
            return self.mcp.check(name, args, state["phase"], state["mode"])
        spec = self.definitions().get(name)
        if not spec or name not in policy.data.get("extensions", []):
            raise ValueError("инструмент расширения запрещён policy или не подключён")
        validate(args, spec["parameters"])
        if name == "load_skill" and args["name"] not in self.skills:
            raise ValueError("скилл с таким именем не подключён")
        return name == "install_skill"

    def effect(self, name):
        return name == "install_skill" or (name in self.mcp.tools and not self.mcp.read_only(name))

    def execute(self, name, args):
        if name == "load_skill":
            skill = self.skills[args["name"]]
            self.runtime.emit("skill_loaded", **public(skill))
            return {"ok": True, "instruction": skill["body"], **public(skill)}
        if name == "search_market":
            return {"ok": True, "skills": self.market.search(args["query"], force=False)}
        if name == "install_skill":
            return {"ok": True, "skill": public(self.market.install(args["source"], args["name"]))}
        entry = self.mcp.tools[name]
        self.runtime.emit("mcp_call", qualified=f"{entry['server']}/{entry['tool']}",
                          server=entry["server"], tool=entry["tool"], args=args)
        return self.mcp.execute(name, args)
