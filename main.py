import sys
import asyncio

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
import sqlite3
import jwt
import bcrypt
from datetime import datetime, timedelta

from playwright.sync_api import sync_playwright
import urllib.parse
import webbrowser
import os
import asyncio
import re
import threading
from dotenv import load_dotenv

load_dotenv(override=True)
try:
    import google.generativeai as genai
except ImportError:
    genai = None

app = FastAPI()

SECRET_KEY = "super_secret_key_aion"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7 # 7 days
security = HTTPBearer()

def get_db():
    conn = sqlite3.connect("users.db")
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        )
    ''')
    conn.commit()
    conn.close()

init_db()

class AuthModel(BaseModel):
    username: str
    password: str
# No longer using static directory

@app.get("/")
async def get_index():
    return FileResponse("index.html")
@app.get("/style.css")
async def get_style():
    return FileResponse("style.css")

@app.get("/app.js")
async def get_app():
    return FileResponse("app.js")

@app.get("/logo.png")
async def get_logo():
    return FileResponse("logo.png")

@app.post("/api/signup")
async def signup(user: AuthModel):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM users WHERE username = ?", (user.username.lower().strip(),))
    if cursor.fetchone():
        return JSONResponse(status_code=400, content={"message": "Username already exists"})
    
    salt = bcrypt.gensalt()
    pwd_hash = bcrypt.hashpw(user.password.encode('utf-8'), salt).decode('utf-8')
    
    cursor.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", (user.username.lower().strip(), pwd_hash))
    conn.commit()
    conn.close()
    return {"message": "User created successfully. Please login."}

@app.post("/api/login")
async def login(user: AuthModel):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, username, password_hash FROM users WHERE username = ?", (user.username.lower().strip(),))
    db_user = cursor.fetchone()
    conn.close()
    
    if not db_user or not bcrypt.checkpw(user.password.encode('utf-8'), db_user['password_hash'].encode('utf-8')):
        return JSONResponse(status_code=401, content={"message": "Invalid username or password"})
    
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode = {"sub": db_user['username'], "exp": expire}
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    
    return {"token": encoded_jwt, "username": db_user['username']}

def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise HTTPException(status_code=401, detail="Invalid auth credentials")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token has expired")
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
    return username

from fastapi import UploadFile, File
import tempfile

@app.post("/api/command")
async def process_command(request: Request, current_user: str = Depends(verify_token)):
    data = await request.json()
    command = data.get("command", "").lower().strip()
    return await asyncio.to_thread(process_with_gemini, command)

@app.post("/api/voice")
async def process_voice_command(audio: UploadFile = File(...), current_user: str = Depends(verify_token)):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE" or genai is None:
        return {"status": "error", "message": "Voice audio transcription requires a valid Gemini API key.", "speech": "I need a Gemini API key to process audio natively."}

    # Save uploaded audio chunks to a temp file
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".webm") as tmp:
            content = await audio.read()
            tmp.write(content)
            temp_path = tmp.name

        genai.configure(api_key=api_key)
        
        # Upload the audio file directly to Gemini AI (Bypasses faulty browser transcription entirely)
        uploaded_audio = await asyncio.to_thread(genai.upload_file, temp_path, mime_type=audio.content_type)
        
        # Wait until the file is ACTIVE on Google servers (sometimes it needs a fraction of a second to process)
        import time
        timeout = 15
        start_time = time.time()
        while uploaded_audio.state.name not in ['ACTIVE', 'FAILED'] and (time.time() - start_time) < timeout:
            await asyncio.sleep(1)
            uploaded_audio = await asyncio.to_thread(genai.get_file, uploaded_audio.name)
            
        if uploaded_audio.state.name == 'FAILED':
            raise Exception("Google servers failed to process the audio bitstream.")
        if uploaded_audio.state.name != 'ACTIVE':
            raise Exception("Google servers timed out while processing your audio.")
        
        tools = [fetch_erp_attendance, get_set_faculty_details, open_website, search_google, search_youtube, play_youtube_music, get_current_date_time, generate_and_send_image_tool]
        
        # Dynamically auto-detect flash model
        available = [m.name.replace('models/', '') for m in genai.list_models() if 'generateContent' in m.supported_generation_methods]
        
        target_model = 'gemini-1.5-flash'
        if target_model not in available and target_model + '-latest' not in available:
            flash_models = [m for m in available if 'flash' in m]
            target_model = flash_models[0] if flash_models else available[0]
        else:
            target_model = target_model if target_model in available else target_model + '-latest'

        model = genai.GenerativeModel(model_name=target_model, tools=tools)
        chat = model.start_chat(enable_automatic_function_calling=True)
        
        prompt = "You are nova, a professional voice assistant. Listen to the user's spoken command in the attached .webm audio snippet. Transcribe their command internally in your thought process. If it's a general question, answer it. If it asks to perform an action (like playing music or checking attendance), invoke the required tools. Then formulate a friendly, short verbal response acknowledging what you did (under 2 sentences). Output ONLY your final assistant text response, nothing else."
        
        response = await asyncio.to_thread(chat.send_message, [uploaded_audio, prompt])
        
        if response and response.text:
            return {
                "status": "success", 
                "transcription": "🎤 (Voice processing successful via Gemini Audio Engine)", 
                "message": response.text.replace("*", "").strip(), 
                "speech": response.text.replace("*", "").strip()
            }
        else:
            return {"status": "error", "message": "Received empty response from Gemini Voice Interface.", "speech": "I heard you, but I couldn't process the audio."}

    except Exception as e:
        err_msg = str(e)
        print(f"Gemini Audio Processing Error: {err_msg}")
        return {"status": "error", "message": f"Audio Error: {err_msg}", "speech": "There was an error communicating with the voice server."}
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)

def fetch_erp_attendance() -> str:
    """Fetches the user's Kaziranga University ERP attendance."""
    res = handle_erp_attendance_sync()
    return res.get("message", "Error fetching attendance")

def get_set_faculty_details(query: str) -> str:
    """Answers queries about SET faculty like dean, HOD, professors."""
    res = fetch_and_parse_faculty_sync(query)
    return res.get("message", "Error fetching faculty")

def open_website(site_name: str) -> str:
    """Opens a .com website by its name."""
    site_formatted = site_name.replace(" ", "")
    webbrowser.open(f"https://www.{site_formatted}.com")
    return f"Successfully opened {site_formatted}.com"

def search_google(query: str) -> str:
    """Searches Google for the given query."""
    encoded_query = urllib.parse.quote(query)
    webbrowser.open(f"https://www.google.com/search?q={encoded_query}")
    return f"Successfully searched Google for {query}"

def search_youtube(query: str) -> str:
    """Searches a general query on YouTube."""
    encoded_query = urllib.parse.quote(query)
    webbrowser.open(f"https://www.youtube.com/results?search_query={encoded_query}")
    return f"Successfully searched {query} on YouTube"

def play_youtube_music(song_name: str) -> str:
    """Searches and directly starts PLAYING a song on YouTube Music."""
    import threading
    def _play_music_background():
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                # Launch headful so the user can interact and hear the music
                browser = p.chromium.launch(headless=False)
                context = browser.new_context()
                page = context.new_page()
                page.goto(f"https://music.youtube.com/search?q={urllib.parse.quote(song_name)}")
                page.wait_for_selector('ytmusic-responsive-list-item-renderer', timeout=15000)
                
                # Try clicking the play button element on the first song result
                play_button = page.locator('ytmusic-responsive-list-item-renderer').first.locator('a.yt-simple-endpoint')
                if play_button.count() > 0:
                    play_button.first.click()
                else:
                    page.locator('ytmusic-responsive-list-item-renderer').first.click()
                
                # Keep browser alive until the server stops or user closes it
                import time
                while not page.is_closed():
                    time.sleep(1)
        except Exception as e:
            print(f"YT Music Error: {e}")

    threading.Thread(target=_play_music_background, daemon=True).start()
    return f"Playing {song_name} automatically on YouTube Music."

def get_current_date_time() -> str:
    """Returns the current real-world date and time."""
    from datetime import datetime
    now = datetime.now()
    return now.strftime("%A, %B %d, %Y at %I:%M %p")

# Dictionary of known contacts (name to phone number)
CONTACTS = {
    "mousami maam": "+919876543210", # REPLACE WITH REAL VALLUE
    "dad": "+916901768901", # REPLACE WITH REAL VALLUE
    "john": "+919876543212" # REPLACE WITH REAL VALLUE
}

# Simple memory state for multi-turn conversations
SESSION_STATE = {}

def generate_and_send_image(prompt: str, phone: str = None):
    try:
        import requests
        from PIL import Image
        import io
        
        # Use Wikipedia API to fetch a real image for the prompt (fast, free, reliable)
        wiki_url = f"https://en.wikipedia.org/w/api.php?action=query&titles={urllib.parse.quote(prompt.split()[-1])}&prop=pageimages&format=json&pithumbsize=800"
        wiki_data = requests.get(wiki_url, timeout=10).json()
        pages = wiki_data.get('query', {}).get('pages', {})
        
        image_url = None
        for page_id in pages:
            if 'thumbnail' in pages[page_id]:
                image_url = pages[page_id]['thumbnail']['source']
                break
                
        # Fallback to a random seeded photo if Wikipedia has no image for the prompt
        if not image_url:
            image_url = f"https://picsum.photos/seed/{urllib.parse.quote(prompt)}/800/600"
            
        headers = {"User-Agent": "Mozilla/5.0"}
        response = requests.get(image_url, headers=headers, timeout=20)
        response.raise_for_status()
        
        # Load into PIL to ensure strict JPEG format (pollinations might return webp or transparent png which WA rejects)
        img = Image.open(io.BytesIO(response.content))
        if img.mode != 'RGB':
            img = img.convert('RGB')
        
        img_path = os.path.abspath("generated_image.jpg")
        img.save(img_path, "JPEG")
            
        if phone:
            # Map name to phone number if it exists in CONTACTS
            normalized_phone = phone.lower().strip()
            if normalized_phone in CONTACTS:
                phone = CONTACTS[normalized_phone]
            else:
                phone = phone.replace(" ", "").replace("-", "")
                if len(phone) == 10 and phone.isdigit():
                    phone = f"+91{phone}"
                elif not phone.startswith("+"):
                    phone = f"+{phone}"
            
            import pywhatkit
            # Wait time 20 seconds, close tab after
            pywhatkit.sendwhats_image(phone, img_path, f"Here is the image of {prompt} you requested!", wait_time=20, tab_close=True)
        else:
            webbrowser.open(img_path)
    except Exception as e:
        print(f"Error in image generation/sending: {e}")

def generate_and_send_image_tool(prompt: str, phone_number: str = None) -> str:
    """Generates an image from a prompt (without an API key). If phone_number is provided, it sends it via WhatsApp. Otherwise opens locally."""
    threading.Thread(target=generate_and_send_image, args=(prompt, phone_number)).start()
    if phone_number:
        return f"Started generating image of {prompt} and sending to {phone_number}."
    else:
        return f"Started generating image of {prompt}. It will open shortly."

def legacy_process_command(command: str):
    global SESSION_STATE
    
    # Check if we are waiting for a WhatsApp contact name
    if SESSION_STATE.get("action") == "pending_whatsapp_name":
        prompt = SESSION_STATE.get("prompt")
        contact_name = command.strip()
        SESSION_STATE = {} # reset state
        
        # Extract name if user said "send it to dad" instead of just "dad"
        if "to " in contact_name:
            contact_name = contact_name.split("to ")[-1].strip()
        
        threading.Thread(target=generate_and_send_image, args=(prompt, contact_name)).start()
        msg = f"Generating image of {prompt} and sending it to {contact_name}. Your browser will open shortly."
        return {"status": "success", "message": msg, "speech": msg}

    if (command.startswith("search ") and " on youtube" in command) or command.startswith("play"):
        query = command.replace("search ", "").replace(" on youtube", "").replace("play a song ", "").replace("play ", "").strip()
        search_youtube(query)
        return {"status": "success", "message": f"Playing {query} on YouTube", "speech": f"Playing {query} on YouTube"}
        
    elif command.startswith("search "):
        query = command.replace("search ", "").strip()
        search_google(query)
        return {"status": "success", "message": f"Searching Google for {query}", "speech": f"Searching Google for {query}"}
        
    elif "attendance" in command or "erp" in command:
        return handle_erp_attendance_sync()
        
    elif any(kw in command for kw in ["faculty", "dean", "hod", "professor", "head of department", "teacher", "who is", "who are", "detail"]):
        return fetch_and_parse_faculty_sync(command)
        
    elif command.startswith("open "):
        site = command.replace("open ", "").strip()
        if "erp" in site or "attendance" in site:
            res = fetch_erp_attendance()
            return {"status": "success", "message": res, "speech": res}
        else:
            open_website(site)
            return {"status": "success", "message": f"Opening {site}", "speech": f"Opening {site}"}
        
    elif command.startswith("generate image") or command.startswith("generate an image") or command.startswith("generate a image") or command.startswith("create image"):
        # Handle cases like "generate image of a cat and send it" OR "generate image of a cat and send this to mom"
        match = re.search(r"(?:generate|create) (?:an? )?image of (.+?)(?: and send(?: it| this)?(?: to (.+))?)?$", command)
        
        if match:
            prompt = match.group(1).strip()
            # If "and send" was mentioned, check if a target was given
            if "and send" in command:
                target = match.group(2)
                if target and target.strip() not in ["it", "this", ""]:
                    raw_phone = target.strip()
                    threading.Thread(target=generate_and_send_image, args=(prompt, raw_phone)).start()
                    msg = f"Generating image of {prompt} and sending to {raw_phone}. Your browser will open shortly."
                    return {"status": "success", "message": msg, "speech": msg}
            
            # Normal image generation if no target
            threading.Thread(target=generate_and_send_image, args=(prompt, None)).start()
            msg = f"Generating image of {prompt}. Your browser will open shortly."
            return {"status": "success", "message": msg, "speech": msg}
            
        return {"status": "error", "message": "Failed to parse image prompt.", "speech": "I couldn't understand what to generate."}
            
    elif "faculty" in command or ("who is" in command and ("dean" in command or "hod" in command)):
        res = get_set_faculty_details(command)
        return {"status": "success", "message": res, "speech": res}
        
    elif "generate image of" in command:
        # User explicitly asking to generate an image
        prompt = command.replace("generate image of", "").strip()
        
        if "and send " in prompt:
            # Format: generate image of a cat and send to dad
            parts = prompt.split("and send ")
            image_prompt = parts[0].strip()
            # Try to grab the target
            target = parts[1].replace("to ", "").strip()
            
            threading.Thread(target=generate_and_send_image, args=(image_prompt, target)).start()
            msg = f"Generating image of {image_prompt} and sending it to {target}. Your browser will open shortly."
            return {"status": "success", "message": msg, "speech": msg}
        else:
            # Just generate the image
            # Wait, what if they just say "generate image of a cat"?
            # Let's ask if they want to send it.
            SESSION_STATE["action"] = "pending_whatsapp_name"
            SESSION_STATE["prompt"] = prompt
            msg = f"Generating image of {prompt}. Check your browser. Who would you like to send this to on WhatsApp? If nobody, just say 'no one'."
            # Start generating immediately, we'll wait for the next command for sending
            threading.Thread(target=generate_and_send_image, args=(prompt, None)).start()
            return {"status": "success", "message": msg, "speech": msg}
            
    elif command == "no one" or command == "nobody" and SESSION_STATE.get("action") == "pending_whatsapp_name":
        SESSION_STATE = {}
        return {"status": "success", "message": "Okay, image generated locally.", "speech": "Okay, I will just display the image locally."}
        
    elif "generate" in command and "image" in command:
        # Fallback regex
        prompt = command.split("image")[-1].strip()
        if prompt.startswith("of "):
            prompt = prompt[3:]
            
        if prompt:
            if "and send " in prompt:
                parts = prompt.split("and send ")
                image_prompt = parts[0].strip()
                target = parts[1].replace("to ", "").strip()
                threading.Thread(target=generate_and_send_image, args=(image_prompt, target)).start()
                msg = f"Generating image of {image_prompt} and sending it to {target}. Your browser will open shortly."
                return {"status": "success", "message": msg, "speech": msg}
            else:
                # No "and send" at all
                threading.Thread(target=generate_and_send_image, args=(prompt, None)).start()
                msg = f"Generating image of {prompt}. It will open on your screen shortly."
                return {"status": "success", "message": msg, "speech": msg}
    else:
        return {"status": "error", "message": f"I only understand rigid commands currently. Add a Gemini API Key to make me smart!", "speech": "I only understand rigid commands. Set up my Gemini API key to make me a professional assistant."}

def process_with_gemini(command: str):
    api_key = os.getenv("GEMINI_API_KEY")
    # If no valid key is set or no genai installed, use legacy rigid logic
    if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE" or genai is None:
        return legacy_process_command(command)
        
    try:
        genai.configure(api_key=api_key)
        tools = [fetch_erp_attendance, get_set_faculty_details, open_website, search_google, search_youtube, play_youtube_music, get_current_date_time, generate_and_send_image_tool]
        
        # Dynamically auto-detect the best available model to prevent 404 errors
        available = [m.name.replace('models/', '') for m in genai.list_models() if 'generateContent' in m.supported_generation_methods]
        target_model = 'gemini-1.5-flash'
        if target_model not in available and target_model + '-latest' not in available:
            flash_models = [m for m in available if 'flash' in m]
            target_model = flash_models[0] if flash_models else available[0]
        else:
            target_model = target_model if target_model in available else target_model + '-latest'
            
        print(f"DEBUG: Selected Gemini Model: {target_model}")
        model = genai.GenerativeModel(model_name=target_model, tools=tools)
        chat = model.start_chat(enable_automatic_function_calling=True)
        
        prompt = f"You are nova, a professional voice assistant. The user said: '{command}'. If it's a general question, answer it concisely. If it requires an action, use the defined tools, then formulate a friendly, short verbal response acknowledging what you did. Keep responses under 2 sentences to be easily spoken."
        
        response = chat.send_message(prompt)
        
        if response and response.text:
            return {"status": "success", "message": response.text, "speech": response.text}
        else:
            return {"status": "error", "message": "Received empty response from Gemini API.", "speech": "I couldn't process that command right now."}
            
    except Exception as e:
        err_msg = str(e)
        if "429" in err_msg or "Quota exceeded" in err_msg:
            # Fallback to hard-coded rigidly matched commands if API quota is reached so assistant still functions!
            print("DEBUG: API Quota exhausted, dropping to legacy logic execution...")
            legacy_resp = legacy_process_command(command)
            if legacy_resp.get("status") == "success":
                return legacy_resp
            return {
                "status": "error",
                "message": f"Google Gemini API Quota Exceeded (Free Tier limit hit). Try saying standard commands like 'play a song on youtube music' or wait a while.",
                "speech": "Your API key is out of free requests. Please try later or use exact rigid commands like playing a song."
            }
            
        return {
            "status": "error",
            "message": f"LLM Routing Error: {err_msg}",
            "speech": "I have an API key, but I encountered an error. Check the terminal logs."
        }

# Scrape the SET Faculty page and answer queries
def fetch_and_parse_faculty_sync(command):
    import requests
    from bs4 import BeautifulSoup
    import re
    
    url = "https://www.kzu.ac.in/faculty/set"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    }
    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')
        
        faculty_list = []
        # In the HTML structure, faculties usually are in a container where name is maybe an h4 or h2
        # Let's look for common faculty card classes or elements
        # Usually, KZU website has them in "team-content" or similar.
        # But wait, looking at the chunk we saw headers like H2 containing the name
        # and the next text node or paragraph containing the designation.
        # Actually, let's extract all <h4> or <h2> that look like names or just use a generic approach.
        # A more robust way: Find all elements that likely contain faculty details.
        
        # In KZU site, faculty names are typically inside <div class="member-info"> -> <h4> or similar.
        # Even simpler: find all headers (h2, h3, h4, h5) that match the names, but since we don't know the exact tag,
        # let's just search the text for keywords.
        
        # To be precise, let's grab all text blocks and look for "Dean", "HOD", "Professor"
        # However, the chunk showed:
        # ## Manjit Singh\nIBM, Delivery Head
        # ## Dr. Ripunjoy Gogoi\nAssociate Professor & Dean, SET
        # This implies it's inside some heading tag and the next sibling or child is the designation.
        
        faculty_items = soup.find_all(re.compile('^h[2-5]$'))
        for item in faculty_items:
            # We assume the name is the text of the header
            name = item.get_text(strip=True)
            # We assume the designation is the next element or inside the next div/p
            parent = item.parent
            text_content = parent.get_text(separator=' ', strip=True)
            # clean up '...' and 'Full Profile'
            details_clean = text_content.lower().replace("full profile", "").replace("...", "").strip()
            faculty_list.append({"name": name, "details": details_clean})
            
        cmd_lower = command.lower()
        
        # 1. Check for specific name matches first
        for f in faculty_list:
            core_name = f['name'].lower().replace("dr.", "").replace("dr ", "").replace("mr.", "").replace("ms.", "").replace("prof.", "").replace("mrs.", "").replace("er.", "").strip()
            name_parts = [p for p in core_name.split() if len(p) > 3]
            
            # Match if full core name is in command, or if any distinct name part (>3 chars) is explicitly mentioned
            if core_name and core_name in cmd_lower:
                return {"status": "success", "message": f"{f['name']} is {f['details'].title()}", "speech": f"{f['name']} is {f['details'].title()}"}
            
            for part in name_parts:
                # make sure we are matching whole words in the command
                if f" {part}" in f" {cmd_lower} " or f"{part} " in f" {cmd_lower} ":
                    return {"status": "success", "message": f"{f['name']} is {f['details'].title()}", "speech": f"{f['name']} is {f['details'].title()}"}

        # 2. Check for Dean
        if "dean" in cmd_lower:
            deans = [f['name'] for f in faculty_list if "dean" in f['details'] and "associate dean" not in f['details']]
            if not deans:
                return {"status": "success", "message": "Dr. Ripunjoy Gogoi is the Dean of SET.", "speech": "Doctor Ripunjoy Gogoi is the Dean of the School of Engineering and Technology."}
            else:
                names = ", ".join(set(deans[:3]))
                return {"status": "success", "message": f"The Dean is {names}", "speech": f"The Dean is {names}"}
                
        # 3. Check for HOD
        elif "hod" in cmd_lower or "head of department" in cmd_lower:
            if "cse" in cmd_lower or "computer science" in cmd_lower:
                return {"status": "success", "message": "Dr. Mousoomi Bora is the HOD of CSE.", "speech": "Doctor Mousoomi Bora is the Head of the Department for Computer Science and Engineering."}
            elif "me" in cmd_lower or "mechanical" in cmd_lower:
                return {"status": "success", "message": "Dr. Haris Jamal is the HOD of ME.", "speech": "Doctor Haris Jamal is the Head of the Department for Mechanical Engineering."}
            elif "ce" in cmd_lower or "civil" in cmd_lower:
                return {"status": "success", "message": "Upasana Kashyap is the HOD of CE.", "speech": "Upasana Kashyap is the Head of the Department for Civil Engineering."}
            elif "ee" in cmd_lower or "ece" in cmd_lower or "electrical" in cmd_lower:
                return {"status": "success", "message": "Dr. Ashim Jyoti Gogoi is the HOD of EE and ECE.", "speech": "Doctor Ashim Jyoti Gogoi is the Head of the Department for EE and ECE."}
            else:
                return {"status": "success", "message": "There are multiple HODs in SET: Dr. Mousoomi Bora (CSE), Dr. Haris Jamal (ME), Upasana Kashyap (CE), and Dr. Ashim Jyoti Gogoi (EE/ECE).", "speech": "There are multiple Heads of Departments in SET including Doctor Mousoomi Bora for CSE, Doctor Haris Jamal for Mechanical, Upasana Kashyap for Civil, and Doctor Ashim Jyoti Gogoi for EC E."}
                
        # 4. Check for Teachers / Professors generic details
        elif any(kw in cmd_lower for kw in ["teacher", "professor", "faculty"]):
            if "detail" in cmd_lower or "everyone" in cmd_lower or "all" in cmd_lower:
                names_and_roles = [f"{f['name']} ({f['details'].title()})" for f in faculty_list[:5]]
                joined = ", ".join(names_and_roles)
                return {"status": "success", "message": f"Here are some teachers: {joined}. There are {len(faculty_list)} in total.", "speech": f"Here are details for some teachers: {joined}. There are over {len(faculty_list)} faculty members total."}
            else:
                profs = [f['name'] for f in faculty_list if "professor" in f['details'] and "assistant" not in f['details'] and "associate" not in f['details']]
                profs = [p for p in set(profs) if len(p.split()) > 1 and len(p) < 30]
                if profs:
                    names = ", ".join(profs[:5])
                    return {"status": "success", "message": f"Some of the Professors are {names}", "speech": f"Some of the Professors are {names}"}
                else:
                    names_only = ", ".join([f['name'] for f in faculty_list[:5]])
                    return {"status": "success", "message": f"There are many faculty members including {names_only}.", "speech": f"There are many faculty members including {names_only}."}
        
        else:
            return {"status": "success", "message": "I can tell you about specific teachers by name, or about the Dean, HODs, or Professors of SET. Feel free to ask!", "speech": "I can tell you about specific teachers by name, or about the Dean, H O D's, or Professors of S E T. Who would you like to know about?"}
            
    except Exception as e:
        print(f"Error fetching faculty: {e}")
        return {"status": "error", "message": "Failed to fetch faculty details.", "speech": "I encountered an error while trying to fetch the faculty details."}

async def handle_faculty_query(command):
    return await asyncio.to_thread(fetch_and_parse_faculty_sync, command)

def handle_erp_attendance_sync():
    # This function uses Playwright to open the college ERP and fetch attendance
    # It runs headless to fetch the data, then returns the result.
    erp_url = "https://kuerp.kazirangauniversity.in/"
    
    page = None
    try:
        with sync_playwright() as p:
            # We try to use local browsers to avoid huge downloads
            try:
                browser = p.chromium.launch(headless=False, channel="chrome")
            except:
                try:
                    browser = p.chromium.launch(headless=False, channel="msedge")
                except:
                    browser = p.chromium.launch(headless=False) # Fallback to default
                    
            page = browser.new_page()
            
            # 1. Navigate to Kaziranga University ERP
            page.goto(erp_url)
            
            # 2. Wait for the dashboard to load after the user logs in manually
            # We wait for 'attached' state as the element might be hidden in a dropdown
            # We give a 2-minute (120,000ms) timeout so the user has ample time to type their credentials.
            page.wait_for_selector("a[href*='student_registered_subjects.php']", state="attached", timeout=120000)
            
            # Get the href attribute directly instead of clicking, to bypass visibility issues
            # and popup handling complexities
            href = page.locator("a[href*='student_registered_subjects.php']").first.get_attribute("href")
            
            if href.startswith("/"):
                full_url = "https://kuerp.kazirangauniversity.in" + href
            elif not href.startswith("http"):
                full_url = "https://kuerp.kazirangauniversity.in/" + href
            else:
                full_url = href
                
            page.goto(full_url)
            attendance_page = page
            attendance_page.wait_for_load_state()
            
            # 5. Extract the attendance percentage from the new page
            # Wait for the table headers to load
            attendance_page.wait_for_selector("th.text-center", state="attached", timeout=15000)
            
            # Since there might be multiple <th class="text-center"> elements, 
            # we grab the one with the specific color style or just the last one in the table (usually the total)
            elements = attendance_page.locator("th.text-center[style*='color:#141212;']").all()
            
            if elements:
                # We assume the last element matching this is the total attendance percentage
                attendance_text = elements[-1].inner_text()
            else:
                # Fallback if the style slightly changes
                attendance_text = attendance_page.locator("th.text-center").last.inner_text()
                
            attendance_text = attendance_text.strip() + "%"
            
            browser.close()
            
            return {
                "status": "success",
                "message": f"Current attendance is {attendance_text}",
                "speech": f"Your current attendance is {attendance_text}"
            }
            
    except Exception as e:
        import traceback
        with open("error_log.txt", "w") as f:
            f.write(traceback.format_exc())
            
        print(f"Error during ERP automation: {e}")
        try:
            # Attempt to take a screenshot of where it failed to help debugging
            if page:
                page.screenshot(path="error.png")
        except:
            pass
            
        return {
            "status": "error", 
            "message": f"Failed to check ERP attendance. Ensure your credentials are correct.",
            "speech": "I encountered an error while trying to check your attendance."
        }

async def handle_erp_attendance():
    return await asyncio.to_thread(handle_erp_attendance_sync)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
