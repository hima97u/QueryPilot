import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import APIError, ServerError
from sqlalchemy.exc import SQLAlchemyError

from style import (
    prompt_user,
    show_answer,
    show_error,
    show_goodbye,
    show_query,
    show_welcome,
    thinking,
)
from tools import DATABASE_DIALECT, TOOLS, TOOL_FUNCTIONS

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise ValueError("Set the GEMINI_API_KEY environment variable.")

client = genai.Client(api_key=GEMINI_API_KEY)

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
MODEL_FALLBACKS = ("gemini-3.5-flash-lite",)

SYSTEM_PROMPT = f"""

You are a data analyst for the store database. The active SQL dialect is
{DATABASE_DIALECT}. Use the provided tools to inspect the schema and query the
database using syntax supported by that dialect. Never invent or estimate
database values.

If a query fails, use the returned error to correct it or explain that you
could not retrieve the requested information. Keep answers short and clear.

"""




def generate_response(contents):
    """Generate one Gemini response with retries and a compatible fallback model."""
    models_to_try = [MODEL]
    models_to_try.extend(
        fallback for fallback in MODEL_FALLBACKS if fallback not in models_to_try
    )

    last_error = None
    for model in models_to_try:
        for attempt in range(3):
            try:
                with thinking():
                    return client.models.generate_content(
                        model=model,
                        contents=contents,
                        config=types.GenerateContentConfig(
                            system_instruction=SYSTEM_PROMPT,
                            temperature=0.2,
                            max_output_tokens=4096,
                            tools=TOOLS,
                        ),
                    )
            except (APIError, ServerError) as error:
                last_error = error
                status_code = getattr(error, "code", None)
                if status_code not in {429, 503}:
                    raise
                if attempt < 2:
                    time.sleep(2**attempt)

    raise RuntimeError(
        "Gemini is temporarily unavailable. Try again later."
    ) from last_error


def run_agent(messages):
    """Run the database agent until Gemini returns a final text answer."""
    contents = [messages] if isinstance(messages, str) else list(messages)

    for _ in range(8):
        response = generate_response(contents)
        function_calls = response.function_calls

        if not function_calls:
            if not response.text:
                raise RuntimeError("Gemini returned neither text nor a tool call.")
            return response.text

        if not response.candidates or not response.candidates[0].content:
            raise RuntimeError(
                "Gemini returned a tool call without conversation content."
            )
        contents.append(response.candidates[0].content)

        function_response_parts = []
        for function_call in function_calls:
            if not function_call.name:
                raise RuntimeError("Gemini returned a tool call without a name.")

            if function_call.name == "run_query":
                show_query((function_call.args or {}).get("query", ""))

            tool_function = TOOL_FUNCTIONS.get(function_call.name)
            if tool_function is None:
                result = {"error": f"Unknown tool: {function_call.name}"}
            else:
                try:
                    result = tool_function(**(function_call.args or {}))
                except (SQLAlchemyError, TypeError, ValueError) as error:
                    result = {"error": str(error)}

            function_response_parts.append(
                types.Part.from_function_response(
                    name=function_call.name,
                    response={"result": result},
                    id=function_call.id,
                )
            )

        contents.append(types.Content(role="user", parts=function_response_parts))

    raise RuntimeError("Gemini exceeded the maximum number of database tool turns.")


def main():
    """Run an interactive terminal chat that keeps follow-up context."""
    # Keep the Gemini conversation here so follow-up questions retain context.
    conversation = []

    show_welcome()
    while True:
        try:
            question = prompt_user().strip()
        except (EOFError, KeyboardInterrupt):
            show_goodbye()
            break

        if not question:
            continue
        if question.lower() in {"exit", "quit"}:
            show_goodbye()
            break

        conversation.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=question)],
            )
        )

        try:
            answer = run_agent(conversation)
        except (
            APIError,
            ServerError,
            RuntimeError,
            SQLAlchemyError,
            ValueError,
        ) as error:
            show_error(error)
            conversation.pop()
            continue

        show_answer(answer)
        conversation.append(
            types.Content(
                role="model",
                parts=[types.Part.from_text(text=answer)],
            )
        )


if __name__ == "__main__":
    main()