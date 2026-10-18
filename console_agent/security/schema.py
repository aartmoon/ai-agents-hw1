import copy


def validate(value, schema, location="arguments"):
    kind = schema.get("type")
    types = {
        "object": dict,
        "array": list,
        "string": str,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
    }
    if kind:
        wrong_type = not isinstance(value, types[kind])
        boolean_as_number = kind in ("integer", "number") and isinstance(value, bool)
        if wrong_type or boolean_as_number:
            raise ValueError(f"{location}: ожидался тип {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{location}: недопустимое значение")
    if kind == "object":
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                raise ValueError(f"{location}: отсутствует {key}")
        if schema.get("additionalProperties") is False and set(value) - set(properties):
            raise ValueError(f"{location}: неизвестные поля {set(value) - set(properties)}")
        for key, item in value.items():
            if key in properties:
                validate(item, properties[key], f"{location}.{key}")
    if kind == "array":
        if len(value) < schema.get("minItems", 0):
            raise ValueError(f"{location}: слишком мало элементов")
        for index, item in enumerate(value):
            validate(item, schema["items"], f"{location}[{index}]")
    if kind == "string" and len(value) < schema.get("minLength", 0):
        raise ValueError(f"{location}: пустая строка")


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
