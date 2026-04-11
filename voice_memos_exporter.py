import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import sqlite3
import os
import shutil
from datetime import datetime, timedelta, timezone
import re
import subprocess
import time

class VoiceMemosExporter:
    def __init__(self, root):
        self.root = root
        self.root.title("Voice Memos Exporter")
        
        # Configure root window
        self.root.geometry("1000x600")
        self.root.minsize(800, 400)
        
        # Variables
        self.selected_items = set()
        self.recording_lookup = {}
        self.db_path = os.path.expanduser("~/Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings/CloudRecordings.db")
        self.recordings_path = os.path.dirname(self.db_path)
        self.search_var = tk.StringVar()
        
        # Create GUI elements
        self.create_widgets()
        
        # Now bind the search trace
        self.search_var.trace_add('write', self.filter_recordings)
        
        # Load recordings
        self.load_recordings()

    def apple_timestamp_to_local_datetime(self, apple_timestamp):
        """Convert Apple epoch seconds (2001-01-01 UTC) to local time."""
        return (
            datetime(2001, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=apple_timestamp)
        ).astimezone()

    def open_security_preferences(self):
        """Open System Preferences at Security & Privacy > Privacy > Full Disk Access"""
        try:
            subprocess.run(['open', 'x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles'])
        except Exception as e:
            print(f"Error opening System Preferences: {e}")

    def show_permissions_dialog(self):
        """Show a custom dialog with instructions for granting Full Disk Access"""
        dialog = tk.Toplevel(self.root)
        dialog.title("Full Disk Access Required")
        dialog.geometry("500x500")  # Increased height
        dialog.minsize(500, 500)  # Set minimum size
        dialog.transient(self.root)
        dialog.grab_set()

        # Main container frame
        main_frame = ttk.Frame(dialog)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

        warning_label = ttk.Label(main_frame, text="⚠️", font=('TkDefaultFont', 48))
        warning_label.pack(pady=10)

        ttk.Label(main_frame, text="Full Disk Access Required", font=('TkDefaultFont', 14, 'bold')).pack(pady=5)
        
        instructions = ttk.Frame(main_frame)
        instructions.pack(fill=tk.BOTH, expand=True, pady=10)
        
        steps = [
            "1. Click 'Open Security Settings' below",
            "2. Click the lock 🔒 icon to make changes",
            "3. Click + to add an application",
            "4. Navigate to and select 'Voice Memos Exporter'",
            "   (the current application you're using)",
            "5. Select the application and click Open",
            "6. Ensure the checkbox next to the application is selected",
            "7. Restart this application"
        ]
        
        for step in steps:
            ttk.Label(instructions, text=step, wraplength=400).pack(anchor='w', pady=2)

        # Button frame at the bottom
        button_frame = ttk.Frame(main_frame)
        button_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=(20, 0))
        
        # Configure button frame columns
        button_frame.columnconfigure(0, weight=1)
        button_frame.columnconfigure(1, weight=1)
        
        # Add buttons with grid
        ttk.Button(button_frame, text="Open Security Settings", 
                  command=lambda: [self.open_security_preferences(), dialog.destroy()]).grid(row=0, column=0, padx=5, sticky='e')
        ttk.Button(button_frame, text="Close", 
                  command=dialog.destroy).grid(row=0, column=1, padx=5, sticky='w')

    def create_widgets(self):
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        
        # Search frame
        search_frame = ttk.Frame(main_frame)
        search_frame.grid(row=0, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0, 10))
        ttk.Label(search_frame, text="Search:").pack(side=tk.LEFT)
        ttk.Entry(search_frame, textvariable=self.search_var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(5, 0))
        
        # Create treeview with title column
        self.tree = ttk.Treeview(main_frame, columns=('title', 'date', 'duration', 'checked'), show='headings')
        self.tree.grid(row=1, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Configure treeview columns
        self.tree.heading('title', text='Title')
        self.tree.heading('date', text='Date')
        self.tree.heading('duration', text='Duration')
        self.tree.heading('checked', text='Select ☐')
        
        self.tree.column('title', width=300)
        self.tree.column('date', width=200)
        self.tree.column('duration', width=100)
        self.tree.column('checked', width=80, anchor='center')
        
        # Style configuration for better visibility
        style = ttk.Style()
        style.configure("Treeview", rowheight=25)
        
        # Add scrollbar
        scrollbar = ttk.Scrollbar(main_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.grid(row=1, column=2, sticky=(tk.N, tk.S))
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        # Button frame with descriptions
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=2, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(10, 0))
        
        # Left side buttons with descriptions
        left_frame = ttk.Frame(button_frame)
        left_frame.pack(side=tk.LEFT)
        
        ttk.Button(left_frame, text="Select All", command=self.select_all).pack(side=tk.LEFT, padx=5)
        ttk.Button(left_frame, text="Deselect All", command=self.deselect_all).pack(side=tk.LEFT, padx=5)
        ttk.Label(left_frame, text="Click checkbox column to select individual items").pack(side=tk.LEFT, padx=10)
        
        # Right side export button
        ttk.Button(button_frame, text="Export Selected", command=self.export_selected).pack(side=tk.RIGHT, padx=5)
        
        # Configure grid weights
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(1, weight=1)
        
        # Bind click event
        self.tree.bind('<Button-1>', self.on_click)

    def filter_recordings(self, *args):
        """Filter recordings based on search term"""
        search_term = self.search_var.get().lower()
        
        # Store current items that are checked
        checked_items = {
            self.recording_lookup[item]['path']
            for item in self.tree.get_children()
            if self.tree.item(item)['values'][3] == '☑' and item in self.recording_lookup
        }
        
        # Clear the tree view
        self.tree.delete(*self.tree.get_children())
        self.recording_lookup.clear()
        
        # Reconnect to database and reload all items
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT ZPATH, ZENCRYPTEDTITLE, ZDATE, ZDURATION 
                FROM ZCLOUDRECORDING 
                ORDER BY ZDATE ASC
            """)
            
            for path, title, date, duration in cursor.fetchall():
                if path:  # Only process if path exists
                    # Use title if available, otherwise use filename
                    display_title = title if title else os.path.splitext(os.path.basename(path))[0]
                    
                    # Convert Apple timestamp to local time
                    date_obj = self.apple_timestamp_to_local_datetime(date)
                    date_str = date_obj.strftime("%Y-%m-%d %H:%M:%S")
                    
                    # Format duration
                    duration_str = f"{int(duration // 60)}:{int(duration % 60):02d}"
                    
                    # Only insert if it matches the search term (if there is one)
                    if not search_term or any(search_term in str(value).lower() 
                       for value in [display_title, date_str, duration_str]):
                        # Insert with the appropriate checked state
                        check_mark = '☑' if path in checked_items else '☐'
                        item_id = self.tree.insert('', 'end', values=(display_title, date_str, duration_str, check_mark))
                        self.recording_lookup[item_id] = {
                            'path': path,
                            'date_obj': date_obj,
                            'title': display_title,
                        }
            
            conn.close()
            
        except sqlite3.Error as e:
            messagebox.showerror("Database Error", f"Error accessing database: {str(e)}")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred: {str(e)}")


    def load_recordings(self):
        try:
            # Connect to database
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Query recordings with title
            cursor.execute("""
                SELECT ZPATH, ZENCRYPTEDTITLE, ZDATE, ZDURATION 
                FROM ZCLOUDRECORDING 
                ORDER BY ZDATE ASC
            """)
            
            # Clear existing items
            for item in self.tree.get_children():
                self.tree.delete(item)
            self.recording_lookup.clear()
            
            # Insert recordings into treeview
            for path, title, date, duration in cursor.fetchall():
                if path:  # Only process if path exists
                    # Use title if available, otherwise use filename
                    display_title = title if title else os.path.splitext(os.path.basename(path))[0]
                    
                    # Convert Apple timestamp to local time
                    date_obj = self.apple_timestamp_to_local_datetime(date)
                    date_str = date_obj.strftime("%Y-%m-%d %H:%M:%S")
                    
                    # Format duration
                    duration_str = f"{int(duration // 60)}:{int(duration % 60):02d}"
                    
                    # Insert into treeview
                    item_id = self.tree.insert('', 'end', values=(display_title, date_str, duration_str, '☐'), tags=('unchecked',))
                    self.recording_lookup[item_id] = {
                        'path': path,
                        'date_obj': date_obj,
                        'title': display_title,
                    }
            
            conn.close()
            
        except sqlite3.Error as e:
            self.show_permissions_dialog()
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred: {str(e)}")

    def on_click(self, event):
        region = self.tree.identify("region", event.x, event.y)
        if region == "cell":
            column = self.tree.identify_column(event.x)
            if column == "#4":  # Check if clicking the 'checked' column
                item = self.tree.identify_row(event.y)
                self.toggle_item(item)

    def toggle_item(self, item):
        if item in self.selected_items:
            self.selected_items.remove(item)
            self.tree.set(item, 'checked', '☐')
        else:
            self.selected_items.add(item)
            self.tree.set(item, 'checked', '☑')

    def select_all(self):
        all_items = self.tree.get_children()
        for item in all_items:
            self.selected_items.add(item)
            self.tree.set(item, 'checked', '☑')
        self.tree.selection_set(all_items)

    def deselect_all(self):
        for item in self.selected_items:
            self.tree.set(item, 'checked', '☐')
        self.selected_items.clear()
        self.tree.selection_remove(*self.tree.get_children())

    def set_export_file_dates(self, file_path, date_obj):
        """Set the exported file timestamps to match the Voice Memo metadata date."""
        unix_timestamp = date_obj.timestamp()
        os.utime(file_path, (unix_timestamp, unix_timestamp))

        setfile_date = date_obj.strftime("%m/%d/%Y %H:%M:%S")
        subprocess.run(
            ["SetFile", "-d", setfile_date, "-m", setfile_date, file_path],
            check=True,
        )

    def refresh_export_progress(self, progress_window, force=False):
        """Throttle progress dialog redraws to keep large exports responsive."""
        now = time.monotonic()
        last_refresh = getattr(self, "_last_progress_refresh", 0.0)
        if force or (now - last_refresh) >= 0.1:
            progress_window.update_idletasks()
            self._last_progress_refresh = now

    def export_selected(self):
        if not self.selected_items:
            messagebox.showwarning("No Selection", "Please select at least one recording to export.")
            return
        
        # Ask for export directory
        export_dir = filedialog.askdirectory(title="Select Export Directory")
        if not export_dir:
            return
            
        try:
            # Create progress bar
            progress_window = tk.Toplevel(self.root)
            progress_window.title("Exporting...")
            progress_window.geometry("420x180")
            progress_window.transient(self.root)
            
            progress_label = ttk.Label(progress_window, text="Preparing export...")
            progress_label.pack(pady=(10, 5))

            progress_detail_label = ttk.Label(progress_window, text="", wraplength=380)
            progress_detail_label.pack(pady=(0, 5), padx=20)
            
            progress_var = tk.DoubleVar()
            progress_bar = ttk.Progressbar(progress_window, variable=progress_var, maximum=len(self.selected_items))
            progress_bar.pack(pady=10, padx=20, fill=tk.X)
            
            exported_count = 0
            failed = []
            self._last_progress_refresh = 0.0
            export_items = sorted(
                self.selected_items,
                key=lambda item: (
                    self.recording_lookup.get(item, {}).get(
                        'date_obj', datetime.max.replace(tzinfo=timezone.utc)
                    ),
                    self.recording_lookup.get(item, {}).get('title', ''),
                ),
            )
            total_items = len(export_items)
            for index, item in enumerate(export_items, start=1):
                recording = self.recording_lookup.get(item)
                if not recording:
                    failed.append(self.tree.item(item)['values'][0])
                    progress_var.set(exported_count + len(failed))
                    progress_label.config(text=f"Processing recording {index} of {total_items}")
                    progress_detail_label.config(text="Skipping an item because its metadata is unavailable.")
                    self.refresh_export_progress(progress_window)
                    continue

                title = recording['title']
                date_obj = recording['date_obj']
                progress_label.config(text=f"Exporting recording {index} of {total_items}")
                progress_detail_label.config(text=title)
                self.refresh_export_progress(progress_window)

                try:
                    source_path = os.path.join(self.recordings_path, recording['path'])
                    if os.path.exists(source_path):
                        # Create destination path with original filename
                        _, ext = os.path.splitext(source_path)
                        dest_path = os.path.join(export_dir, f"{title}{ext}")

                        # Handle duplicate filenames
                        base, ext = os.path.splitext(dest_path)
                        counter = 1
                        while os.path.exists(dest_path):
                            dest_path = f"{base}_{counter}{ext}"
                            counter += 1

                        # Copy file and align timestamps to Voice Memos metadata
                        shutil.copyfile(source_path, dest_path)
                        self.set_export_file_dates(dest_path, date_obj)
                        exported_count += 1
                    else:
                        failed.append(title)
                except Exception:
                    failed.append(title)

                # Update progress
                progress_var.set(exported_count + len(failed))
                progress_label.config(
                    text=f"Processed {exported_count + len(failed)} of {total_items} recordings"
                )
                progress_detail_label.config(
                    text=f"Exported: {exported_count}    Failed: {len(failed)}"
                )
                self.refresh_export_progress(progress_window, force=(index == total_items))

            progress_window.destroy()

            if failed:
                failed_list = "\n".join(f"  - {name}" for name in failed)
                messagebox.showwarning(
                    "Export Partially Complete",
                    f"Exported {exported_count} recording(s) to {export_dir}\n\n"
                    f"Failed to export {len(failed)} recording(s):\n{failed_list}"
                )
            else:
                messagebox.showinfo("Export Complete", f"Successfully exported {exported_count} recordings to {export_dir}")
            
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred during export: {str(e)}")

def main():
    root = tk.Tk()
    app = VoiceMemosExporter(root)
    root.mainloop()

if __name__ == "__main__":
    main()
