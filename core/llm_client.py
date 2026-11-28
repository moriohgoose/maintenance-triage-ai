"""Обёртка над языковой моделью.

Остальной код не знает, какая модель и какой провайдер стоят за этим классом.
Ему нужен один метод: «дай системный промпт, текст и схему — верни объект
этой схемы». Поэтому сменить провайдера (например, на GigaChat или локальную
модель) можно, переписав только этот файл.

Используем OpenAI-совместимый API Yandex AI Studio и стандартную библиотеку
openai. Это тот же протокол, что у OpenAI, только с другим адресом сервера.
"""

from typing import TypeVar

from openai import OpenAI
from pydantic import BaseModel, ValidationError

from core.config import YANDEX_BASE_URL, Settings, get_settings

# T — «любой класс-наследник BaseModel». Благодаря этому редактор знает,
# что complete_json(..., schema=Extraction) вернёт именно Extraction.
T = TypeVar("T", bound=BaseModel)


def strict_json_schema(node):
    """Приводит JSON-схему Pydantic к «строгому» виду, который требует API.

    В строгом режиме (strict: true) API гарантирует, что ответ модели точно
    соответствует схеме. Но у этого режима есть требования:
      * все поля объекта перечислены в required (необязательность выражается
        через допустимое значение null, а не через отсутствие поля);
      * запрещены лишние поля: additionalProperties: false;
      * значения по умолчанию (default) не поддерживаются.
    Функция рекурсивно обходит схему и вносит эти изменения.
    """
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
            project=self.settings.folder_id,  # ID каталога Yandex Cloud
            # Yandex принимает ключ сервисного аккаунта в заголовке "Api-Key <ключ>".
            default_headers={"Authorization": f"Api-Key {self.settings.api_key}"},
            timeout=60,
            max_retries=2,  # повтор при сетевых сбоях и перегрузке сервера
        )

    @property
    def model_uri(self) -> str:
        return f"gpt://{self.settings.folder_id}/{self.settings.model}"

    def complete_json(self, system: str, user: str, schema: type[T]) -> T:
        """Отправляет запрос и возвращает ответ модели как объект схемы schema.

        Если ответ не прошёл проверку Pydantic, повторяем запрос один раз.
        При temperature=0 ответы почти детерминированы, поэтому повтор нужен
        редко, но он защищает от случайных сбоев.
        """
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
                temperature=0,  # нужна воспроизводимость, а не креативность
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
