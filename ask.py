"""Sanity check: ask the assistant a question against the store and print answer + citations."""
import os
import sys

from dotenv import load_dotenv
from google import genai
from google.genai import types

import store

SYSTEM_PROMPT = """You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply."""

load_dotenv()
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
st = store.get_or_create_store(client, os.environ.get("STORE_NAME", "support-kb"))
question = " ".join(sys.argv[1:]) or "How do I add a YouTube video?"
# The File Search tool lets the model retrieve chunks from the store and ground its answer.
resp = client.models.generate_content(
    model=os.environ.get("MODEL", "gemini-2.5-flash"),
    contents=question,
    config=types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        tools=[types.Tool(file_search=types.FileSearch(file_search_store_names=[st.name]))],
    ),
)
print(resp.text)
# Grounding metadata lists which stored documents the answer was drawn from.
gm = resp.candidates[0].grounding_metadata
if gm and gm.grounding_chunks:
    print("\nSources:")
    for c in gm.grounding_chunks:
        print(" -", c.retrieved_context.title)
