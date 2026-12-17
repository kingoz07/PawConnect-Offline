"""Compare fresh and reused Gemini clients without changing chat or its database."""
from statistics import mean
from time import perf_counter, sleep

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
    try:
        knowledge = (BASE_DIR / "knowledge.md").read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        print("Could not read the shelter guide. No request sent.")
        return
    if not knowledge.strip():
        print("The shelter guide is empty. No request sent.")
        return

    print("Comparing four requests: fresh, reused, reused, fresh.", flush=True)
    print("Same model, question and full guide; no conversation history.")
    print("Uses four Gemini requests if successful; no chat records are saved.")
    print("Fresh = a new client. Reused = the same client across two requests.")
    timings = {"fresh": [], "reused": []}
    reused_client = None
    last_started = 0
    failures = 0
    total_tokens = 0
    try:
        for number, label in enumerate(("fresh", "reused", "reused", "fresh"), 1):
            # Space starts to respect the previously observed free-plan RPM limit.
            sleep(max(0, 4.5 - (perf_counter() - last_started)))
            print(f"\nRequest {number}/4: {label} client...", flush=True)
            started = last_started = perf_counter()
            client = None
            try:
                setup_started = perf_counter()
                if label == "reused" and reused_client is not None:
                    client = reused_client
                else:
                    client = genai.Client(
                        api_key=settings["GEMINI_API_KEY"],
                        http_options={"timeout": 60000, "retry_options": {"attempts": 1}},
                    )
                    if label == "reused":
                        reused_client = client
                setup_ms = (perf_counter() - setup_started) * 1000
                result = client.models.generate_content(
                    model=settings["GEMINI_MODEL"],
                    contents="How old is Luna? Reply in one sentence.",
                    config={
                        "system_instruction": system_prompt(knowledge),
                        "max_output_tokens": 700,
                    },
                )
                # Fresh-client timing includes closing, matching the current app.
                if label == "fresh":
                    client.close()
                    client = None
                seconds = perf_counter() - started
                reply = (result.text or "").strip()
                if not reply:
                    print("No text returned. Stopping the comparison.")
                    break
                timings[label].append(seconds)
                usage = result.usage_metadata
                tokens = usage.total_token_count if usage else None
                total_tokens += tokens or 0
                print(f"Time: {seconds:.2f}s | Client setup: {setup_ms:.1f}ms | Tokens: {tokens}")
                print("Answer:", reply, flush=True)
            except errors.APIError as exc:
                failures += 1
                print(f"Provider HTTP status: {exc.code}. Stopping; no automatic retries.")
                break
            except (httpx.HTTPError, TimeoutError) as exc:
                failures += 1
                print(f"Connection problem: {type(exc).__name__}. Stopping.")
                break
            except Exception as exc:
                failures += 1
                # Never print exception bodies that could contain credentials.
                print(f"Comparison stopped: {type(exc).__name__}.")
                break
            finally:
                if label == "fresh" and client is not None:
                    client.close()
    finally:
        if reused_client is not None:
            reused_client.close()

    print("\nComparison summary:")
    for label, values in timings.items():
        if values:
            print(f"{label.capitalize()} client: {mean(values):.2f}s average ({len(values)} answers)")
        else:
            print(f"{label.capitalize()} client: no successful measurements")
    print(f"Total reported tokens: {total_tokens}")
    complete = all(len(values) == 2 for values in timings.values()) and not failures
    if not complete:
        print("Incomplete comparison; do not conclude which option is faster.")
    print("Two answers per option are a small sample; provider speed varies.")
    print("Check that each answer still correctly says Luna is three years old.")
    print("PawConnect's application code and database were not changed.")


if __name__ == "__main__":
    run_check()
