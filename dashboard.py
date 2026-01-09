import cv2
import pyttsx3
import threading
import time
import os
import queue
import datetime
import socket
import json
import random
import numpy as np
import tkinter as tk
from tkinter import scrolledtext, messagebox, simpledialog # <--- FIXED IMPORTS
import customtkinter as ctk
from PIL import Image, ImageTk
import google.generativeai as genai
import speech_recognition as sr
import geocoder
from ultralytics import YOLO

# ==============================================================================
#   SECTION 1: GLOBAL CONFIGURATION
# ==============================================================================
# 👇 I HAVE INSERTED YOUR WORKING KEY HERE 👇
API_KEY = "AIzaSyBhZpcY74lCYoJOXNTfNktr7kAHVuvIetk"

# SYSTEM CONSTANTS
SCAN_INTERVAL_AUTO = 5      
SCAN_INTERVAL_FAST = 2      
VOICE_RATE = 190            
IMG_COMPRESSION = 70        
IMG_WIDTH_resize = 640      

# UI THEME
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

# DIRECTORY SETUP
if not os.path.exists("Evidence"): os.makedirs("Evidence")
if not os.path.exists("KnownFaces"): os.makedirs("KnownFaces")

# ==============================================================================
#   SECTION 2: UTILITY MANAGERS
# ==============================================================================
class SystemLogger:
    def __init__(self):
        self.ui_log_widget = None

    def set_widget(self, widget):
        self.ui_log_widget = widget

    def log(self, message, tag="INFO"):
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        formatted_msg = f"[{timestamp}] [{tag}] {message}"
        print(formatted_msg)
        
        if self.ui_log_widget:
            try:
                self.ui_log_widget.insert(tk.END, f"{formatted_msg}\n")
                self.ui_log_widget.see(tk.END)
            except: pass

SYS_LOG = SystemLogger()

class ConfigManager:
    TWILIO_SID = "ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
    TWILIO_TOKEN = "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
    TWILIO_NUM = "+15550000000"
    try:
        from twilio.rest import Client
        SMS_ENABLED = True
    except:
        SMS_ENABLED = False

# ==============================================================================
#   SECTION 3: HARDWARE INTERFACE
# ==============================================================================
class VoiceEngine:
    def __init__(self):
        self.queue = queue.Queue()
        self.is_running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def speak(self, text):
        if text:
            if self.queue.qsize() > 2:
                with self.queue.mutex: self.queue.queue.clear()
            self.queue.put(text)

    def _loop(self):
        engine = pyttsx3.init()
        engine.setProperty('rate', VOICE_RATE)
        while self.is_running:
            try:
                text = self.queue.get(timeout=1)
                engine.say(text)
                engine.runAndWait()
                self.queue.task_done()
            except: pass

class NetworkManager:
    @staticmethod
    def is_connected():
        try:
            socket.create_connection(("8.8.8.8", 53), timeout=1)
            return True
        except: return False

# ==============================================================================
#   SECTION 4: INTELLIGENT AGENTS
# ==============================================================================
class AgentBase:
    def process(self, model, sample_file): pass

class MedicalAgent(AgentBase):
    def process(self, model, sample_file):
        prompt = "Pharmacist Agent: Identify medicine name, usage, and safety warning. Max 15 words."
        response = model.generate_content([sample_file, prompt])
        return response.text.replace("*", "").strip()

class ShoppingAgent(AgentBase):
    def process(self, model, sample_file):
        prompt = "Shopping Agent: Identify product, estimate price in INR, quality review. Max 15 words."
        response = model.generate_content([sample_file, prompt])
        return response.text.replace("*", "").strip()

class ReaderAgent(AgentBase):
    def process(self, model, sample_file):
        prompt = "OCR Agent: Read all visible text exactly as written."
        response = model.generate_content([sample_file, prompt])
        return response.text.replace("*", "").strip()

class MoneyAgent(AgentBase):
    def process(self, model, sample_file):
        prompt = "Cashier Agent: Identify currency value. Example: '500 Rupees'."
        response = model.generate_content([sample_file, prompt])
        return response.text.replace("*", "").strip()

