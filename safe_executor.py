import subprocess
import docker
import shlex
import os
import platform
import re

class SafeExecutor:
    """
    Handles command execution with cross-platform support, command translation, and error filtering.
    """
    RISKY_COMMANDS = ["rm -rf", "sudo", "mkfs", "dd", ":(){:|:&};:", "chmod 777"]

    def __init__(self):
        try:
            self.docker_client = docker.from_env()
            self.docker_client.ping()
        except Exception:
            self.docker_client = None

    def is_risky(self, command_code):
        for risky_pattern in self.RISKY_COMMANDS:
            if risky_pattern in command_code:
                return True, risky_pattern
        return False, None
    
    def _normalize_path_for_docker(self, path):
        if not path or platform.system() != "Windows": return path
        path = path.replace("\\", "/")
        if ":" in path: path = "/" + path.split(":")[0].lower() + path.split(":", 1)[1]
        return path

    def run(self, code, command_type="shell", mode="sandbox", cwd=None, is_recon=False):
        print(f"[Executor] Run: mode='{mode}', cwd='{cwd}', is_recon='{is_recon}', code='{code}'")
        if mode == "sandbox":
            return self._run_in_sandbox(code, command_type, cwd, is_recon)
        return self._run_local(code, command_type, cwd, is_recon)

    # --- NEW: Command Translation for Windows ---
    def _translate_for_windows(self, code, cwd):
        # Replace POSIX paths with Windows paths
        code = code.replace("/", "\\")
        code = code.replace("~", os.path.expanduser("~"))

        # Translate common commands
        translations = {
            "mv ": "move ",
            "ls ": "dir ",
            "cp ": "copy ",
            "rm ": "del ",
            "grep ": "findstr ",
        }
        for nix, win in translations.items():
            if code.strip().startswith(nix):
                code = code.replace(nix, win, 1)
                break
        
        # Translate 'find' command to 'forfiles'
        if code.strip().startswith("find "):
            # Example: find C:\path -type f -name "*.txt" -print
            # Becomes: forfiles /P C:\path /M "*.txt" /S
            try:
                parts = shlex.split(code.replace("\\", "/"))
                path_index = 1
                name_index = parts.index("-name") + 1 if "-name" in parts else -1

                search_path = parts[path_index] if len(parts) > path_index else cwd
                search_mask = parts[name_index] if name_index != -1 else "*"
                
                # forfiles doesn't have a direct equivalent of -print, it lists matches
                code = f'forfiles /P "{search_path}" /M {search_mask} /S'
            except (ValueError, IndexError):
                return code # Return original if parsing fails
        return code

    def _run_local(self, code, command_type, cwd, is_recon):
        try:
            # --- NEW: Translate if on Windows ---
            if platform.system() == "Windows":
                code = self._translate_for_windows(code, cwd)
                print(f"[Executor] Translated for Windows: '{code}'")

            result = subprocess.run(code, capture_output=True, text=True, timeout=120, cwd=cwd, shell=True)
            stdout, stderr = self._filter_errors(result.stdout, result.stderr, is_recon)
            return (stdout, stderr, result.returncode)
        except Exception as e:
            return ("", f"Local execution failed: {str(e)}", 1)

    def _run_in_sandbox(self, code, command_type, cwd, is_recon):
        if not self.docker_client: return ("", "Docker is not available. Cannot use sandbox.", 1)
        docker_cwd = self._normalize_path_for_docker(cwd)
        host_home = self._normalize_path_for_docker(os.path.expanduser("~"))
        try:
            image = "ubuntu:latest"
            sandboxed_code = code.replace("~", "/workspace")
            command_to_run = ["/bin/sh", "-c", sandboxed_code]
            container = self.docker_client.containers.run(
                image, command=command_to_run,
                working_dir=docker_cwd.replace(host_home, "/workspace", 1),
                volumes={host_home: {'bind': '/workspace', 'mode': 'rw'}},
                detach=True)
            result = container.wait(timeout=120)
            exit_code = result.get("StatusCode", 1)
            stdout = container.logs(stdout=True, stderr=False).decode('utf-8').strip()
            stderr = container.logs(stdout=False, stderr=True).decode('utf-8').strip()
            container.remove()
            stdout, stderr = self._filter_errors(stdout, stderr, is_recon)
            return (stdout, stderr, exit_code)
        except Exception as e:
            return ("", f"Sandbox execution failed: {str(e)}", 1)
            
    def _filter_errors(self, stdout, stderr, is_recon):
        if not is_recon or not stderr:
            return stdout, stderr
        harmless_errors = ["Permission denied"]
        critical_errors = [line for line in stderr.splitlines() if not any(err in line for err in harmless_errors)]
        if not critical_errors: return stdout, ""
        return stdout, "\n".join(critical_errors)

