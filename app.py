import streamlit as st
import os
import time
import re
import base64
import json
from aura_engine import AuraEngine
from safe_executor import SafeExecutor

# --- Page Configuration & CSS ---
st.set_page_config(page_title="Aura Co-Pilot", layout="wide", page_icon="🤖")
st.markdown("""<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap');
    /* --- Main App Styling --- */
    body { font-family: 'Inter', sans-serif; }
    .stApp { background-color: #1E1E1E; color: #FFFFFF; }
    header, footer { visibility: hidden !important; }

    /* --- ChatGPT-like Layout --- */
    .chat-container {
        max-width: 800px;
        margin: auto;
        padding-bottom: 5rem; /* Space for chat input */
    }
    .stChatInputContainer {
        background: linear-gradient(180deg, rgba(30,30,30,0) 0%, #1E1E1E 100%);
        border-top: none;
    }

    /* --- Chat Message Styling --- */
    .chat-message { display: flex; align-items: flex-start; padding: 1.5rem; margin-bottom: 1rem; border-radius: 20px; background-color: #2D2D2D; }
    .chat-message.user { background-color: transparent; }
    .chat-message img { width: 40px; height: 40px; border-radius: 50%; margin-right: 1.5rem; }
    .message-content { flex: 1; }
    .message-content .stButton>button { margin-top: 1rem; }
    
    /* Dynamic Avatar Animation */
    @keyframes pulse-border { 0% { box-shadow: 0 0 15px rgba(108, 92, 231, 0.5); } 50% { box-shadow: 0 0 30px rgba(162, 155, 254, 0.8); } 100% { box-shadow: 0 0 15px rgba(108, 92, 231, 0.5); } }
    .thinking-avatar { animation: pulse-border 2s infinite ease-in-out; border: 2px solid #a29bfe; }

    /* --- Element Styling --- */
    .stButton>button { background: linear-gradient(45deg, #6c5ce7, #a29bfe); color: white; border-radius: 10px; border: none; padding: 10px 20px; font-weight: 600; box-shadow: 0 4px 10px rgba(0,0,0,0.2); }
    .stButton>button:hover { transform: translateY(-2px); box-shadow: 0 6px 15px rgba(108,92,231,0.4); }
    pre, .stCodeBlock { background-color: #161616 !important; border-radius: 10px; padding: 1rem !important; border: 1px solid #444; }
    .stAlert { border-radius: 10px; }
</style>""", unsafe_allow_html=True)

# --- Asset & Model Config ---
IMAGE_DIR = "images"
AURA_AVATARS = {
    "idle": os.path.join(IMAGE_DIR, "idle.png"),
    "thinking": os.path.join(IMAGE_DIR, "thinking.png"),
    "explaining": os.path.join(IMAGE_DIR, "explaining.png")
}
MODEL_PATHS = {"DeepSeek Coder 6.7B": os.path.join("models", "deepseek-coder-6.7b-instruct.Q4_K_S.gguf"), "GPT-OSS 20B": os.path.join("models", "gpt-oss-20b.gguf")}
GROQ_MODELS = {"Llama 3 70B": "llama3-70b-8192", "Llama 3 8B": "llama3-8b-8192"}

# --- App State Management ---
if "flow_state" not in st.session_state: st.session_state.flow_state = "AWAITING_PROMPT"
if "chat_history" not in st.session_state: st.session_state.chat_history = []
if "cwd" not in st.session_state: st.session_state.cwd = os.path.expanduser("~")
if "current_prompt" not in st.session_state: st.session_state.current_prompt = None
if "recon_plan" not in st.session_state: st.session_state.recon_plan = None
if "confirmed_paths" not in st.session_state: st.session_state.confirmed_paths = {"source": [], "dest": None}
if "action_command" not in st.session_state: st.session_state.action_command = None
if "active_avatar" not in st.session_state: st.session_state.active_avatar = AURA_AVATARS["idle"]

def img_to_base64(image_path):
    with open(image_path, "rb") as img_file: return base64.b64encode(img_file.read()).decode()

