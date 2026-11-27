import hashlib
import re
from pathlib import Path

import yaml

NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MAX_SKILL_BYTES = 64 * 1024


class SkillLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        if not isinstance(node, yaml.MappingNode):
            return super().construct_mapping(node, deep=deep)
        keys = set()
        for key, _ in node.value:
            if not isinstance(key, yaml.ScalarNode):
                continue
            identity = (key.tag, key.value)
            if identity in keys:
                raise ValueError(f"повтор поля {key.value}")
            keys.add(identity)
        return super().construct_mapping(node, deep=deep)


def parse_skill(raw, folder, **metadata):
    if len(raw) > MAX_SKILL_BYTES:
        raise ValueError("SKILL.md превышает 64 КиБ")
    text = raw.decode("utf-8").replace("\r\n", "\n")
    parts = text.split("\n---\n", 1)
    if not text.startswith("---\n") or len(parts) != 2:
        raise ValueError("в SKILL.md нужен YAML frontmatter")
    header, body = parts
    try:
        values = yaml.load(header[4:], Loader=SkillLoader)
    except (yaml.YAMLError, RecursionError):
        raise ValueError("некорректный YAML в заголовке SKILL.md") from None
    if not isinstance(values, dict):
        raise ValueError("заголовок SKILL.md должен быть YAML-объектом")
    name = values.get("name")
    description = values.get("description")
    if not isinstance(name, str) or not NAME.fullmatch(name) or len(name) > 64 or name != folder:
        raise ValueError("name должен совпадать с именем папки (до 64 символов)")
    if (not isinstance(description, str) or not description.strip()
            or len(description.strip()) > 1024 or not body.strip()):
        raise ValueError("нужны description (до 1024 символов) и инструкции")
    return {"name": name, "description": description.strip(), "body": body.strip(),
            "revision": hashlib.sha256(raw).hexdigest(), **metadata}


def read_skill(path, **metadata):
    with path.open("rb") as stream:
        return parse_skill(stream.read(MAX_SKILL_BYTES + 1), path.parent.name, **metadata)


def discover(roots):
    skills, errors = {}, []
    for root in map(Path, roots):
        if not root.is_dir():
            errors.append({"path": str(root), "error": "папка скиллов недоступна"})
            continue
        for folder in sorted(root.iterdir()):
            if not folder.is_dir():
                continue
            try:
                skill = read_skill(folder / "SKILL.md", source=str(folder))
                skills[skill["name"]] = skill
            except (ValueError, OSError) as error:
                errors.append({"path": str(folder), "error": str(error)})
    return skills, errors


def public(skill):
    return {key: value for key, value in skill.items() if key != "body"}
