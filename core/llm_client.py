"""Клиент Yandex AI Studio (OpenAI-совместимый API).

Остальной код зависит только от complete_json, поэтому провайдера можно сменить в этом файле.
"""

from typing import TypeVar

from openai import OpenAI
from pydantic import BaseModel, ValidationError

from core.config import YANDEX_BASE_URL, Settings, get_settings

T = TypeVar("T", bound=BaseModel)


def strict_json_schema(node):
    """Схема Pydantic -> строгая схема для API: все поля required, без лишних полей и default."""
    if isinstance(node, dict):
        node = {key: strict_json_schema(value) for key, value in node.items() if key != "default"}
        if node.get("type") == "object" and "properties" in node:
            node["required"] = list(node["properties"])
            node["additionalProperties"] = False
        return node
    if isinstance(node, list):
        return [strict_json_schema(item) for item in node]
    return node


class LLMClient:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self._client = OpenAI(
            api_key=self.settings.api_key,
            base_url=YANDEX_BASE_URL,
            project=self.settings.folder_id,
            default_headers={"Authorization": f"Api-Key {self.settings.api_key}"},
            timeout=60,
            max_retries=2,
        )

    @property
    def model_uri(self) -> str:
        return f"gpt://{self.settings.folder_id}/{self.settings.model}"

    def complete_json(self, system: str, user: str, schema: type[T]) -> T:
        """Ответ модели строго по схеме; при невалидном ответе — один повтор."""
        response_format = {
            "type": "json_schema",
            "json_schema": {
                "name": schema.__name__,
                "schema": strict_json_schema(schema.model_json_schema()),
                "strict": True,
            },
        }
        last_error = None
        for _attempt in range(2):
            response = self._client.chat.completions.create(
                model=self.model_uri,
                temperature=0,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                response_format=response_format,
            )
            try:
                return schema.model_validate_json(response.choices[0].message.content)
            except ValidationError as error:
                last_error = error
        raise RuntimeError(f"Модель вернула ответ, не соответствующий схеме: {last_error}")