def add_message(role, type, content): st.session_state.chat_history.append({"role": role, "type": type, "content": content})

if not st.session_state.chat_history: add_message("assistant", "text", "Hello! I am Aura, your Cautious Co-Pilot. Please describe a file operation you'd like to perform.")

@st.cache_resource(show_spinner=False)
def load_engine(mode, path_or_name, key):
    try: return AuraEngine(mode=mode, model_path_or_name=path_or_name, api_key=key)
    except Exception as e: add_message("assistant", "text", f"🔥 **Fatal Error:** Failed to load AI model. Please check the terminal for details.\n`{e}`"); return None
@st.cache_resource
def get_executor(): return SafeExecutor()

# --- Sidebar Configuration ---
with st.sidebar:
    st.header("⚙️ Configuration")
    engine_type = st.radio("Engine Type", ["Local", "Cloud (Groq)"], horizontal=True)
    api_key = None
    if engine_type == "Local":
        st.caption("Using Local Model")
        model_path_or_name = list(MODEL_PATHS.values())[0]
        mode = "local"
    else:
        model_selection = st.selectbox("Select Cloud Model", list(GROQ_MODELS.keys()))
        model_path_or_name = GROQ_MODELS[model_selection]
        mode = "groq"
        api_key = st.text_input("Groq API Key", type="password")
        
    st.divider()
    st.header("⚠️ Execution")
    exec_mode = st.radio("Environment", ["Sandbox (Safe)", "Local (Risky)"])
    st.caption(f"Current Directory: `{st.session_state.cwd}`")


# --- Main Chat UI ---
st.markdown("<div class='chat-container'>", unsafe_allow_html=True)
for msg in st.session_state.chat_history:
    role = msg["role"]; msg_type = msg.get("type", "text"); content = msg["content"]
    with st.container():
        if role == "user":
            st.markdown(f'<div class="chat-message user"><div class="message-content"><b>You:</b><br>{content}</div></div>', unsafe_allow_html=True)
        elif role == "assistant":
            is_thinking = st.session_state.flow_state != "AWAITING_PROMPT" and msg == st.session_state.chat_history[-1]
            avatar_class = "thinking-avatar" if is_thinking else ""
            avatar_image = AURA_AVATARS["thinking"] if is_thinking else st.session_state.active_avatar
            
            st.markdown(f'<div class="chat-message assistant"><img src="data:image/png;base64,{img_to_base64(avatar_image)}" class="{avatar_class}"><div class="message-content">', unsafe_allow_html=True)
            
            if msg_type == "text": st.markdown(content)
            elif msg_type == "preview":
                st.markdown("##### Safety Check: Files to be affected")
                st.code('\n'.join(content), language="text")
                col1, col2 = st.columns(2)
                with col1:
                    if st.button("✅ Approve & Continue", key="approve_dry_run", use_container_width=True):
                        st.session_state.flow_state = "GENERATING_FINAL_ACTION"; st.rerun()
                with col2:
                    if st.button("❌ Cancel", key="cancel_dry_run", use_container_width=True):
                        add_message("assistant", "text", "Operation cancelled."); st.session_state.flow_state = "AWAITING_PROMPT"; st.rerun()
            
            elif msg_type == "command":
                st.markdown("##### Generated Command")
                st.code(content, language="shell")
                executor = get_executor(); is_risky, pattern = executor.is_risky(content)
                if is_risky: st.error(f"🚨 **High-Risk Command Detected:** Contains `{pattern}`.", icon="☠️")
                disable_button = is_risky and exec_mode.startswith("Local")
                if st.button(f"▶️ Execute", key=f"exec_{content}", disabled=disable_button):
                    st.session_state.flow_state = "EXECUTING_ACTION"; st.rerun()

            elif msg_type == "result":
                st.markdown("##### Execution Result")
                if content["exit_code"] == 0: st.success("✅ Command executed successfully!")
                else: st.error(f"❌ Command failed with exit code: {content['exit_code']}")
                if content['stdout']: st.code(content['stdout'], language="text")
                if content['stderr']: st.code(content['stderr'], language="text")
            
            st.markdown("</div></div>", unsafe_allow_html=True)
