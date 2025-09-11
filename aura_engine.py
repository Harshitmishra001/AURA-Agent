import os
from llama_cpp import Llama
import groq
import re

class AuraEngine:
    """
    A multi-stage AI engine for generating and executing shell commands safely.
    Stage 1: Reconnaissance (Find files, identify intent)
    Stage 2: Action (Generate command based on confirmed paths)
    """
    
    # --- FINAL PROMPT: Added strict case-sensitivity rule ---
    RECONNAISSANCE_PROMPT = """<persona>You are a cautious and meticulous reconnaissance AI. Your only job is to analyze a user's request and generate a JSON plan to find all relevant files and folders. You do not execute anything.</persona><goal>Your goal is to create a JSON object that defines the user's intent and the `find` commands needed to locate all files/folders for the operation. The search must be as specific as possible.</goal><rules>1. **CRITICAL:** Your output MUST be a single, raw JSON object. 2. **CRITICAL CASE-SENSITIVITY:** You MUST use the exact case for all file and folder names provided by the user. DO NOT change 'pictures' to 'Pictures'. 3. **Identify Intent:** The `action` key must be one of: 'move', 'rename', 'copy', 'delete', 'zip', 'unzip', 'list', 'generic'. 4. **Identify Destructive:** The `is_destructive` key must be `true` for 'move', 'rename', 'delete', 'unzip'. 5. **Source/Destination:** Generate `find` commands for both `source_recon_cmd` and `dest_recon_cmd`. If a destination is not specified, this key should be `null`. 6. **Path Specificity:** Use the user's clues (e.g., 'in my downloads folder') to make the `find` command's path as specific as possible (e.g., `find ~/Downloads ...`). If no clues are given, default to `~`. </rules><example><user_request>move a png file called axis from my pictures folder to my videos folder</user_request><your_json_output>{"action": "move", "is_destructive": true, "source_recon_cmd": "find ~/pictures -type f -name 'axis.png' -print", "dest_recon_cmd": "find ~ -type d -name 'videos' -print"}</your_json_output></example>"""
    ACTION_PROMPT = """<persona>You are a precise and efficient command generation AI. You will be given a user's goal and a list of confirmed, absolute paths for the source and destination files/folders. Your only job is to generate the correct and final shell command.</persona><goal>Your goal is to create a single, raw shell command to execute the user's action using the provided paths.</goal><rules>1. **CRITICAL:** Your output MUST be ONLY the raw shell command. Use the exact, full paths provided. 2. **Quoting:** Always wrap file paths in double quotes to handle spaces. 3. **Efficiency:** Generate the most direct command possible (e.g., `mv "source" "dest"` for a combined move and rename).</rules><example><user_request>move a png file called axis from my pictures folder to my videos folder</user_request><confirmed_source_paths>["/home/user/pictures/axis.png"]</confirmed_source_paths><confirmed_dest_path>"/home/user/videos"</confirmed_dest_path><your_command_output>mv "/home/user/pictures/axis.png" "/home/user/videos/"</your_command_output></example>"""

    # ... (rest of the file is unchanged)
    def __init__(self, mode="local", model_path_or_name=None, api_key=None):
        self.mode = mode
        self.model = None
        if mode == "local":
            if not os.path.exists(model_path_or_name): raise FileNotFoundError(f"Model not found: {model_path_or_name}")
            self.model = Llama(model_path=model_path_or_name, n_ctx=16384, n_gpu_layers=25, verbose=False)
        elif mode == "groq":
            if not api_key: raise ValueError("API key required.")
            self.groq_client = groq.Groq(api_key=api_key)
            self.groq_model_name = model_path_or_name

    def generate_recon_plan(self, user_prompt):
        full_prompt = f"{self.RECONNAISSANCE_PROMPT}\n\n<user_request>{user_prompt}</user_request>\n<your_json_output>"
        messages = [{"role": "system", "content": self.RECONNAISSANCE_PROMPT}, {"role": "user", "content": f"<user_request>{user_prompt}</user_request>"}]
        return self._execute_model(full_prompt, messages, stop=["</your_json_output>"])

    def generate_action_command(self, user_prompt, source_paths, dest_path):
        source_paths_str = '["' + '", "'.join(source_paths) + '"]'
        full_prompt = (f"{self.ACTION_PROMPT}\n\n"
                       f"<user_request>{user_prompt}</user_request>\n"
                       f"<confirmed_source_paths>{source_paths_str}</confirmed_source_paths>\n"
                       f"<confirmed_dest_path>\"{dest_path}\"</confirmed_dest_path>\n"
                       f"<your_command_output>")
        messages = [{"role": "system", "content": self.ACTION_PROMPT}, {"role": "user", "content": f"<user_request>{user_prompt}</user_request>\n<confirmed_source_paths>{source_paths_str}</confirmed_source_paths>\n<confirmed_dest_path>\"{dest_path}\"</confirmed_dest_path>"}]
        return self._execute_model(full_prompt, messages, stop=["</your_command_output>"])

    def _execute_model(self, full_prompt, messages, stop):
        try:
            if self.mode == "local":
                output = self.model(full_prompt, max_tokens=500, stop=stop, temperature=0.0, echo=False)
                return output['choices'][0]['text'].strip()
            elif self.mode == "groq":
                completion = self.groq_client.chat.completions.create(model=self.groq_model_name, messages=messages, temperature=0.0, max_tokens=500, stop=stop)
                return completion.choices[0].message.content
        except Exception as e:
            return f'{{"error": "Model generation failed: {str(e)}"}}'