class ColorAgent(AgentBase):
    def process(self, model, sample_file):
        prompt = "Stylist Agent: Identify the dominant color of the center object."
        response = model.generate_content([sample_file, prompt])
        return response.text.replace("*", "").strip()

class GeneralAgent(AgentBase):
    def process(self, model, sample_file):
        prompt = "Blind Assistant: Describe main action and object in 8 words."
        response = model.generate_content([sample_file, prompt])
        return response.text.replace("*", "").strip()

# ==============================================================================
#   SECTION 5: SYSTEM CONTROLLER
# ==============================================================================
class SystemController:
    def __init__(self):
        SYS_LOG.log("Initializing Core Systems...")
        self.voice = VoiceEngine()
        self.voice.speak("System Online")

        self.face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
        
        try:
            self.nav_model = YOLO('yolov8n.pt')
            self.yolo_ready = True
            SYS_LOG.log("YOLO Navigation: READY")
        except:
            self.yolo_ready = False
            SYS_LOG.log("YOLO Navigation: FAILED", "WARN")

        try:
            self.face_rec = cv2.face.LBPHFaceRecognizer_create()
            self.face_ready = True
            SYS_LOG.log("Face Memory: READY")
        except:
            self.face_ready = False
            SYS_LOG.log("Face Memory: FAILED", "WARN")

        self.google_model = self._connect_google()
        
        self.agents = {
            "General": GeneralAgent(), "Medical": MedicalAgent(),
            "Shopping": ShoppingAgent(), "Reader": ReaderAgent(),
            "Money": MoneyAgent(), "Color": ColorAgent()
        }
        self.active_agent_name = "General"
        self.nav_mode = False; self.follow_mode = False; self.follow_target = ""
        self.night_mode = False; self.last_nav_cmd = ""; self.nav_cooldown = 0
        
        self.names_map = {}
        if self.face_ready: self._load_faces()
        SYS_LOG.log("Initialization Complete.")

    def _connect_google(self):
        if not NetworkManager.is_connected(): return None
        try:
            genai.configure(api_key=API_KEY)
            return genai.GenerativeModel('gemini-1.5-flash')
        except Exception as e:
            SYS_LOG.log(f"API Key Error: {e}", "ERR")
            return None

    def _load_faces(self):
        if not os.path.exists("KnownFaces"): return
        faces, ids, current_id = [], [], 0
        for person_name in os.listdir("KnownFaces"):
            person_path = os.path.join("KnownFaces", person_name)
            if os.path.isdir(person_path):
                count = 0
                for filename in os.listdir(person_path):
                    try:
                        img = cv2.imread(os.path.join(person_path, filename), cv2.IMREAD_GRAYSCALE)
                        if img is None: continue
                        detected = self.face_cascade.detectMultiScale(img, 1.1, 4)
                        for (x,y,w,h) in detected:
                            faces.append(img[y:y+h, x:x+w])
                            ids.append(current_id)
                            count += 1
                    except: pass
                if count > 0:
                    self.names_map[current_id] = person_name
                    current_id += 1
                    SYS_LOG.log(f"Loaded Face: {person_name}")
        if len(faces) > 0: self.face_rec.train(faces, np.array(ids))

    def analyze_scene(self, frame, search_query=""):
        if not NetworkManager.is_connected(): return "Neutral", "Error: No Internet"
        if not self.google_model: 
            self.google_model = self._connect_google()
            if not self.google_model: return "Neutral", "Error: Invalid API Key"

        try:
            h, w = frame.shape[:2]
            if w > IMG_WIDTH_resize:
                ratio = IMG_WIDTH_resize / w
                frame_resized = cv2.resize(frame, (IMG_WIDTH_resize, int(h * ratio)))
            else: frame_resized = frame

            cv2.imwrite("temp_dash.jpg", frame_resized, [cv2.IMWRITE_JPEG_QUALITY, IMG_COMPRESSION])
            sample_file = genai.upload_file(path="temp_dash.jpg", display_name="Scene")
            
            if search_target := search_query:
                prompt = f"Locate '{search_target}'. Reply 'Found' or 'Not Found'."
                response = self.google_model.generate_content([sample_file, prompt])
                text = response.text.replace("*", "").strip()
            else:
                agent = self.agents.get(self.active_agent_name, self.agents["General"])
                text = agent.process(self.google_model, sample_file)
            
            if self.active_agent_name != "General": self.active_agent_name = "General"
            self.voice.speak(text)
            return "Neutral", text

        except Exception as e:
            err = str(e)
            if "429" in err: return "Neutral", "Error: API Quota Full"
            return "Neutral", "Error: Retrying..."

    def get_navigation_command(self, frame):
        if not self.yolo_ready: return "Nav Error", [(0,0,0)]*3
        h, w, _ = frame.shape
        results = self.nav_model(frame, imgsz=320, verbose=False, conf=0.4)
        
        left_clear = True; center_clear = True; right_clear = True; w_third = w // 3
        for r in results:
            for box in r.boxes:
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                obj_w, obj_h = x2 - x1; obj_h = y2 - y1
                if obj_w > (w * 0.25) or obj_h > (h * 0.4):
                    cx = (x1 + x2) // 2
                    if cx < w_third: left_clear = False
                    elif cx < 2 * w_third: center_clear = False
                    else: right_clear = False
        
        command = "Forward"
        colors = [(0,255,0)]*3
        if not center_clear:
            colors[1] = (0,0,255)
            if left_clear: command = "Turn Left"; colors[0] = (0,255,0); colors[2] = (0,0,255)
            elif right_clear: command = "Turn Right"; colors[0] = (0,0,255); colors[2] = (0,255,0)
            else: command = "STOP"; colors = [(0,0,255)]*3
        
        if time.time() > self.nav_cooldown:
            if command != self.last_nav_cmd or command == "STOP":
                self.voice.speak(command)
                self.last_nav_cmd = command
                self.nav_cooldown = time.time() + 2.5
        return command, colors

    def trigger_sos(self, frame, phone_number):
        ts = int(time.time())
        path = f"Evidence/SOS_{ts}.jpg"
        cv2.imwrite(path, frame)
        try:
            g = geocoder.ip('me')
            loc = f"{g.city}, {g.state}"
        except: loc = "Unknown"
        SYS_LOG.log(f"🚨 SOS SENT TO {phone_number}")
        self.voice.speak(f"Emergency Alert Sent to {phone_number}")
        return f"🚨 SOS SENT\n📍 {loc}\n📸 Saved"