st.markdown("</div>", unsafe_allow_html=True)

# --- Main Orchestrator Logic ---
engine = load_engine(mode, model_path_or_name, api_key)
executor = get_executor()

def set_aura_state(state_key):
    if state_key in AURA_AVATARS: st.session_state.active_avatar = AURA_AVATARS[state_key]

if prompt := st.chat_input("Enter your command-line goal..."):
    st.session_state.current_prompt = prompt
    add_message("user", "text", prompt)
    st.session_state.flow_state = "GENERATING_RECON_PLAN"
    st.rerun()

if engine:
    if st.session_state.flow_state == "GENERATING_RECON_PLAN":
        set_aura_state("thinking")
        plan_json = engine.generate_recon_plan(st.session_state.current_prompt)
        try: st.session_state.recon_plan = json.loads(plan_json)
        except json.JSONDecodeError: st.session_state.recon_plan = {"action": "error", "error": "Model returned invalid JSON for recon plan."}
        add_message("assistant", "text", f"Okay, I'm planning to **{st.session_state.recon_plan.get('action', 'act')}**. First, I'll locate the files.")
        st.session_state.flow_state = "EXECUTING_RECON"; st.rerun()

    if st.session_state.flow_state == "EXECUTING_RECON":
        set_aura_state("thinking")
        source_cmd = st.session_state.recon_plan.get("source_recon_cmd")
        dest_cmd = st.session_state.recon_plan.get("dest_recon_cmd")
        if source_cmd:
            stdout, _, _ = executor.run(source_cmd, mode=exec_mode.split(" ")[0].lower(), cwd=st.session_state.cwd, is_recon=True)
            st.session_state.confirmed_paths["source"] = stdout.strip().splitlines()
        if dest_cmd:
            stdout, _, _ = executor.run(dest_cmd, mode=exec_mode.split(" ")[0].lower(), cwd=st.session_state.cwd, is_recon=True)
            dest_paths = stdout.strip().splitlines()
            if dest_paths: st.session_state.confirmed_paths["dest"] = dest_paths[0]
        
        if not st.session_state.confirmed_paths["source"]:
            add_message("assistant", "text", "I couldn't find the source file(s). Please check the names and try again.")
            st.session_state.flow_state = "AWAITING_PROMPT"; st.rerun()
        else:
            st.session_state.flow_state = "GENERATING_ACTION_PLAN"; st.rerun()

    if st.session_state.flow_state == "GENERATING_ACTION_PLAN":
        set_aura_state("explaining")
        is_destructive = st.session_state.recon_plan.get("is_destructive", False)
        if is_destructive:
            add_message("assistant", "preview", st.session_state.confirmed_paths["source"])
            st.session_state.flow_state = "AWAITING_DRY_RUN_APPROVAL"
        else:
            st.session_state.flow_state = "GENERATING_FINAL_ACTION"
        st.rerun()
        
    if st.session_state.flow_state == "GENERATING_FINAL_ACTION":
        set_aura_state("thinking")
        action_cmd = engine.generate_action_command(st.session_state.current_prompt, st.session_state.confirmed_paths["source"], st.session_state.confirmed_paths["dest"])
        st.session_state.action_command = action_cmd
        add_message("assistant", "command", st.session_state.action_command)
        st.session_state.flow_state = "AWAITING_FINAL_APPROVAL"
        set_aura_state("explaining"); st.rerun()

    if st.session_state.flow_state == "EXECUTING_ACTION":
        set_aura_state("thinking")
        stdout, stderr, exit_code = executor.run(st.session_state.action_command, mode=exec_mode.split(" ")[0].lower(), cwd=st.session_state.cwd)
        result = {"stdout": stdout, "stderr": stderr, "exit_code": exit_code}
        add_message("assistant", "result", result)
        st.session_state.flow_state = "AWAITING_PROMPT"; st.rerun()

if st.session_state.flow_state == "AWAITING_PROMPT":
    set_aura_state("idle")

