import os
import sqlite3
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import ServerError

from tools import TOOLS, TOOL_FUNCTIONS

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise ValueError("Set the GEMINI_API_KEY environment variable.")

client = genai.Client(api_key=GEMINI_API_KEY)

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

SYSTEM_PROMPT = """

You are a data analyst for the store's SQLite database. Use the provided tools
to inspect the schema and query the database before answering questions about
its data. Never invent or estimate database values.

If a query fails, use the returned error to correct it or explain that you
could not retrieve the requested information. Keep answers short and clear.

"""

question = "How many customers do we have?"


def generate_response(contents):
    attempts = 0
    while True:
        try:
            return client.models.generate_content(
                model=MODEL,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    temperature=0.2,
                    max_output_tokens=512,
                    tools=TOOLS,
                ),
            )
        except ServerError as error:
            if error.code != 503 or attempts >= 2:
                raise
            attempts += 1
            time.sleep(2**attempts)


contents = [question]
for _ in range(8):
    response = generate_response(contents)
    function_calls = response.function_calls

    if not function_calls:
        if not response.text:
            raise RuntimeError("Gemini returned neither text nor a tool call.")
        print(response.text)
        break

    if not response.candidates or not response.candidates[0].content:
        raise RuntimeError("Gemini returned a tool call without conversation content.")
    contents.append(response.candidates[0].content)

    function_response_parts = []
    for function_call in function_calls:
        if not function_call.name:
            raise RuntimeError("Gemini returned a tool call without a function name.")

        tool_function = TOOL_FUNCTIONS.get(function_call.name)
        if tool_function is None:
            raise ValueError(f"Gemini requested an unknown tool: {function_call.name}")

        try:
            result = tool_function(**(function_call.args or {}))
        except (sqlite3.Error, TypeError, ValueError) as error:
            result = {"error": str(error)}

        function_response_parts.append(
            types.Part.from_function_response(
                name=function_call.name,
                response={"result": result},
                id=function_call.id,
            )
        )

    contents.append(types.Content(role="user", parts=function_response_parts))
else:
    raise RuntimeError("Gemini exceeded the maximum number of database tool turns.")
