"""List models available to the configured OpenAI API key."""

import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def main() -> None:
    project_root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(project_root / "backend"))

    from app.core.config import Settings

    settings = Settings()

    if not settings.llm_api_key:
        print("ERROR: LLM_API_KEY is not configured.")
        return

    base_url = settings.llm_api_base_url.rstrip("/")
    parsed_url = urlsplit(base_url)

    if (
        parsed_url.scheme != "https"
        or not parsed_url.hostname
        or parsed_url.username
        or parsed_url.password
        or parsed_url.query
        or parsed_url.fragment
    ):
        print("ERROR: LLM API base URL must be a valid HTTPS URL.")
        return

    url = base_url + "/models"

    request = Request(  # noqa: S310
        url,
        headers={
            "Authorization": f"Bearer {settings.llm_api_key}",
        },
        method="GET",
    )

    try:
        with urlopen(request, timeout=30) as response:  # noqa: S310
            result = json.loads(response.read().decode("utf-8"))

    except HTTPError as exc:
        print(f"API returned HTTP {exc.code}.")
        print("Check your API key and project permissions.")
        exc.close()
        return

    except (URLError, TimeoutError):
        print("Could not connect to the API.")
        return

    except (json.JSONDecodeError, UnicodeDecodeError):
        print("The API returned invalid JSON.")
        return

    if not isinstance(result, dict):
        print("Unexpected models response.")
        return

    models = result.get("data", [])

    if not isinstance(models, list):
        print("Unexpected models response.")
        return

    model_ids = sorted(
        model["id"]
        for model in models
        if isinstance(model, dict) and isinstance(model.get("id"), str)
    )

    print(f"\nModels returned: {len(model_ids)}")
    print("\nAvailable model IDs:")

    for model_id in model_ids:
        print(f"- {model_id}")

    print("\nConfigured LLM model:")
    print(settings.llm_model)

    if settings.llm_model in model_ids:
        print("Configured model appears in the model list.")
    else:
        print("Configured model was NOT found in the model list.")


if __name__ == "__main__":
    main()
