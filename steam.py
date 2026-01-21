import socket
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext, filedialog
import threading
import logging
import struct
import io
from datetime import datetime
from PIL import Image, ImageTk

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

HOST = '0.0.0.0'
PORT = 5555

class ControllerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Remote Lab Control – TEST / EDUCATION ONLY")
        self.root.geometry("1100x750")
        self.root.configure(bg='#f0f0f0')

        self.clients = {}  # addr_str -> {'sock': socket, 'mode': str, 'hostname': str}
        self.current_client = None
        self.screen_photo = None
        self.last_screen_img = None

        style = ttk.Style()
        style.configure('TButton', padding=8)
        style.configure('TLabel', background="#f0f0f0")

        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

        self._create_clients_tab()
        self._create_shell_tab()
        self._create_screen_tab()
        self._create_webcam_tab()
        self._create_audio_tab()

        threading.Thread(target=self.accept_loop, daemon=True).start()

    def _create_clients_tab(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text='Clients')

        ttk.Label(tab, text="Connected Devices:").grid(row=0, column=0, padx=10, pady=8, sticky='w')
        self.client_listbox = tk.Listbox(tab, height=15, width=60, font=('Consolas', 10))
        self.client_listbox.grid(row=1, column=0, padx=10, pady=5, columnspan=2, sticky='nsew')
        self.client_listbox.bind('<<ListboxSelect>>', self.on_select_client)

        btn_frame = ttk.Frame(tab)
        btn_frame.grid(row=2, column=0, columnspan=2, pady=10)
        ttk.Button(btn_frame, text="Refresh List", command=self.refresh_list).pack(side='left', padx=5)
        ttk.Button(btn_frame, text="Disconnect Selected", command=self.disconnect_current).pack(side='left', padx=5)

        tab.columnconfigure(0, weight=1)

    def _create_shell_tab(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text='Shell & Messages')

        ttk.Label(tab, text="Command:").grid(row=0, column=0, padx=10, pady=5, sticky='w')
        self.cmd_entry = ttk.Entry(tab, width=80)
        self.cmd_entry.grid(row=1, column=0, padx=10, pady=5, sticky='ew')
        self.cmd_entry.bind("<Return>", lambda e: self.send_cmd())

        ttk.Button(tab, text="Execute Command", command=self.send_cmd).grid(row=2, column=0, pady=8, sticky='w')

        ttk.Label(tab, text="Pop-up Message:").grid(row=3, column=0, padx=10, pady=8, sticky='w')
        self.popup_entry = ttk.Entry(tab, width=80)
        self.popup_entry.grid(row=4, column=0, padx=10, pady=5, sticky='ew')
        ttk.Button(tab, text="Send Pop-up", command=self.send_popup).grid(row=5, column=0, pady=8, sticky='w')

        self.cmd_output = scrolledtext.ScrolledText(tab, height=22, width=95, font=('Consolas', 10))
        self.cmd_output.grid(row=6, column=0, padx=10, pady=10, sticky='nsew')

        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(6, weight=1)

    def _create_screen_tab(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text='Screen')

        self.screen_label = tk.Label(tab, bg='black', text="Select a client in 'screen' mode\n(or any client after removing mode check)")
        self.screen_label.pack(expand=True, fill='both', pady=10)

        btn_frame = ttk.Frame(tab)
        btn_frame.pack(pady=10)
        ttk.Button(btn_frame, text="Save Current Snapshot", command=self.save_snapshot).pack(side='left', padx=10)
        ttk.Button(btn_frame, text="Request Fresh Screenshot", command=self.request_snapshot).pack(side='left', padx=10)

    def _create_webcam_tab(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text='Webcam')
        self.cam_label = tk.Label(tab, bg='black', text="Select a client in 'webcam' mode")
        self.cam_label.pack(expand=True, fill='both', pady=10)

    def _create_audio_tab(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text='Audio')

        ttk.Label(tab, text="Live Microphone Stream").pack(pady=15)
        self.audio_status = ttk.Label(tab, text="Not listening", font=('Arial', 12))
        self.audio_status.pack(pady=5)

        btn_frame = ttk.Frame(tab)
        btn_frame.pack(pady=10)
        ttk.Button(btn_frame, text="Start Listening", command=self.start_audio).pack(side='left', padx=10)
        ttk.Button(btn_frame, text="Stop Listening", command=self.stop_audio).pack(side='left', padx=10)

    def accept_loop(self):
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((HOST, PORT))
        server.listen(10)
        logging.info(f"Listening on {HOST}:{PORT}")

        while True:
            try:
                sock, addr = server.accept()
                addr_str = f"{addr[0]}:{addr[1]}"
                self.clients[addr_str] = {'sock': sock, 'mode': None, 'hostname': 'unknown'}
                logging.info(f"Connection from {addr_str}")
                self.root.after(0, self.refresh_list)
                threading.Thread(target=self.handle_client, args=(addr_str,), daemon=True).start()
            except Exception as e:
                logging.error(f"Accept error: {e}")
                break

    def handle_client(self, addr_str):
        sock = self.clients[addr_str]['sock']
        sock.settimeout(35)

        try:
            while addr_str in self.clients:
                header = sock.recv(4)
                if len(header) < 4:
                    break
                length = struct.unpack('!I', header)[0]

                data = b''
                while len(data) < length:
                    chunk = sock.recv(length - len(data))
                    if not chunk:
                        raise ConnectionError("Connection closed mid-payload")
                    data += chunk

                if self.clients[addr_str]['mode'] is None:
                    # Mode + hostname
                    try:
                        mode = data.decode('utf-8', errors='ignore').strip()
                        if mode in ['screen', 'webcam', 'audio', 'command']:
                            self.clients[addr_str]['mode'] = mode
                            logging.info(f"{addr_str} → mode: {mode}")

                            # Expect hostname next (sent right after OK)
                            sock.send(b"OK")
                            h_header = sock.recv(4)
                            if len(h_header) == 4:
                                h_len = struct.unpack('!I', h_header)[0]
                                h_data = b''
                                while len(h_data) < h_len:
                                    chunk = sock.recv(h_len - len(h_data))
                                    if not chunk: break
                                    h_data += chunk
                                hostname = h_data.decode('utf-8', errors='ignore').strip() or 'unknown'
                                self.clients[addr_str]['hostname'] = hostname
                                logging.info(f"{addr_str} hostname: {hostname}")
                            self.root.after(0, self.refresh_list)
                        else:
                            logging.warning(f"Invalid mode from {addr_str}: {mode}")
                            break
                    except:
                        break
                else:
                    mode = self.clients[addr_str]['mode']
                    if mode in ('screen', 'webcam'):
                        self.display_image(data, mode)
                    elif mode == 'audio':
                        self.play_audio_chunk(data)
                    elif mode == 'command':
                        self.cmd_output.insert(tk.END, data.decode('utf-8', errors='ignore') + '\n')
                        self.cmd_output.see(tk.END)

        except Exception as e:
            logging.error(f"Client {addr_str} error: {e}")
        finally:
            sock.close()
            if addr_str in self.clients:
                del self.clients[addr_str]
            self.root.after(0, self.refresh_list)

    def display_image(self, jpeg_data, mode):
        try:
            img = Image.open(io.BytesIO(jpeg_data))
            img_resized = img.resize((900, 675), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(img_resized)

            label = self.screen_label if mode == 'screen' else self.cam_label
            label.config(image=photo, text="")
            label.image = photo

            if mode == 'screen':
                self.last_screen_img = img  # full res for saving
        except Exception as e:
            logging.error(f"Image display error: {e}")

    def play_audio_chunk(self, audio_data):
        if not hasattr(self, 'audio_stream') or not self.audio_stream:
            return
        try:
            self.audio_stream.write(audio_data)
        except:
            pass

    def start_audio(self):
        if not self.current_client:
            messagebox.showwarning("Error", "Select a client first")
            return
        self.audio_running = True
        self.audio_status.config(text="Listening...")
        import pyaudio
        p = pyaudio.PyAudio()
        self.audio_stream = p.open(format=pyaudio.paInt16, channels=1, rate=44100,
                                   output=True, frames_per_buffer=4096)

    def stop_audio(self):
        self.audio_running = False
        self.audio_status.config(text="Not listening")
        if hasattr(self, 'audio_stream') and self.audio_stream:
            self.audio_stream.stop_stream()
            self.audio_stream.close()
            self.audio_stream = None

    def send_cmd(self):
        if not self.current_client:
            messagebox.showwarning("Error", "Select a client first")
            return
        cmd = self.cmd_entry.get().strip()
        if not cmd:
            return
        try:
            sock = self.clients[self.current_client]['sock']
            data = cmd.encode('utf-8')
            sock.sendall(struct.pack('!I', len(data)) + data)
            self.cmd_output.insert(tk.END, f"> {cmd}\n")
            self.cmd_output.see(tk.END)
            self.cmd_entry.delete(0, tk.END)
        except Exception as e:
            messagebox.showerror("Send Failed", str(e))

    def send_popup(self):
        if not self.current_client:
            messagebox.showwarning("Error", "Select a client first")
            return
        msg = self.popup_entry.get().strip()
        if not msg:
            return
        cmd = f"popup:{msg}"
        try:
            sock = self.clients[self.current_client]['sock']
            data = cmd.encode('utf-8')
            sock.sendall(struct.pack('!I', len(data)) + data)
            self.cmd_output.insert(tk.END, f"[POPUP] {msg}\n")
            self.cmd_output.see(tk.END)
            self.popup_entry.delete(0, tk.END)
        except Exception as e:
            messagebox.showerror("Send Failed", str(e))

    def request_snapshot(self):
        if not self.current_client:
            messagebox.showwarning("Error", "Select a client first")
            return
        try:
            sock = self.clients[self.current_client]['sock']
            cmd = "snapshot".encode('utf-8')
            sock.sendall(struct.pack('!I', len(cmd)) + cmd)
            self.cmd_output.insert(tk.END, "> Requested fresh snapshot\n")
            self.cmd_output.see(tk.END)
        except Exception as e:
            messagebox.showerror("Error", f"Failed to request snapshot: {e}")

    def save_snapshot(self):
        if self.last_screen_img is None:
            messagebox.showwarning("No Image", "No screen image available yet")
            return

        hostname = self.clients.get(self.current_client, {}).get('hostname', 'unknown')
        addr_clean = self.current_client.replace(':', '_').replace('.', '_')
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"snapshot_{hostname}_{addr_clean}_{timestamp}.png"

        file_path = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[("PNG files", "*.png"), ("All files", "*.*")],
            initialfile=default_name,
            title="Save Snapshot"
        )
        if file_path:
            try:
                self.last_screen_img.save(file_path)
                messagebox.showinfo("Saved", f"Saved to:\n{file_path}")
            except Exception as e:
                messagebox.showerror("Save Error", str(e))

    def on_select_client(self, event):
        selection = self.client_listbox.curselection()
        if selection:
            item = self.client_listbox.get(selection[0])
            self.current_client = item.split('  ')[0]  # take addr part

    def refresh_list(self):
        self.client_listbox.delete(0, tk.END)
        for addr in sorted(self.clients):
            info = self.clients[addr]
            mode = info.get('mode', 'unknown')
            hostname = info.get('hostname', 'unknown')
            line = f"{addr}  [{mode}]  {hostname}"
            self.client_listbox.insert(tk.END, line)

    def disconnect_current(self):
        if not self.current_client or self.current_client not in self.clients:
            return
        try:
            self.clients[self.current_client]['sock'].close()
        except:
            pass
        del self.clients[self.current_client]
        self.current_client = None
        self.refresh_list()

if __name__ == "__main__":
    root = tk.Tk()
    app = ControllerApp(root)
    root.mainloop()