from dotenv import dotenv_values
from google import genai

settings = dotenv_values(".env")

with genai.Client(
    api_key=settings["GEMINI_API_KEY"],
    http_options={"timeout": 20000},
) as client:
    response = client.models.generate_content(
        model=settings["GEMINI_MODEL"],
        contents="Reply with exactly: PawConnect connection successful.",
    )

print(response.text or "Gemini returned no text.")