import os
import sys
from dotenv import load_dotenv

load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")
print(f"API_KEY: '{api_key}'")

try:
    import google.generativeai as genai
    print("GenAI Import: Success")
except Exception as e:
    print(f"GenAI Import: Failed - {e}")
