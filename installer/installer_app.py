import os
import sys
import time
import shutil
import ctypes
import subprocess
import tkinter as tk
from datetime import datetime
from tkinter import ttk, filedialog, messagebox

APP_VERSION = "1.2.0"

def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False

def request_elevation():
    try:
        params = " ".join([f'"{a}"' for a in sys.argv[1:]])
        if getattr(sys, 'frozen', False):
            ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
        else:
            ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, f'"{os.path.abspath(__file__)}" {params}', None, 1)
        sys.exit(0)
    except Exception:
        return False

def kill_running_wt_tools():
    """Closes any running WT_Tools instances so Windows releases file locks."""
    try:
        subprocess.run(["taskkill", "/f", "/im", "WT_Tools.exe"], capture_output=True, text=True, creationflags=0x08000000)
        time.sleep(0.5)
    except Exception:
        pass

def normalize_dest_dir(raw: str) -> str:
    path = os.path.normpath(raw.strip())
    # Handle root drives like E: or E:\
    if len(path) <= 3 and (path.endswith(':') or path.endswith(':\\')):
        return os.path.normpath(os.path.join(path, 'WT Tools'))
    base = os.path.basename(path).lower()
    if base in ('program files', 'program files (x86)', 'programs'):
        path = os.path.join(path, 'WT Tools')
    elif not path.lower().endswith('wt tools'):
        path = os.path.join(path, 'WT Tools')
    return os.path.normpath(path)

def get_base_dirs():
    if getattr(sys, 'frozen', False):
        curr_dir = os.path.dirname(sys.executable)
        bundle_dir = getattr(sys, '_MEIPASS', curr_dir)
    else:
        curr_dir = os.path.dirname(os.path.abspath(__file__))
        bundle_dir = curr_dir
    return curr_dir, bundle_dir

