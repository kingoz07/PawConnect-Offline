"""Diagnose one full chat request without the browser or session history."""
from time import perf_counter

import httpx
from dotenv import dotenv_values
from google import genai
from google.genai import errors

from main import BASE_DIR, system_prompt


def run_check():
    settings = dotenv_values(BASE_DIR / ".env")
    if not settings.get("GEMINI_API_KEY") or not settings.get("GEMINI_MODEL"):
        print("Configuration missing. No request sent.")
        return
    knowledge = (BASE_DIR / "knowledge.md").read_text(encoding="utf-8-sig")
    print("Testing the full shelter guide with no conversation history.", flush=True)
    print("This diagnostic allows a 60-second HTTP timeout; the app is unchanged.", flush=True)
    started = perf_counter()
    try:
        with genai.Client(
            api_key=settings["GEMINI_API_KEY"],
            http_options={"timeout": 60000, "retry_options": {"attempts": 1}},
        ) as client:
            result = client.models.generate_content(
                model=settings["GEMINI_MODEL"],
                contents=[genai.types.Content(
                    role="user", parts=[genai.types.Part(text="Tell me about Luna.")]
                )],
                config={"system_instruction": system_prompt(knowledge), "max_output_tokens": 700},
            )
        print("Result:", result.text or "No text returned.")
        if result.usage_metadata:
            print("Total tokens:", result.usage_metadata.total_token_count)
    except errors.APIError as exc:
        print("Provider HTTP status:", exc.code)
    except (httpx.TimeoutException, TimeoutError) as exc:
        print("Timeout category:", type(exc).__name__)
    except Exception as exc:
        # Print only the exception class, never credentials or request details.
        print("Error category:", type(exc).__name__)
    finally:
        print(f"Elapsed: {perf_counter() - started:.1f} seconds")


if __name__ == "__main__":
    run_check()