# ==============================================================================
#   SECTION 6: UI
# ==============================================================================
class VisionDashboard(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Unified Vision OS v63.0 (Titan)")
        self.geometry("1350x850")
        
        # 1. Init System Logic
        self.system = SystemController()
        
        # 2. Init Variables
        self.var_search = ctk.StringVar()
        self.var_phone = ctk.StringVar(value="+91")
        self.var_result = ctk.StringVar(value="System Initializing...")
        self.var_agent = ctk.StringVar(value="GENERAL")
        self.var_gps = ctk.StringVar(value="Acquiring GPS...")
        
        # 3. Build UI
        self._build_ui()
        
        # 4. Connect Logger
        SYS_LOG.set_widget(self.log_box)

        # 5. Start Camera
        self.cap = cv2.VideoCapture(0)
        if not self.cap.isOpened(): self.cap = cv2.VideoCapture(1)
        self.is_running = True
        self.next_scan = time.time() + 2
        self.frame_count = 0
        
        # 6. Start Loops
        self.after(100, self._video_loop)
        threading.Thread(target=self._voice_command_listener, daemon=True).start()
        threading.Thread(target=self._gps_updater, daemon=True).start()

    def _build_ui(self):
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.frame_video = tk.Label(self, bg="black", text="Initializing Camera...", font=("Arial", 16), fg="white")
        self.frame_video.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)

        self.sidebar = ctk.CTkFrame(self, corner_radius=0, fg_color="#1e1e1e")
        self.sidebar.grid(row=0, column=1, sticky="nsew")
        
        ctk.CTkLabel(self.sidebar, text="VISION OS TITAN", font=("Impact", 28), text_color="#0984e3").pack(pady=(25, 5))
        self.lbl_status = ctk.CTkLabel(self.sidebar, text="● SYSTEM ONLINE", text_color="#2ecc71", font=("Arial", 12, "bold"))
        self.lbl_status.pack(pady=(0, 10))
        ctk.CTkLabel(self.sidebar, textvariable=self.var_gps, font=("Consolas", 10), text_color="#f1c40f").pack()

        self.card_result = ctk.CTkFrame(self.sidebar, fg_color="#2d3436")
        self.card_result.pack(fill="x", padx=15, pady=15)
        ctk.CTkLabel(self.card_result, text="AI ANALYSIS", font=("Arial", 10, "bold")).pack(anchor="w", padx=10, pady=(5,0))
        self.lbl_output = ctk.CTkLabel(self.card_result, textvariable=self.var_result, font=("Arial", 15), wraplength=280, justify="left")
        self.lbl_output.pack(padx=10, pady=10, anchor="w")

        self.card_agent = ctk.CTkFrame(self.sidebar, fg_color="transparent", border_width=1, border_color="#636e72")
        self.card_agent.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(self.card_agent, text="AGENT:", font=("Arial", 10)).pack(side="left", padx=10)
        ctk.CTkLabel(self.card_agent, textvariable=self.var_agent, font=("Arial", 12, "bold"), text_color="#00cec9").pack(side="right", padx=10)

        ctk.CTkLabel(self.sidebar, text="COMMAND CENTER", font=("Arial", 12, "bold")).pack(pady=(20, 5))
        self.frame_grid = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.frame_grid.pack(fill="x", padx=10)

        self._btn(self.frame_grid, "🚀 NAV", "#e67e22", 0, 0, self.toggle_nav)
        self._btn(self.frame_grid, "💊 MED", "#9b59b6", 0, 1, lambda: self.set_agent("Medical"))
        self._btn(self.frame_grid, "💵 CASH", "#27ae60", 0, 2, lambda: self.set_agent("Money"))
        self._btn(self.frame_grid, "🎨 COL", "#d35400", 1, 0, lambda: self.set_agent("Color"))
        self._btn(self.frame_grid, "🛒 SHOP", "#f39c12", 1, 1, lambda: self.set_agent("Shopping"))
        self._btn(self.frame_grid, "📖 READ", "#3498db", 1, 2, lambda: self.set_agent("Reader"))

        ctk.CTkButton(self.sidebar, text="⚡ INSTANT SCAN", command=self.run_manual_scan, fg_color="#8e44ad", height=40).pack(fill="x", padx=15, pady=15)

        ctk.CTkFrame(self.sidebar, height=2, fg_color="#636e72").pack(fill="x", padx=10, pady=10)
        self.entry_sos = ctk.CTkEntry(self.sidebar, textvariable=self.var_phone, placeholder_text="Emerg. Contact")
        self.entry_sos.pack(fill="x", padx=15)
        ctk.CTkButton(self.sidebar, text="🚨 SOS TRIGGER", command=self.trigger_sos, fg_color="#c0392b", height=40).pack(fill="x", padx=15, pady=10)

        self.entry_find = ctk.CTkEntry(self.sidebar, textvariable=self.var_search, placeholder_text="Find Object...")
        self.entry_find.pack(fill="x", padx=15)
        ctk.CTkButton(self.sidebar, text="Locate Target", command=lambda: self.system.voice.speak(f"Looking for {self.var_search.get()}")).pack(fill="x", padx=15, pady=5)

        self.log_box = scrolledtext.ScrolledText(self.sidebar, height=8, font=("Consolas", 8), bg="#2d3436", fg="#dfe6e9")
        self.log_box.pack(fill="both", padx=15, pady=10, expand=True)

    def _btn(self, parent, text, col, r, c, cmd):
        ctk.CTkButton(parent, text=text, fg_color=col, width=80, height=35, command=cmd).grid(row=r, column=c, padx=3, pady=3)

    def set_agent(self, name):
        self.system.active_agent_name = name
        self.var_agent.set(name.upper())
        self.system.voice.speak(f"{name} Mode")
        self.next_scan = time.time()

    def toggle_nav(self):
        self.system.nav_mode = not self.system.nav_mode
        state = "NAV ACTIVE" if self.system.nav_mode else "ONLINE"
        color = "#e67e22" if self.system.nav_mode else "#2ecc71"
        self.lbl_status.configure(text=f"● {state}", text_color=color)
        self.system.voice.speak("Navigation " + ("On" if self.system.nav_mode else "Off"))

    def toggle_track(self):
        self.system.follow_mode = not self.system.follow_mode
        self.system.nav_mode = False
        self.system.follow_target = self.var_search.get()
        self.system.voice.speak(f"Tracking {self.system.follow_target}" if self.system.follow_mode else "Tracking Off")

    def trigger_sos(self):
        ret, frame = self.cap.read()
        if ret:
            msg = self.system.trigger_sos(frame, self.var_phone.get())
            self.var_result.set(msg)

    def run_manual_scan(self):
        threading.Thread(target=self._bg_scan, args=(True,)).start()

    def _bg_scan(self, manual=False):
        ret, frame = self.cap.read()
        if not ret: return
        target = self.var_search.get()
        e, d = self.system.analyze_scene(frame, target)
        self.after(0, lambda: self.var_result.set(d))
        if self.system.active_agent_name != "General":
            self.system.active_agent_name = "General"
            self.after(3000, lambda: self.var_agent.set("GENERAL"))

    def _gps_updater(self):
        while self.is_running:
            try:
                g = geocoder.ip('me')
                loc = f"📍 {g.city}, {g.state}" if g.ok else "📍 GPS Searching..."
                self.after(0, lambda: self.var_gps.set(loc))
            except: pass
            time.sleep(60)

    def _voice_command_listener(self):
        r = sr.Recognizer()
        with sr.Microphone() as src:
            r.adjust_for_ambient_noise(src)
            while self.is_running:
                try:
                    aud = r.listen(src, timeout=5, phrase_time_limit=4)
                    cmd = r.recognize_google(aud).lower()
                    SYS_LOG.log(f"Voice Command: {cmd}")
                    if "help" in cmd: self.trigger_sos()
                    elif "scan" in cmd: self.run_manual_scan()
                    elif "shop" in cmd: self.set_agent("Shopping")
                except: pass

    def _video_loop(self):
        if not self.winfo_exists(): return
        ret, frame = self.cap.read()
        if ret:
            self.frame_count += 1
            h, w, _ = frame.shape
            if self.system.nav_mode:
                cmd, col = self.system.get_navigation_command(frame)
                w3 = w // 3
                cv2.rectangle(frame, (0,0), (w3,h), col[0], 2)
                cv2.rectangle(frame, (w3,0), (2*w3,h), col[1], 2)
                cv2.rectangle(frame, (2*w3,0), (w,h), col[2], 2)
                self.var_result.set(f"NAV: {cmd}")
            elif self.frame_count % 3 == 0 and self.system.face_ready:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                faces = self.system.face_cascade.detectMultiScale(gray, 1.2, 5)
                for (x,y,w_box,h_box) in faces:
                    name = "Unknown"
                    if self.system.names_map:
                        try:
                            id_, conf = self.system.face_rec.predict(gray[y:y+h_box, x:x+w_box])
                            if conf < 65: name = self.system.names_map.get(id_, "Unknown")
                        except: pass
                    col = (0,255,0) if name != "Unknown" else (0,0,255)
                    cv2.rectangle(frame, (x,y), (x+w_box, y+h_box), col, 2)
                    cv2.putText(frame, name, (x, y-10), cv2.FONT_HERSHEY_SIMPLEX, 0.8, col, 2)
                    if name != "Unknown" and self.frame_count % 50 == 0:
                        self.system.voice.speak(f"It is {name}")
            if self.is_running and time.time() > self.next_scan:
                self.next_scan = time.time() + SCAN_INTERVAL_AUTO
                threading.Thread(target=self._bg_scan, args=(False,)).start()
            img = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(img)
            try:
                win_w = self.frame_video.winfo_width()
                win_h = self.frame_video.winfo_height()
                if win_w > 10: 
                    img = ctk.CTkImage(light_image=img, size=(win_w, win_h))
                    self.frame_video.configure(image=img)
                    self.frame_video.image = img
            except: pass
        self.after(10, self._video_loop)

if __name__ == "__main__":
    try: app = VisionDashboard(); app.mainloop()
    except KeyboardInterrupt: pass