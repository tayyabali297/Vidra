import os
import sys
import threading
import subprocess
import customtkinter as ctk

os.chdir(os.path.dirname(os.path.abspath(__file__)))

API_KEY_FILE = "api_key.txt"

BG        = "#0d0d0d"
CARD      = "#161616"
BORDER    = "#262626"
TEXT      = "#f0f0f0"
MUTED     = "#666666"
BTN_BG    = "#1e1e1e"
BTN_BDR   = "#383838"
BTN_HOV   = "#2a2a2a"


def load_api_key() -> str:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"].strip()
    if os.path.exists(API_KEY_FILE):
        with open(API_KEY_FILE, "r") as f:
            return f.read().strip()
    return ""


def save_api_key(key: str):
    os.environ["ANTHROPIC_API_KEY"] = key
    with open(API_KEY_FILE, "w") as f:
        f.write(key)


class ApiKeyDialog(ctk.CTkToplevel):
    def __init__(self, parent, title="API Key", prompt="Enter your Anthropic API key:"):
        super().__init__(parent)
        self.title(title)
        self.geometry("460x200")
        self.resizable(False, False)
        self.configure(fg_color=CARD)
        self.grab_set()
        self.lift()
        self.focus_force()

        self.result = None

        ctk.CTkLabel(self, text=prompt, font=ctk.CTkFont(size=13),
                     text_color=TEXT).pack(padx=24, pady=(24, 8), anchor="w")

        self._entry = ctk.CTkEntry(
            self, show="*", width=410,
            fg_color=BG, border_color=BORDER, text_color=TEXT,
            placeholder_text="sk-ant-api03-...",
        )
        self._entry.pack(padx=24, pady=(0, 16))

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(padx=24, fill="x")

        ctk.CTkButton(
            btn_row, text="Save", width=100,
            fg_color=BTN_BG, hover_color=BTN_HOV, border_color=BTN_BDR,
            border_width=1, text_color=TEXT, command=self._save,
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            btn_row, text="Cancel", width=80,
            fg_color="transparent", hover_color=BTN_HOV, border_color=BORDER,
            border_width=1, text_color=MUTED, command=self.destroy,
        ).pack(side="right")

    def _save(self):
        val = self._entry.get().strip()
        if val:
            self.result = val
        self.destroy()


