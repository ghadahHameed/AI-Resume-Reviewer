import os
from functools import lru_cache
from typing import TypeVar

import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import errors
from pydantic import BaseModel, ValidationError

from app.core.config import (
    GEMINI_MODEL_DEFAULT,
    GEMINI_TEMPERATURE,
    GEMINI_TIMEOUT_SECONDS
)
from app.core.exceptions import AIServiceError


SchemaT = TypeVar("SchemaT", bound=BaseModel)


def get_model_name() -> str:
    return os.getenv("GEMINI_MODEL", GEMINI_MODEL_DEFAULT)


@lru_cache(maxsize=1)
def get_client() -> genai.Client:

    # Reads GEMINI_API_KEY from the .env file in the project root.
    load_dotenv()

    if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
        raise AIServiceError("Gemini API key is not configured")

    return genai.Client()


def generate_structured(
    # Plain text, or a list of content parts (e.g. text + image)
    prompt: str | list[dict],
    schema: type[SchemaT],
    system_instruction: str,
    client: genai.Client | None = None,
    temperature: float = GEMINI_TEMPERATURE
) -> SchemaT:

    client = client or get_client()

    try:
        interaction = client.interactions.create(
            model=get_model_name(),
            input=prompt,
            system_instruction=system_instruction,
            generation_config={"temperature": temperature},
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": schema.model_json_schema()
            },
            # Do not keep resume content stored on Google's side.
            store=False,
            timeout=GEMINI_TIMEOUT_SECONDS
        )

    except errors.APIError as e:
        raise AIServiceError(
            f"Gemini request failed (code {e.code})"
        ) from e

    except httpx.TimeoutException as e:
        raise AIServiceError("Gemini request timed out") from e

    except httpx.HTTPError as e:
        raise AIServiceError("Could not reach Gemini") from e

    text = getattr(interaction, "output_text", None)

    if not text:
        raise AIServiceError("Gemini returned an empty response")

    # Structured output guarantees valid JSON, not correct values,
    # so the reply is always validated against our own schema.
    try:
        return schema.model_validate_json(text)

    except ValidationError as e:
        raise AIServiceError("Gemini returned an invalid response") from e
