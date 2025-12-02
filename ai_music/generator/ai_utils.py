import requests
import os

# Example: using an external AI API (like OpenAI or Hugging Face)
# Replace with your actual endpoint and API key

AI_API_URL = "https://api.example.com/analyze"
AI_API_KEY = os.getenv("AI_API_KEY")  # store your key in environment variables

def run_ai_analysis(audio_file):
    """
    Send an uploaded audio file to an AI service for analysis.
    Returns feedback text (suggestions, constructive criticism).
    """

    # Open the file in binary mode
    with open(audio_file.path, "rb") as f:
        files = {"file": f}
        headers = {"Authorization": f"Bearer {AI_API_KEY}"}

        try:
            response = requests.post(AI_API_URL, headers=headers, files=files)
            response.raise_for_status()
        except requests.RequestException as e:
            # Fallback if API fails
            return f"AI analysis failed: {e}"

    data = response.json()

    # Assume API returns JSON like: {"feedback": "Your track has strong rhythm..."}
    return data.get("feedback", "No feedback available.")