class App(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Vidra")
        self.geometry("680x640")
        self.resizable(False, False)
        self.configure(fg_color=BG)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(5, weight=1)

        self._build_header()
        self._build_upload_card()
        self._build_prompt_section()
        self._build_buttons()
        self._build_log()

        api_key = load_api_key()
        if not api_key:
            self.after(300, self._prompt_api_key)

    # ── header ────────────────────────────────────────────────────────────────

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=28, pady=(28, 4), sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header, text="VIDRA",
            font=ctk.CTkFont(family="Arial", size=28, weight="bold"),
            text_color=TEXT,
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            header, text="⚙", width=34, height=34,
            fg_color="transparent", hover_color=BTN_HOV,
            border_color=BORDER, border_width=1,
            text_color=MUTED, font=ctk.CTkFont(size=16),
            command=self._open_settings,
        ).grid(row=0, column=1, sticky="e")

    # ── upload card ───────────────────────────────────────────────────────────

    def _build_upload_card(self):
        card = ctk.CTkFrame(self, fg_color=CARD, border_color=BORDER, border_width=1,
                            corner_radius=10)
        card.grid(row=1, column=0, padx=28, pady=(12, 0), sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            card, text="Upload Videos",
            font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT,
        ).grid(row=0, column=0, padx=18, pady=(16, 2), sticky="w")

        ctk.CTkLabel(
            card,
            text="Create a folder inside  input/  and drop your clips in. "
                 "Name clips 01.mp4, 02.mp4 … to control order.",
            font=ctk.CTkFont(size=12), text_color=MUTED,
            wraplength=560, justify="left",
        ).grid(row=1, column=0, padx=18, pady=(0, 12), sticky="w")

        ctk.CTkButton(
            card, text="Open input/ folder", width=160, height=32,
            fg_color=BTN_BG, hover_color=BTN_HOV,
            border_color=BTN_BDR, border_width=1,
            text_color=TEXT, font=ctk.CTkFont(size=12),
            command=self._open_input_folder,
        ).grid(row=2, column=0, padx=18, pady=(0, 16), sticky="w")

    # ── edit instructions ─────────────────────────────────────────────────────

    def _build_prompt_section(self):
        ctk.CTkLabel(
            self, text="Edit Instructions",
            font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT,
        ).grid(row=2, column=0, padx=28, pady=(20, 4), sticky="w")

        self.prompt_box = ctk.CTkTextbox(
            self, height=110,
            fg_color=CARD, border_color=BORDER, border_width=1,
            text_color=TEXT, font=ctk.CTkFont(family="Arial", size=12),
            corner_radius=10, scrollbar_button_color=BORDER,
        )
        self.prompt_box.grid(row=3, column=0, padx=28, sticky="ew")

        placeholder = (
            'Optional — describe your edit.\n'
            'e.g. "Start with the most shocking moment. Fast cuts. '
            'End with \'follow for part 2\'.\n'
            'When I\'m screaming make the subtitle bigger. Zoom in on the river."'
        )
        self.prompt_box.insert("1.0", placeholder)
        self.prompt_box.configure(text_color=MUTED)
        self._placeholder_active = True

        self.prompt_box.bind("<FocusIn>",  self._on_prompt_focus_in)
        self.prompt_box.bind("<FocusOut>", self._on_prompt_focus_out)

    def _on_prompt_focus_in(self, _event):
        if self._placeholder_active:
            self.prompt_box.delete("1.0", "end")
            self.prompt_box.configure(text_color=TEXT)
            self._placeholder_active = False

    def _on_prompt_focus_out(self, _event):
        if not self.prompt_box.get("1.0", "end").strip():
            self.prompt_box.insert("1.0", (
                'Optional — describe your edit.\n'
                'e.g. "Start with the most shocking moment. Fast cuts. '
                'End with \'follow for part 2\'."'
            ))
            self.prompt_box.configure(text_color=MUTED)
            self._placeholder_active = True

    # ── action buttons ────────────────────────────────────────────────────────

    def _build_buttons(self):
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=4, column=0, padx=28, pady=18, sticky="ew")

        self.start_btn = ctk.CTkButton(
            row, text="▶  Start Editing", height=42, width=200,
            fg_color=BTN_BG, hover_color=BTN_HOV,
            border_color=BTN_BDR, border_width=1,
            text_color=TEXT, font=ctk.CTkFont(size=14, weight="bold"),
            command=self.start_process,
        )
        self.start_btn.pack(side="left", padx=(0, 12))

        ctk.CTkButton(
            row, text="Output ↗", height=42, width=120,
            fg_color="transparent", hover_color=BTN_HOV,
            border_color=BORDER, border_width=1,
            text_color=MUTED, font=ctk.CTkFont(size=13),
            command=self._open_output_folder,
        ).pack(side="left")

    # ── log box ───────────────────────────────────────────────────────────────

    def _build_log(self):
        self.log_box = ctk.CTkTextbox(
            self, state="disabled",
            fg_color=CARD, border_color=BORDER, border_width=1,
            text_color=MUTED, font=ctk.CTkFont(family="Courier", size=11),
            corner_radius=10, scrollbar_button_color=BORDER,
        )
        self.log_box.grid(row=5, column=0, padx=28, pady=(0, 24), sticky="nsew")
        self.log("Ready.  Add clips to input/ and click Start Editing.")

    # ── helpers ───────────────────────────────────────────────────────────────

    def log(self, message: str):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", message + "\n")
        self.log_box.configure(state="disabled")
        self.log_box.see("end")

    def _open_input_folder(self):
        os.makedirs("input", exist_ok=True)
        os.startfile(os.path.abspath("input"))

    def _open_output_folder(self):
        os.makedirs("output", exist_ok=True)
        os.startfile(os.path.abspath("output"))

    def _open_settings(self):
        dlg = ApiKeyDialog(self, title="Update API Key",
                           prompt="Update your Anthropic API key:")
        self.wait_window(dlg)
        if dlg.result:
            save_api_key(dlg.result)
            self.log("API key updated.")

    def _prompt_api_key(self):
        dlg = ApiKeyDialog(self, title="API Key Required",
                           prompt="Enter your Anthropic API key to get started:")
        self.wait_window(dlg)
        if dlg.result:
            save_api_key(dlg.result)
            self.log("API key saved.")
        else:
            self.log("⚠  No API key set — use ⚙ to add one before starting.")

    # ── pipeline ──────────────────────────────────────────────────────────────

    def start_process(self):
        api_key = load_api_key()
        if not api_key:
            self._prompt_api_key()
            api_key = load_api_key()
        if not api_key:
            self.log("ERROR: No API key. Click ⚙ to set one.")
            return

        prompt_text = (
            "" if self._placeholder_active
            else self.prompt_box.get("1.0", "end").strip()
        )

        os.environ["ANTHROPIC_API_KEY"] = api_key
        os.environ["EDIT_PROMPT"] = prompt_text

        self.start_btn.configure(state="disabled", text="Running…")
        self.log_box.configure(text_color=TEXT)
        self.log("\n" + "─" * 44)
        if prompt_text:
            self.log(f"Instructions: {prompt_text[:72]}{'…' if len(prompt_text) > 72 else ''}")
        self.log("Starting pipeline…")

        threading.Thread(target=self._run_pipeline, daemon=True).start()

    def _run_pipeline(self):
        try:
            process = subprocess.Popen(
                [sys.executable, "process.py"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                env=os.environ.copy(),
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            for line in iter(process.stdout.readline, ""):
                self.log(line.strip())
            process.wait()

            self.log("─" * 44)
            if process.returncode == 0:
                self.log("✓  Done!  Open Output ↗ to find your video.")
            else:
                self.log(f"✗  Pipeline failed (exit {process.returncode}).")
        except Exception as e:
            self.log(f"ERROR: {e}")
        finally:
            self.start_btn.configure(state="normal", text="▶  Start Editing")


if __name__ == "__main__":
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    app = App()
    app.mainloop()
