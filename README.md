# Nova Assistant - AI Voice Controlled Assistant

A sleek, modern, web-based voice-controlled virtual assistant with a Python backend and an industry-standard UI. Designed to handle web automation tasks using Playwright and provide seamless voice feedback.

## Features Included

- **Modern UI/UX**: Dark mode by default, tailored with Tailwind CSS and Inter font.
- **Voice Recognition (Speech-to-Text)**: Uses the browser's native Web Speech API.
- **Voice Synthesis (Text-to-Speech)**: The assistant talks back to you dynamically.
- **Interactive Animations**: Pulsing red states for listening and purple glowing spinners for processing.
- **Automated Web Interactions**: 
  - Searches Google.
  - Searches YouTube.
  - Opens general websites.
  - Automated ERP login and scraping via Playwright.

## File Structure

```text
voice_assistant/
├── main.py                # FastAPI backend and Playwright automation
├── requirements.txt       # Python dependencies
├── README.md              # Instructions
└── static/
    ├── index.html         # Main UI
    ├── css/
    │   └── style.css      # Custom animations
    └── js/
        └── app.js         # Frontend Logic (Web Speech API)
```

## How to Run Locally

### 1. Prerequisites
- Python 3.8+ installed.
- A modern browser (Chrome/Edge preferably for the best Web Speech API support).

### 2. Install Dependencies
Open a terminal in the project directory and run:

```bash
pip install -r requirements.txt
```

### 3. Install Playwright Browsers
Playwright requires you to install the browser binaries it will use for automation. Run:

```bash
playwright install chromium
```

### 4. Running the Server
Start the FastAPI server:

```bash
python main.py
```
Or alternatively:
```bash
uvicorn main:app --reload
```

### 5. Using the Assistant
- Open your browser and navigate to: `http://127.0.0.1:8000`
- Click the **Microphone** button at the bottom.
- Depending on your browser, you will need to **allow microphone access** the first time.
- Say one of the supported commands:
  - *"Search artificial intelligence"*
  - *"Search NextJS on YouTube"*
  - *"Open GitHub"*
  - *"Open my ERP and check attendance"*

*Note: The ERP functionality uses a placeholder URL and credentials. To make it work for your specific college, edit `main.py`'s `handle_erp_attendance` function with the exact selectors of your college login portal.*