class WTToolsInstaller(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"WT Tools v{APP_VERSION} - Setup Wizard")
        self.geometry("640x500")
        self.resizable(False, False)
        self.configure(bg="#0F172A")

        self.curr_dir, self.bundle_dir = get_base_dirs()

        # Set window icon if available
        icon_path = os.path.join(self.curr_dir, "Waseem_Traders_Suite", "static", "app_icon.ico")
        if not os.path.exists(icon_path):
            icon_path = os.path.join(self.curr_dir, "app_icon.ico")
        if not os.path.exists(icon_path):
            icon_path = os.path.join(self.bundle_dir, "app_icon.ico")
        if os.path.exists(icon_path):
            try:
                self.iconbitmap(icon_path)
            except Exception:
                pass

        # Default installation directory
        local_app = os.environ.get('LOCALAPPDATA', os.path.expanduser('~'))
        default_dir = os.path.join(local_app, "Programs", "WT Tools")
        self.install_dir_var = tk.StringVar(value=default_dir)
        self.desktop_shortcut_var = tk.BooleanVar(value=True)
        self.start_menu_var = tk.BooleanVar(value=True)
        self.launch_after_var = tk.BooleanVar(value=True)

        self.create_widgets()

    def create_widgets(self):
        # Header banner
        header = tk.Frame(self, bg="#1E293B", height=90)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        title_lbl = tk.Label(header, text=f"WT Tools v{APP_VERSION}", font=("Segoe UI", 20, "bold"), fg="#38BDF8", bg="#1E293B")
        title_lbl.pack(anchor="w", padx=24, pady=(14, 2))
        
        sub_lbl = tk.Label(header, text="Unified Business Suite & Distribution Invoicing System Setup", font=("Segoe UI", 10), fg="#94A3B8", bg="#1E293B")
        sub_lbl.pack(anchor="w", padx=24)

        # Content area
        self.content = tk.Frame(self, bg="#0F172A", padx=28, pady=16)
        self.content.pack(fill="both", expand=True)

        # Description
        desc_lbl = tk.Label(self.content, text="This wizard will install or update WT Tools on your computer.", font=("Segoe UI", 10.5), fg="#F8FAFC", bg="#0F172A")
        desc_lbl.pack(anchor="w", pady=(0, 12))

        # Safe update note
        note_lbl = tk.Label(self.content, text="✓ Safe Update: Existing billing history and customer databases are 100% preserved.", font=("Segoe UI", 9.5, "bold"), fg="#34D399", bg="#0F172A")
        note_lbl.pack(anchor="w", pady=(0, 12))

        # Destination Folder Frame
        dir_frame = tk.LabelFrame(self.content, text=" Destination Directory ", font=("Segoe UI", 9, "bold"), fg="#94A3B8", bg="#0F172A", padx=12, pady=10)
        dir_frame.pack(fill="x", pady=(0, 12))

        dir_entry = tk.Entry(dir_frame, textvariable=self.install_dir_var, font=("Segoe UI", 10), bg="#1E293B", fg="#FFFFFF", insertbackground="#FFFFFF", relief="flat")
        dir_entry.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 8))

        browse_btn = tk.Button(dir_frame, text="Browse...", command=self.browse_dir, font=("Segoe UI", 9), bg="#334155", fg="#FFFFFF", relief="flat", cursor="hand2")
        browse_btn.pack(side="right", padx=2)

        # Options Frame
        opt_frame = tk.LabelFrame(self.content, text=" Shortcut & Storage Options ", font=("Segoe UI", 9, "bold"), fg="#94A3B8", bg="#0F172A", padx=12, pady=8)
        opt_frame.pack(fill="x", pady=(0, 10))

        chk_desk = tk.Checkbutton(opt_frame, text="Create Windows Desktop Shortcut (with WT Logo)", variable=self.desktop_shortcut_var, font=("Segoe UI", 9.5), bg="#0F172A", fg="#F1F5F9", selectcolor="#1E293B", activebackground="#0F172A", activeforeground="#38BDF8")
        chk_desk.pack(anchor="w", pady=2)

        chk_start = tk.Checkbutton(opt_frame, text="Create Windows Start Menu Entry", variable=self.start_menu_var, font=("Segoe UI", 9.5), bg="#0F172A", fg="#F1F5F9", selectcolor="#1E293B", activebackground="#0F172A", activeforeground="#38BDF8")
        chk_start.pack(anchor="w", pady=2)

        chk_launch = tk.Checkbutton(opt_frame, text="Launch WT Tools after setup completes", variable=self.launch_after_var, font=("Segoe UI", 9.5), bg="#0F172A", fg="#F1F5F9", selectcolor="#1E293B", activebackground="#0F172A", activeforeground="#38BDF8")
        chk_launch.pack(anchor="w", pady=2)

        # Progress bar (hidden initially)
        self.prog_bar = ttk.Progressbar(self.content, mode="determinate")

        # Bottom Action Bar
        action_bar = tk.Frame(self, bg="#1E293B", height=60, padx=24)
        action_bar.pack(fill="x", side="bottom")
        action_bar.pack_propagate(False)

        self.btn_cancel = tk.Button(action_bar, text="Cancel", command=self.destroy, font=("Segoe UI", 10), bg="#334155", fg="#FFFFFF", relief="flat", padx=16, pady=4, cursor="hand2")
        self.btn_cancel.pack(side="right", pady=14, padx=(8, 0))

        self.btn_install = tk.Button(action_bar, text="Install Now", command=self.do_install, font=("Segoe UI", 10, "bold"), bg="#2563EB", fg="#FFFFFF", relief="flat", padx=20, pady=4, cursor="hand2")
        self.btn_install.pack(side="right", pady=14)

    def browse_dir(self):
        chosen = filedialog.askdirectory(initialdir=self.install_dir_var.get(), title="Select WT Tools Installation Directory")
        if chosen:
            self.install_dir_var.set(normalize_dest_dir(chosen))

    def do_install(self):
        dest_dir = normalize_dest_dir(self.install_dir_var.get())
        if not dest_dir:
            messagebox.showerror("Error", "Please specify a valid installation directory.")
            return

        self.btn_install.config(state="disabled", text="Installing...")
        self.btn_cancel.config(state="disabled")
        self.prog_bar.pack(fill="x", pady=(10, 0))
        self.prog_bar["value"] = 15
        self.update()

        try:
            # 1. Close any running WT_Tools instances before copying files
            kill_running_wt_tools()

            # 2. Create Target Directory
            try:
                os.makedirs(dest_dir, exist_ok=True)
            except PermissionError:
                if not is_admin():
                    ans = messagebox.askyesno(
                        "Administrator Permission Required",
                        f"Writing to '{dest_dir}' requires Administrator privileges.\n\nWould you like to restart Setup as Administrator?"
                    )
                    if ans:
                        request_elevation()
                        return
                    else:
                        raise PermissionError(f"Access denied to '{dest_dir}'. Please choose another directory or run as Administrator.")
                else:
                    raise

            self.prog_bar["value"] = 30
            self.update()

            # 3. Locate Source WT_Tools.exe
            exe_src = None
            possible_sources = [
                os.path.join(self.curr_dir, "WT_Tools.exe"),
                os.path.join(self.curr_dir, "wt tools", "WT_Tools.exe"),
                os.path.join(self.curr_dir, "dist", "WT_Tools.exe"),
                os.path.join(self.bundle_dir, "WT_Tools.exe"),
            ]
            for p in possible_sources:
                if os.path.exists(p):
                    exe_src = p
                    break

            if not exe_src:
                raise FileNotFoundError("Could not find WT_Tools.exe in the installation package.")

            dest_exe = os.path.join(dest_dir, "WT_Tools.exe")
            
            # Robust file overwrite with retry and rename-fallback
            copied = False
            for attempt in range(3):
                try:
                    shutil.copy2(exe_src, dest_exe)
                    copied = True
                    break
                except PermissionError:
                    # Likely locked by running process! Try terminating and retrying
                    kill_running_wt_tools()
                    time.sleep(0.8)
                    try:
                        # Fallback: rename existing .exe to .old then write fresh .exe
                        old_temp = os.path.join(dest_dir, f"WT_Tools_{int(time.time())}.old")
                        if os.path.exists(dest_exe):
                            os.rename(dest_exe, old_temp)
                        shutil.copy2(exe_src, dest_exe)
                        copied = True
                        break
                    except Exception:
                        pass
                    time.sleep(0.5)

            if not copied:
                if not is_admin():
                    ans = messagebox.askyesno(
                        "Administrator Permission Required",
                        f"Updating WT_Tools in '{dest_dir}' requires Administrator privileges or closing active instances.\n\nRestart Setup as Administrator?"
                    )
                    if ans:
                        request_elevation()
                        return
                raise PermissionError(f"Cannot overwrite '{dest_exe}'. Please ensure WT Tools is closed in Task Manager, then click Install again.")

            self.prog_bar["value"] = 55
            self.update()

            # 4. Copy/Preserve database and configuration files
            db_src = os.path.join(self.curr_dir, "wt tools", "manual_biller.db")
            if not os.path.exists(db_src):
                db_src = os.path.join(self.curr_dir, "Waseem_Traders_Suite", "manual_biller.db")
            if not os.path.exists(db_src):
                db_src = os.path.join(self.curr_dir, "manual_biller.db")

            dest_db = os.path.join(dest_dir, "manual_biller.db")
            
            # SAFE DATA PROTECTION:
            # If DB already exists in destination, DO NOT OVERWRITE! Back it up as safety measure.
            if os.path.exists(dest_db):
                try:
                    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                    backup_name = os.path.join(dest_dir, f"manual_biller_backup_{ts}.db")
                    shutil.copy2(dest_db, backup_name)
                except Exception:
                    pass
            elif os.path.exists(db_src):
                # Fresh install: seed initial dataset
                try:
                    shutil.copy2(db_src, dest_db)
                except Exception:
                    pass

            # Copy icon asset
            icon_src = os.path.join(self.curr_dir, "wt tools", "app_icon.ico")
            if not os.path.exists(icon_src):
                icon_src = os.path.join(self.curr_dir, "Waseem_Traders_Suite", "static", "app_icon.ico")
            if not os.path.exists(icon_src):
                icon_src = os.path.join(self.curr_dir, "app_icon.ico")
            dest_icon = os.path.join(dest_dir, "app_icon.ico")
            if os.path.exists(icon_src):
                try:
                    shutil.copy2(icon_src, dest_icon)
                except Exception:
                    pass

            # Copy admin auth and config if available
            for cfg in ["admin_auth.json", "formator_config.json"]:
                for src_try in [os.path.join(self.curr_dir, "wt tools", cfg), os.path.join(self.curr_dir, cfg)]:
                    if os.path.exists(src_try):
                        dest_cfg = os.path.join(dest_dir, cfg)
                        if not os.path.exists(dest_cfg):
                            try:
                                shutil.copy2(src_try, dest_cfg)
                            except Exception:
                                pass
                        break

            self.prog_bar["value"] = 75
            self.update()

            # 5. Configure Documents Storage Architecture
            docs_dir = os.path.join(os.path.expanduser("~"), "Documents", "Waseem_Traders")
            onedrive_docs = os.path.join(os.environ.get("OneDrive", ""), "Documents", "Waseem_Traders")
            if os.path.exists(os.path.join(os.environ.get("OneDrive", ""), "Documents")):
                docs_dir = onedrive_docs

            for sub in ["Invoices", "Recovery_Reports", "Exports", "Backups", "Data"]:
                os.makedirs(os.path.join(docs_dir, sub), exist_ok=True)

            # If installed into protected directory, also seed DB to Documents/Data so standard users can write to it!
            docs_db = os.path.join(docs_dir, "Data", "manual_biller.db")
            if not os.path.exists(docs_db) and os.path.exists(db_src):
                try:
                    shutil.copy2(db_src, docs_db)
                except Exception:
                    pass

            # 6. Create Shortcuts
            target_icon = dest_icon if os.path.exists(dest_icon) else dest_exe

            # Desktop Shortcut
            if self.desktop_shortcut_var.get():
                desk_folder = os.path.join(os.path.expanduser("~"), "Desktop")
                if os.path.exists(os.path.join(os.environ.get("OneDrive", ""), "Desktop")):
                    desk_folder = os.path.join(os.environ.get("OneDrive", ""), "Desktop")
                desk_lnk = os.path.join(desk_folder, "WT Tools.lnk")
                self.create_windows_shortcut(desk_lnk, dest_exe, dest_dir, target_icon, "WT Tools - Business Suite")

            # Start Menu Shortcut
            if self.start_menu_var.get():
                appdata = os.environ.get("APPDATA", "")
                if appdata:
                    start_folder = os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "WT Tools")
                    os.makedirs(start_folder, exist_ok=True)
                    start_lnk = os.path.join(start_folder, "WT Tools.lnk")
                    self.create_windows_shortcut(start_lnk, dest_exe, dest_dir, target_icon, "WT Tools - Business Suite")

            self.prog_bar["value"] = 100
            self.update()

            messagebox.showinfo("Success", f"WT Tools v{APP_VERSION} has been successfully installed to:\n{dest_dir}\n\nYour existing billing data and databases are safely preserved.")

            # Launch app if selected
            if self.launch_after_var.get():
                try:
                    subprocess.Popen([dest_exe], cwd=dest_dir)
                except Exception:
                    os.startfile(dest_exe)

            self.destroy()

        except Exception as e:
            messagebox.showerror("Installation Error", f"Failed to complete installation:\n{str(e)}")
            self.btn_install.config(state="normal", text="Install Now")
            self.btn_cancel.config(state="normal")
            self.prog_bar.pack_forget()

    def create_windows_shortcut(self, lnk_path, target, work_dir, icon_path, description):
        try:
            ps_cmd = (
                f"$ws = New-Object -ComObject WScript.Shell; "
                f"$s = $ws.CreateShortcut('{lnk_path}'); "
                f"$s.TargetPath = '{target}'; "
                f"$s.WorkingDirectory = '{work_dir}'; "
                f"$s.IconLocation = '{icon_path}'; "
                f"$s.Description = '{description}'; "
                f"$s.Save();"
            )
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd], check=True, creationflags=0x08000000)
        except Exception as e:
            print(f"Could not create shortcut {lnk_path}: {e}")

if __name__ == '__main__':
    # Auto-request elevation if launched without admin rights
    if not is_admin():
        request_elevation()
    app = WTToolsInstaller()
    app.mainloop()
