"""Gemini-backed database chat."""

import os
import time
from urllib.parse import quote

import httpx2
from google import genai
from google.genai import types
from google.genai.errors import APIError, ServerError
from sqlalchemy.exc import SQLAlchemyError

from querypilot.style import (
    prompt_user,
    show_answer,
    show_error,
    show_goodbye,
    show_query,
    show_welcome,
    thinking,
)

DEFAULT_MODEL = "gemini-3.5-flash-lite"
MODEL_FALLBACKS = ("gemini-3.5-flash-lite",)


class QueryAgent:
    def __init__(self, api_key: str, database) -> None:
        self.client = genai.Client(api_key=api_key)
        self.database = database
        self.model = os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
        self._secrets = (api_key, database.url.password)
        self.tools = database.tool_definitions()
        self.tool_functions = database.tool_functions()
        self.system_prompt = (
            "You are a data analyst. The active SQL dialect is "
            f"{database.dialect}. Use the provided tools to inspect the schema and "
            "query the database using syntax supported by that dialect. Never "
            "invent or estimate database values. If a query fails, correct it or "
            "explain that you could not retrieve the requested information. Keep "
            "answers short and clear."
        )

    def generate_response(self, contents):
        models_to_try = [self.model]
        models_to_try.extend(
            model for model in MODEL_FALLBACKS if model not in models_to_try
        )
        last_error = None
        for model in models_to_try:
            for attempt in range(3):
                try:
                    with thinking():
                        return self.client.models.generate_content(
                            model=model,
                            contents=contents,
                            config=types.GenerateContentConfig(
                                system_instruction=self.system_prompt,
                                temperature=0.2,
                                max_output_tokens=4096,
                                tools=self.tools,
                            ),
                        )
                except (APIError, ServerError) as error:
                    last_error = error
                    status_code = getattr(error, "code", None)
                    if status_code not in {429, 503}:
                        raise
                    if attempt < 2:
                        time.sleep(2**attempt)
                except httpx2.HTTPError as error:
                    raise RuntimeError(
                        "Could not reach the Gemini API. Check your network and try again."
                    ) from error
        raise RuntimeError(
            "Gemini is temporarily unavailable. Try again later."
        ) from last_error

    def run(self, messages):
        contents = [messages] if isinstance(messages, str) else list(messages)
        for _ in range(8):
            response = self.generate_response(contents)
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
                    query = (function_call.args or {}).get("query", "")
                    if isinstance(query, str):
                        show_query(self._redact(query))
                tool_function = self.tool_functions.get(function_call.name)
                if tool_function is None:
                    result = {"error": f"Unknown tool: {function_call.name}"}
                else:
                    try:
                        result = tool_function(**(function_call.args or {}))
                    except (SQLAlchemyError, TypeError, ValueError) as error:
                        result = {"error": self._redact(str(error))}
                function_response_parts.append(
                    types.Part.from_function_response(
                        name=function_call.name,
                        response={"result": result},
                        id=function_call.id,
                    )
                )
            contents.append(types.Content(role="user", parts=function_response_parts))
        raise RuntimeError("Gemini exceeded the maximum number of database tool turns.")

    def _redact(self, value: str) -> str:
        for secret in self._secrets:
            if secret:
                value = value.replace(secret, "[redacted]")
                value = value.replace(quote(secret, safe=""), "[redacted]")
        return value


def run_chat(api_key: str, database) -> None:
    agent = QueryAgent(api_key, database)
    conversation = []
    show_welcome()
    while True:
        try:
            question = prompt_user().strip()
        except (EOFError, KeyboardInterrupt):
            show_goodbye()
            return
        if not question:
            continue
        if question.lower() in {"exit", "quit"}:
            show_goodbye()
            return
        conversation.append(
            types.Content(role="user", parts=[types.Part.from_text(text=question)])
        )
        try:
            answer = agent.run(conversation)
        except (
            APIError,
            ServerError,
            RuntimeError,
            SQLAlchemyError,
            ValueError,
        ) as error:
            show_error(agent._redact(str(error)))
            conversation.pop()
            continue
        show_answer(agent._redact(answer))
        conversation.append(
            types.Content(role="model", parts=[types.Part.from_text(text=answer)])
        )
