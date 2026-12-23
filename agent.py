import os

from dotenv import load_dotenv
from google import genai

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise ValueError("Set the GEMINI_API_KEY environment variable.")

client = genai.Client(api_key=GEMINI_API_KEY)

MODEL = "gemini-2.5-flash"

SYSTEM_PROMPT = """

You are a data analyst for the provided database.
you answer the question about the store's data by querying its SQL database

# Never make up numbers . Keep answers short and clear.
# If you don't have access just say it don't hallucinate or make up any answer by yourself.

"""


