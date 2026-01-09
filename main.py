import cv2
import pyttsx3
import time
import threading
import google.generativeai as genai

# ==========================================
# 1. CONFIGURATION
# ==========================================
API_KEY = "AIzaSyBpdriLY0GAFRry6fuiR2BG3ECdAVLon4g"

# Interval: How often to send to Google? (Seconds)
# Don't make this lower than 3 or it might lag.
SCAN_INTERVAL = 4 

# ==========================================
# 2. AUTO-CONNECT TO GOOGLE (FIXES 404 ERROR)
# ==========================================
print("🧠 Connecting to Smart Brain...")
genai.configure(api_key=API_KEY)

# Auto-find the correct model name for your account
found_model_name = None
try:
    # Check all available models
    for m in genai.list_models():
        if 'generateContent' in m.supported_generation_methods:
            if 'flash' in m.name: # Prefer fast Flash model
                found_model_name = m.name
                break
    
    # Fallback if Flash not found
    if not found_model_name:
         for m in genai.list_models():
            if 'generateContent' in m.supported_generation_methods:
                found_model_name = m.name
                break

    if found_model_name:
        print(f"✅ CONNECTED TO: {found_model_name}")
        model = genai.GenerativeModel(found_model_name)
    else:
        print("❌ Error: No models found. Check API Key.")
        model = None

except Exception as e:
    print(f"❌ Connection Error: {e}")
    model = None

# ==========================================
# 3. ROBUST VOICE FUNCTION (FIXES CRASH)
# ==========================================
def speak(text):
    print(f"🗣️: {text}")
    
    # We define the voice function inside a thread to be safe
    def run_voice():
        try:
            # We initialize a NEW engine every time to prevent "loop already started" errors
            # This is less efficient but much more stable for this specific script
            temp_engine = pyttsx3.init()
            temp_engine.setProperty('rate', 160)
            temp_engine.say(text)
            temp_engine.runAndWait()
        except:
            pass # Ignore voice errors if they happen

    threading.Thread(target=run_voice).start()

# ==========================================
# 4. BACKGROUND ANALYZER (LIVE PROCESS)
# ==========================================
current_frame = None
is_analyzing = False
last_result_text = "Waiting for analysis..."

def background_analysis_loop():
    global current_frame, is_analyzing, last_result_text
    
    while True:
        # Check if we have a frame and model is ready
        if current_frame is not None and model is not None:
            is_analyzing = True
            
            try:
                # 1. Save Image
                cv2.imwrite("live_view.jpg", current_frame)
                
                # 2. Upload to Google
                sample_file = genai.upload_file(path="live_view.jpg", display_name="Live View")
                
                # 3. Prompt for Continuous Blind Assist
                # We ask it to be brief so it finishes speaking before the next scan
                prompt = """
                You are a real-time vision assistant for a blind person.
                Describe what is in the camera view right now.
                - If you see Text, read it.
                - If you see Money, say the value.
                - If you see a person, describe their action.
                - Keep it under 10 words.
                """
                
                response = model.generate_content([sample_file, prompt])
                result = response.text.replace("*", "")
                
                last_result_text = result
                speak(result)

            except Exception as e:
                print(f"Analysis Error: {e}")
            
            finally:
                is_analyzing = False
                
        # Wait for X seconds before next scan
        time.sleep(SCAN_INTERVAL)

# Start the background thread
if model:
    t = threading.Thread(target=background_analysis_loop)
    t.daemon = True # Kills thread when app closes
    t.start()

# ==========================================
# 5. MAIN VIDEO LOOP
# ==========================================
cap = cv2.VideoCapture(0)

print("✅ LIVE SYSTEM READY!")
print("   - No buttons to press.")
print("   - Just point the camera.")
print(f"   - Updates every {SCAN_INTERVAL} seconds.")

while True:
    ret, frame = cap.read()
    if not ret: break

    # Update the global frame for the background thread
    current_frame = frame

    # VISUALS ON SCREEN
    height, width, _ = frame.shape
    
    # Draw status box
    cv2.rectangle(frame, (0, 0), (width, 80), (0, 0, 0), -1)
    
    # Show "Scanning" indicator
    if is_analyzing:
        cv2.circle(frame, (30, 40), 10, (0, 0, 255), -1) # Red Dot
        cv2.putText(frame, "Scanning...", (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    else:
        cv2.circle(frame, (30, 40), 10, (0, 255, 0), -1) # Green Dot
        cv2.putText(frame, "Ready", (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

    # Show Last Text
    cv2.putText(frame, last_result_text, (20, height - 30), 
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2, cv2.LINE_AA)

    cv2.imshow("Blind Assist Live", frame)

    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()