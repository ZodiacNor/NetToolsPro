"""Review, preview and apply Windows changes on the same machine-specific inventory."""
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

from .catalog import FEATURE, MODES, OPTIONAL, UNKNOWN, selection
from .operations import apply, summary, undo
from .windows import WindowsSystem
from platform_utils.detect import is_admin


def _place(window, width, height):
    screen_width, screen_height = window.winfo_screenwidth(), window.winfo_screenheight()
    width, height = min(width, screen_width-40), min(height, screen_height-85)
    window.geometry(f"{width}x{height}+{(screen_width-width)//2}+{max(0, (screen_height-height)//3)}")


class DebloatWindow(ctk.CTkToplevel):
    def __init__(self, parent, dry=False):
        super().__init__(parent)
        self.title("Windows Background Components")
        _place(self, 1100, 740)
        self.minsize(560, 380)
        self.configure(fg_color="#0d1117")
        self.transient(parent.winfo_toplevel())
        self.after_idle(self.grab_set)
        self.dry = dry
        self.inventory = None
        self.items = {}
        self.chosen = set()
        self.job = None
        self.stop = threading.Event()
        self.events = queue.Queue()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.heading = ctk.CTkLabel(self, text="Windows background components", anchor="w",
                                    font=ctk.CTkFont(size=18, weight="bold"), text_color="#79c0ff")
        self.heading.pack(fill="x", padx=14, pady=(10, 3))
        self.mode = ctk.CTkSegmentedButton(self, values=list(MODES), command=lambda _: self.refresh())
        self.mode.pack(fill="x", padx=14)
        self.mode.set(MODES[0])
        self.query = ctk.CTkEntry(self, placeholder_text="Search by name, publisher, function or impact")
        self.query.pack(fill="x", padx=14, pady=6)
        self.query.bind("<KeyRelease>", lambda _: self.refresh())
        self.status = ctk.CTkLabel(self, text="Reading this PC…", anchor="w", justify="left")
        self.status.pack(fill="x", padx=14)
        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.pack(side="bottom", fill="x", padx=12, pady=10)
        self.undo_btn = ctk.CTkButton(bottom, text="Undo a run…", command=self.choose_undo, width=110)
        self.undo_btn.pack(side="left", padx=2)
        self.rescan = ctk.CTkButton(bottom, text="Analyze PC", command=self.scan, width=95)
        self.rescan.pack(side="left", padx=2)
        self.stop_btn = ctk.CTkButton(bottom, text="Stop", command=self.stop.set, width=70)
        self.stop_btn.pack(side="right", padx=2)
        self.preview_btn = ctk.CTkButton(bottom, text="Review changes", command=self.preview)
        self.preview_btn.pack(side="right", padx=2)
        self.detail = ctk.CTkTextbox(self, height=104, wrap="word")
        self.detail.pack(side="bottom", fill="x", padx=14, pady=(5, 0))
        frame = ctk.CTkFrame(self)
        frame.pack(expand=True, fill="both", padx=14)
        style = ttk.Style(self)
        style.theme_use("default")
        style.configure("Background.Treeview.Heading", background="#21262d", foreground="#79c0ff", relief="flat")
        style.configure("Background.Treeview", background="#161b22", fieldbackground="#161b22",
                        foreground="#e6edf3", rowheight=25)
        style.map("Background.Treeview", background=[("selected", "#244666")],
                  foreground=[("selected", "white")])
        self.tree = ttk.Treeview(frame, show="headings", selectmode="browse", style="Background.Treeview",
                                 columns=("pick", "title", "level", "purpose", "kind", "status"))
        for key, label, width in (("pick", "Plan", 60), ("title", "Component", 230),
                                  ("level", "Criticality", 130), ("purpose", "Function", 265),
                                  ("kind", "Type", 85), ("status", "State", 130)):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, minwidth=50, stretch=key != "pick")
        vertical = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.show_detail())
        self.tree.bind("<space>", lambda _: self.toggle(self.tree.focus()))
        self.tree.bind("<ButtonRelease-1>", self.click)
        self.scan()

    def text(self, message):
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("end", message)
        self.detail.configure(state="disabled")

    def scan(self):
        self.inventory = None
        self.chosen.clear()
        self.refresh()
        self._start("scan", lambda sys: sys.inventory())

    def _start(self, kind, work):
        if self.job:
            return
        self.job = kind
        self.stop.clear()
        self.status.configure(text={"scan": "Analyzing this PC…", "apply": "Applying reviewed changes…",
                                    "undo": "Reading recovery journal…"}[kind])
        self.controls()
        def worker():
            try:
                with WindowsSystem() as system:
                    result = work(system)
                self.events.put(("done", result))
            except Exception as exc:
                self.events.put(("error", str(exc)))
        threading.Thread(target=worker, daemon=True).start()
        self.after(75, self._poll)

    def _poll(self):
        while True:
            try:
                event, result = self.events.get_nowait()
            except queue.Empty:
                self.after(75, self._poll)
                return
            if event == "log":
                self.status.configure(text=result[:135])
                self.log.append(result)
                continue
            job, self.job = self.job, None
            if event == "error":
                self.status.configure(text="Operation failed")
                self.text(result)
            elif job == "scan":
                self.inventory = result
                self.items = {str(i): row for i, row in enumerate(sorted(result.items, key=lambda row:
                              (not row.selectable, row.kind, row.title.casefold())))}
                self.heading.configure(text=f"{result.model}  ·  {result.edition}")
                self.refresh()
                self.text("\n".join(result.notes))
            else:
                self.inventory = None
                self.items.clear()
                self.refresh()
                self.status.configure(text=summary(result))
                self.text("\n".join(self.log))
            self.controls()
            return

    def controls(self):
        busy = self.job is not None
        count = len(self.plan()) if self.inventory else 0
        for widget, enabled, color in ((self.preview_btn, not busy and count > 0, "#238636"),
                                       (self.stop_btn, self.job in ("apply", "undo"), "#da3633"),
                                       (self.rescan, not busy, "#244666"), (self.undo_btn, not busy, "#244666")):
            widget.configure(state="normal" if enabled else "disabled", fg_color=color if enabled else "#484848")
        self.mode.configure(state="disabled" if busy else "normal")

    def plan(self):
        return selection(self.inventory.items, self.mode.get(), self.chosen) if self.inventory else []

    def refresh(self):
        focus = self.tree.focus()
        self.tree.delete(*self.tree.get_children())
        planned = {row.key for row in self.plan()}
        query = self.query.get().strip().casefold()
        if self.inventory:
            for idx, row in self.items.items():
                if query and query not in " ".join((row.name, row.title, row.publisher, row.rule.level,
                                                     row.rule.purpose, row.rule.impact)).casefold():
                    continue
                mark = "Yes" if row.key in planned else ("Held" if row.key in self.chosen else
                         ("—" if row.selectable else "Keep"))
                self.tree.insert("", "end", iid=idx, values=(mark, row.title, row.rule.level, row.rule.purpose, row.kind, row.status))
            unknown = sum(item.rule.level == UNKNOWN for item in self.inventory.items)
            self.status.configure(text=f"{len(planned)} selected  ·  {len(self.inventory.items)} found  ·  {unknown} unassessed"
                                  + ("  ·  Click Plan or press Space to select." if self.mode.get() == MODES[0] else ""))
        if focus and self.tree.exists(focus):
            self.tree.focus(focus)
            self.tree.selection_set(focus)
        self.controls()

    def click(self, event):
        if self.tree.identify_column(event.x) == "#1":
            self.toggle(self.tree.identify_row(event.y))

    def toggle(self, idx):
        item = self.items.get(idx)
        if not self.job and self.mode.get() == MODES[0] and item and item.selectable:
            if item.key in self.chosen:
                self.chosen.remove(item.key)
            else:
                self.chosen.add(item.key)
            self.refresh()
        self.show_detail()
        return "break"

    def show_detail(self):
        item = self.items.get(self.tree.focus())
        if item and self.inventory:
            lines = [f"{item.name}  ·  {item.publisher}  ·  {item.start}", item.rule.purpose, item.rule.impact]
            if item.kind == "Privacy":
                lines.append(item.status)
            if item.before == item.target and item.rule.level in (OPTIONAL, FEATURE):
                lines.append("Already at the profile setting.")
            if item.reason:
                lines.append(item.reason)
            if item.key in self.chosen and item.key not in {i.key for i in self.plan()}:
                lines.append("Held because a retained component needs it.")
            self.text("\n".join(lines))

    def preview(self):
        plan = self.plan()
        if self.job or not plan:
            return
        dialog = ctk.CTkToplevel(self)
        dialog.transient(self)
        dialog.title(self.mode.get() + " — Review")
        _place(dialog, 760, 540)
        dialog.grab_set()
        def restore_focus(event):
            if event.widget == dialog and self.winfo_exists():
                self.grab_set()
        dialog.bind("<Destroy>", restore_focus)
        preview = ctk.CTkTextbox(dialog, wrap="word")
        preview.pack(fill="both", expand=True, padx=12, pady=10)
        if self.mode.get() == MODES[2]:
            preview.insert("end", "Bare Bones can remove features you use. System stability cannot be guaranteed.\n\n")
        preview.insert("end", f"{len(plan)} changes on {self.inventory.model}.\n")
        preview.insert("end", "Service startup changes take effect on next boot. Running processes can continue. "
                       "Startup entries take effect at next sign-in. Tasks affect future triggers. "
                       "Windows privacy policy may require a restart.\n\n")
        for row in plan:
            preview.insert("end", f"{row.title} [{row.kind}] — {row.rule.impact}\n")
        with WindowsSystem() as system:
            preview.insert("end", f"\nRecovery folder: {system.journal_dir}\nRecovery command: "
                           'NetToolsPro.exe --debloat-undo "path-to-journal.json"')
        admin = is_admin()
        if not admin:
            preview.insert("end", "\nRestart NetTools Pro as administrator to apply changes.")
        preview.configure(state="disabled")
        buttons = ctk.CTkFrame(dialog)
        buttons.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkButton(buttons, text="Back", command=dialog.destroy).pack(side="left")
        mode = self.mode.get()
        def submit():
            dialog.destroy()
            self.log = []
            self._start("apply", lambda sys: apply(sys, mode, plan, self.stop, self.report)[1])
        enabled = admin and not self.dry
        ctk.CTkButton(buttons, text="Apply changes" if not self.dry else "Preview only", command=submit,
                      state="normal" if enabled else "disabled", fg_color="#238636" if enabled else "#484848"
                      ).pack(side="right")

    def report(self, line):
        self.events.put(("log", line))

    def choose_undo(self):
        if self.job:
            return
        if not self.dry and not is_admin():
            messagebox.showinfo("Undo a run", "Restart NetTools Pro as administrator to restore a journal.", parent=self)
            return
        with WindowsSystem() as system:
            folder = system.journal_dir
        path = filedialog.askopenfilename(parent=self, title="Select a debloater run", initialdir=str(folder),
                                          filetypes=[("NetTools recovery journal", "*.json")])
        if path and messagebox.askyesno("Undo this run", f"Restore the values recorded in\n{path}?", parent=self):
            self.log = []
            self._start("undo", lambda sys: undo(sys, path, self.stop, self.report, self.dry))

    def close(self):
        if self.job:
            if self.job != "scan":
                self.stop.set()
            self.status.configure(text="Waiting for the current operation to finish…")
            return
        self.destroy()
