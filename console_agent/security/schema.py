import copy

from jsonschema import ValidationError, validate as validate_json
from jsonschema.exceptions import SchemaError
from referencing import Registry
from referencing.exceptions import Unresolvable


def validate(value, schema, location="arguments"):
    try:
        validate_json(value, schema, registry=Registry())
    except ValidationError as error:
        raise ValueError(f"{location}{error.json_path[1:]}: {error.message}") from None
    except (SchemaError, Unresolvable):
        raise ValueError(f"{location}: некорректная JSON Schema инструмента") from None


def object_schema(properties, required=None):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties) if required is None else required,
        "additionalProperties": False,
    }


STRING = {"type": "string", "minLength": 1}
STRINGS = {"type": "array", "items": STRING}
STEP = object_schema(
    {
        "id": STRING,
        "description": STRING,
        "dependencies": STRINGS,
        "tools": STRINGS,
        "result": STRING,
    }
)
PLAN = object_schema(
    {
        "goal": STRING,
        "steps": {"type": "array", "items": STEP, "minItems": 1},
        "risks": STRINGS,
        "assumptions": STRINGS,
        "done_when": STRING,
    }
)


DEFINITIONS = {
    "list_files": {
        "description": "Список разрешённых файлов относительно workspace. Для корня укажи path='.'.",
        "parameters": object_schema({"path": STRING}),
    },
    "read_file": {
        "description": "Прочитать конкретный UTF-8 файл внутри workspace. Укажи имя файла из list_files, например path='order.py'; path='.' здесь запрещён.",
        "parameters": object_schema({"path": STRING}),
    },
    "write_file": {
        "description": "Создать или целиком заменить UTF-8 файл. Тесты менять запрещено.",
        "parameters": object_schema({"path": STRING, "content": {"type": "string"}}),
    },
    "delete_file": {
        "description": "Удалить файл; всегда требуется подтверждение пользователя.",
        "parameters": object_schema({"path": STRING}),
    },
    "Bash": {
        "description": "Запустить точную разрешённую простую команду через Bash в cwd относительно workspace.",
        "parameters": object_schema({"command": STRING, "cwd": STRING}),
    },
    "submit_plan": {
        "description": "Сохранить план для утверждения. Обязательные поля корня: goal, steps, risks, "
        "assumptions, done_when. done_when находится ТОЛЬКО в корне, не внутри steps. "
        "Каждый шаг содержит только id, description, dependencies, tools, result.",
        "parameters": PLAN,
    },
    "complete_task": {
        "description": "Подтвердить текущую задачу успешными полными результатами инструментов этой задачи. "
        "evidence содержит точные tool_call_id из available_evidence, а не имена инструментов или пути. "
        "Для проверки тестов нужен успешный Bash. Текст не является доказательством.",
        "parameters": object_schema(
            {"evidence": {"type": "array", "items": STRING, "minItems": 1}}
        ),
    },
}


def tool_definitions(phase, names=None, evidence_ids=None):
    names = names if names is not None else (
        ["list_files", "read_file", "submit_plan"]
        if phase == "planning"
        else ["list_files", "read_file", "write_file", "delete_file", "Bash", "complete_task"]
    )
    definitions = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": DEFINITIONS[name]["description"],
                "parameters": DEFINITIONS[name]["parameters"],
            },
        }
        for name in names
    ]
    if evidence_ids:
        for definition in definitions:
            function = definition["function"]
            if function["name"] == "complete_task":
                function["parameters"] = copy.deepcopy(function["parameters"])
                function["parameters"]["properties"]["evidence"]["items"] = {
                    "type": "string", "enum": evidence_ids,
                }
                function["description"] += " Используй evidence из complete_task_arguments в последнем сообщении."
    return definitions
