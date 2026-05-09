#!/usr/bin/env python3
# termchat_server.py - Termchat Server (multi-user chat server)
#
# Usage:
#   python termchat_server.py -p 5000
#
# Dependencies:
#   pip install blessed
#

import socket
import threading
import sys
import time
import argparse
import queue
import re
from datetime import datetime

try:
    import blessed
except ImportError:
    print("Error: blessed library is required")
    print("Please run: pip install blessed")
    sys.exit(1)

try:
    from wcwidth import wcswidth
except ImportError:
    def wcswidth(s):
        width = 0
        for char in s:
            if ord(char) > 127:
                width += 2
            else:
                width += 1
        return width


def strip_ansi(text):
    """Remove ANSI escape sequences"""
    ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
    return ansi_escape.sub('', text)


class ChatServer:
    def __init__(self, port):
        self.port = port
        self.sock = None
        self.running = True
        self.clients = {}  # {conn: {"addr": addr, "name": name}}
        self.lock = threading.Lock()

        self.messages = []
        self.max_history = 1000
        self.msg_queue = queue.Queue()
        self.term = blessed.Terminal()

    def add_message(self, timestamp, sender, content, color):
        self.msg_queue.put((timestamp, sender, content, color))

    def log(self, msg, color='white'):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.add_message(timestamp, 'system', msg, color)

    def broadcast(self, msg, exclude=None):
        """Broadcast message to all clients"""
        with self.lock:
            for conn, info in list(self.clients.items()):
                if conn != exclude:
                    try:
                        conn.sendall(msg.encode('utf-8'))
                    except:
                        pass

    def split_text_to_lines(self, text, max_width):
        if not text:
            return [("", 0)]
        lines = []
        current_line = []
        current_width = 0
        for char in text:
            char_width = wcswidth(char) if ord(char) > 127 else 1
            if current_width + char_width > max_width and current_line:
                lines.append((''.join(current_line), current_width))
                current_line = [char]
                current_width = char_width
            else:
                current_line.append(char)
                current_width += char_width
        if current_line:
            lines.append((''.join(current_line), current_width))
        return lines

    def format_message_lines(self, msg_data, max_width):
        timestamp, sender, content, color = msg_data
        if sender == 'system':
            plain_text = f"[{timestamp}] {content}"
            lines = self.split_text_to_lines(plain_text, max_width)
            if color == 'yellow':
                return [(self.term.yellow + line + self.term.normal, line) for line, _ in lines]
            elif color == 'red':
                return [(self.term.red + line + self.term.normal, line) for line, _ in lines]
            elif color == 'green':
                return [(self.term.green + line + self.term.normal, line) for line, _ in lines]
            elif color == 'cyan':
                return [(self.term.cyan + line + self.term.normal, line) for line, _ in lines]
            else:
                return [(self.term.white + line + self.term.normal, line) for line, _ in lines]
        else:
            plain_text = f"[{timestamp}] {sender}: {content}"
            lines = self.split_text_to_lines(plain_text, max_width)
            if sender == "server":
                return [(self.term.green + line + self.term.normal, line) for line, _ in lines]
            else:
                return [(self.term.magenta + line + self.term.normal, line) for line, _ in lines]

    def draw_ui(self):
        height = self.term.height
        width = self.term.width

        # Header
        client_count = len(self.clients)
        header_text = f" Termchat Server | Port: {self.port} | Users: {client_count}"
        header_text = header_text[:width-1].ljust(width-1)

        sep_row = height - 5
        hint_row = height - 4
        input_row1 = height - 3
        input_row2 = height - 2
        input_row3 = height - 1
        msg_area_height = height - 7

        # Process message queue
        new_msgs = []
        try:
            while True:
                new_msgs.append(self.msg_queue.get_nowait())
        except queue.Empty:
            pass

        if new_msgs:
            self.messages.extend(new_msgs)
            if len(self.messages) > self.max_history:
                self.messages = self.messages[-self.max_history:]

        visible_msgs = self.messages[-msg_area_height:] if len(self.messages) > msg_area_height else self.messages

        output = []
        output.append(self.term.move(0, 0) + self.term.cyan + self.term.bold + header_text + self.term.normal)
        output.append(self.term.move(1, 0) + self.term.white + '─' * width + self.term.normal)

        # Message area
        current_row = 2
        total_lines_needed = 0
        msg_line_counts = []
        for msg in visible_msgs:
            lines = self.format_message_lines(msg, width - 1)
            msg_line_counts.append(len(lines))
            total_lines_needed += len(lines)

        skip_count = 0
        while total_lines_needed > msg_area_height and skip_count < len(visible_msgs):
            total_lines_needed -= msg_line_counts[skip_count]
            skip_count += 1

        for msg_idx in range(skip_count, len(visible_msgs)):
            if current_row >= sep_row:
                break
            lines = self.format_message_lines(visible_msgs[msg_idx], width - 1)
            for colored_line, _ in lines:
                if current_row >= sep_row:
                    break
                output.append(self.term.move(current_row, 0) + self.term.clear_eol + colored_line)
                current_row += 1

        while current_row < sep_row:
            output.append(self.term.move(current_row, 0) + self.term.clear_eol)
            current_row += 1

        # Bottom
        output.append(self.term.move(sep_row, 0) + self.term.white + '─' * width + self.term.normal)
        hint = " Ctrl+L:Clear | /quit:Exit | Enter:Broadcast ".center(width-1)
        output.append(self.term.move(hint_row, 0) + self.term.gray + hint + self.term.normal)

        # Input area
        prompt = "> "
        prompt_width = wcswidth(prompt)
        available_width = width - prompt_width - 1

        input_lines = self.split_text_to_lines(self.input_buffer, available_width)
        if len(input_lines) > 3:
            input_lines = input_lines[-3:]

        input_rows = [input_row1, input_row2, input_row3]
        for i, row in enumerate(input_rows):
            if i < len(input_lines):
                line_text, line_width = input_lines[i]
                if i == 0:
                    output.append(self.term.move(row, 0) + self.term.clear_eol +
                                 self.term.yellow + prompt + self.term.normal + line_text)
                else:
                    output.append(self.term.move(row, 0) + self.term.clear_eol +
                                 self.term.yellow + '  ' + self.term.normal + line_text)
            else:
                if i == 0:
                    output.append(self.term.move(row, 0) + self.term.clear_eol +
                                 self.term.yellow + prompt + self.term.normal)
                else:
                    output.append(self.term.move(row, 0) + self.term.clear_eol)

        last_line_idx = len(input_lines) - 1
        last_line_text, last_line_width = input_lines[last_line_idx] if input_lines else ("", 0)
        cursor_row = input_rows[last_line_idx]
        if last_line_idx == 0:
            cursor_col = prompt_width + last_line_width
        else:
            cursor_col = 2 + last_line_width

        output.append(self.term.move(cursor_row, cursor_col))
        print(''.join(output), end='', flush=True)

    def handle_client(self, conn, addr):
        """Handle individual client connection"""
        client_name = f"user_{addr[1]}"
        with self.lock:
            self.clients[conn] = {"addr": addr, "name": client_name}

        try:
            while self.running:
                data = conn.recv(4096)
                if not data:
                    break

                msg = data.decode('utf-8').strip()
                if not msg:
                    continue

                # Handle username setting
                if msg.startswith('/name '):
                    new_name = msg[6:].strip()
                    if new_name:
                        old_name = client_name
                        with self.lock:
                            if conn in self.clients:
                                self.clients[conn]["name"] = new_name
                        client_name = new_name
                        self.log(f"{old_name} renamed to {client_name}", "cyan")
                        self.broadcast(f"[Server] {old_name} is now known as {client_name}")
                    continue

                # Update client_name from stored value
                with self.lock:
                    if conn in self.clients:
                        client_name = self.clients[conn]["name"]

                timestamp = datetime.now().strftime("%H:%M:%S")
                self.add_message(timestamp, client_name, msg, 'magenta')
                # Broadcast to all clients (including sender for consistency)
                broadcast_msg = f"[{timestamp}] {client_name}: {msg}"
                self.broadcast(broadcast_msg)

        except Exception:
            pass
        finally:
            with self.lock:
                if conn in self.clients:
                    del self.clients[conn]
            self.log(f"{client_name} left", "yellow")
            self.broadcast(f"[Server] {client_name} left the chat")
            try:
                conn.close()
            except:
                pass

    def accept_connections(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(('0.0.0.0', self.port))
        self.sock.listen(10)

        self.log(f"Server listening on port {self.port}...", "cyan")

        while self.running:
            try:
                self.sock.settimeout(1.0)
                conn, addr = self.sock.accept()
                threading.Thread(target=self.handle_client, args=(conn, addr), daemon=True).start()
            except socket.timeout:
                continue
            except Exception as e:
                if self.running:
                    self.log(f"Accept error: {e}", "red")

    def run(self):
        self.input_buffer = ""
        self.log("Server started", "cyan")
        print(self.term.clear, end='', flush=True)

        threading.Thread(target=self.accept_connections, daemon=True).start()

        with self.term.cbreak():
            while self.running:
                try:
                    self.draw_ui()
                    key = self.term.inkey(timeout=0.2)

                    if not key:
                        continue

                    if key == '\x0c':
                        self.messages = []
                        try:
                            while True:
                                self.msg_queue.get_nowait()
                        except queue.Empty:
                            pass
                        print(self.term.clear, end='', flush=True)
                        continue

                    if key.code == self.term.KEY_ENTER or key == '\r' or key == '\n':
                        msg = self.input_buffer.strip()
                        self.input_buffer = ""

                        if msg.lower() == '/quit':
                            self.running = False
                            break

                        if msg:
                            timestamp = datetime.now().strftime("%H:%M:%S")
                            self.add_message(timestamp, "server", msg, "green")
                            broadcast_msg = f"[{timestamp}] server: {msg}"
                            self.broadcast(broadcast_msg)
                        continue

                    if key.code == self.term.KEY_BACKSPACE or key == '\x7f' or key == '\b':
                        if self.input_buffer:
                            self.input_buffer = self.input_buffer[:-1]
                        continue

                    if key == '\x03' or key == '\x04' or key.code == self.term.KEY_ESCAPE:
                        self.running = False
                        break

                    if key.isprintable():
                        self.input_buffer += str(key)

                except KeyboardInterrupt:
                    self.running = False
                    break

        self.shutdown()

    def shutdown(self):
        self.log("Shutting down...", "yellow")
        self.running = False

        with self.lock:
            for conn in list(self.clients.keys()):
                try:
                    conn.close()
                except:
                    pass
            self.clients.clear()

        if self.sock:
            try:
                self.sock.close()
            except:
                pass

        print(self.term.normal + self.term.clear)
        print("Server stopped")


def main():
    parser = argparse.ArgumentParser(description='Termchat Server (multi-user chat)')
    parser.add_argument('-p', '--port', type=int, default=5000, help='Server port (default: 5000)')
    args = parser.parse_args()

    server = ChatServer(args.port)
    try:
        server.run()
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()
