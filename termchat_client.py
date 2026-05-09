#!/usr/bin/env python3
# termchat_client.py - Termchat Client (connect to server)
#
# Usage:
#   python termchat_client.py -s 192.168.1.5 -p 5000 -n alice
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

# pypinyin for Chinese to Pinyin conversion
try:
    from pypinyin import lazy_pinyin
    HAS_PYPINYIN = True
except ImportError:
    HAS_PYPINYIN = False


def to_pinyin(text):
    """Convert Chinese text to pinyin"""
    if not HAS_PYPINYIN:
        return text
    has_chinese = any('\u4e00' <= char <= '\u9fff' for char in text)
    if not has_chinese:
        return text
    return ' '.join(lazy_pinyin(text))


def strip_ansi(text):
    """Remove ANSI escape sequences"""
    ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
    return ansi_escape.sub('', text)


class ChatClient:
    def __init__(self, server_host, server_port, name=None, pinyin=False):
        self.server_host = server_host
        self.server_port = server_port
        self.name = name
        self.pinyin = pinyin
        self.sock = None
        self.running = True
        self.connected = False

        self.messages = []
        self.max_history = 1000
        self.input_buffer = ""
        self.msg_queue = queue.Queue()
        self.term = blessed.Terminal()

    def add_message(self, timestamp, sender, content, color):
        self.msg_queue.put((timestamp, sender, content, color))

    def log(self, msg, color='white'):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.add_message(timestamp, 'system', msg, color)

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
            if sender == "me":
                return [(self.term.green + line + self.term.normal, line) for line, _ in lines]
            else:
                return [(self.term.magenta + line + self.term.normal, line) for line, _ in lines]

    def draw_ui(self):
        height = self.term.height
        width = self.term.width

        status = "Connected" if self.connected else "Disconnected"
        header_text = f" Termchat Client | Server: {self.server_host}:{self.server_port} | {status}"
        header_text = header_text[:width-1].ljust(width-1)

        sep_row = height - 5
        hint_row = height - 4
        input_row1 = height - 3
        input_row2 = height - 2
        input_row3 = height - 1
        msg_area_height = height - 7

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

        output.append(self.term.move(sep_row, 0) + self.term.white + '─' * width + self.term.normal)
        hint = " Ctrl+L:Clear | /quit:Exit | Enter:Send ".center(width-1)
        output.append(self.term.move(hint_row, 0) + self.term.gray + hint + self.term.normal)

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

    def receive_messages(self):
        """Receive messages from server and parse them"""
        while self.running:
            try:
                if not self.sock:
                    time.sleep(0.5)
                    continue

                data = self.sock.recv(4096)
                if not data:
                    self.log("Disconnected from server", "red")
                    self.connected = False
                    self.sock = None
                    continue

                msg = data.decode('utf-8').strip()
                if not msg:
                    continue

                # Parse server broadcast format: [HH:MM:SS] sender: content
                # or [Server] system messages
                if msg.startswith('['):
                    try:
                        # Find the closing bracket for timestamp
                        close_bracket = msg.index(']')
                        timestamp = msg[1:close_bracket]
                        rest = msg[close_bracket+2:]  # skip '] '

                        # Check if it's a system message from [Server]
                        if rest.startswith('[Server]'):
                            content = rest[9:]  # skip '[Server] '
                            self.add_message(timestamp, 'system', content, 'cyan')
                        elif ': ' in rest:
                            sender, content = rest.split(': ', 1)
                            # Check if this message is from "me"
                            if sender == self.name:
                                self.add_message(timestamp, 'me', content, 'green')
                            else:
                                self.add_message(timestamp, sender, content, 'magenta')
                        else:
                            # No colon, treat as system message
                            self.add_message(timestamp, 'system', rest, 'white')
                    except (ValueError, IndexError):
                        # Parse failed, log as plain text
                        self.log(msg, "white")
                else:
                    self.log(msg, "white")

            except ConnectionResetError:
                self.log("Connection reset", "red")
                self.connected = False
                self.sock = None
            except Exception:
                if self.running:
                    time.sleep(0.5)

    def connect_to_server(self):
        while self.running and not self.connected:
            try:
                self.log(f"Connecting to {self.server_host}:{self.server_port}...", "yellow")
                self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self.sock.settimeout(5)
                self.sock.connect((self.server_host, self.server_port))
                self.connected = True
                # Send username to server if specified
                if self.name:
                    try:
                        self.sock.sendall(f"/name {self.name}".encode('utf-8'))
                        time.sleep(0.1)  # Give server time to process
                    except:
                        pass
                self.log("Connected to server!", "green")
                return True
            except (ConnectionRefusedError, socket.timeout):
                self.log("Connection failed, retry in 3s...", "yellow")
                time.sleep(3)
            except Exception as e:
                self.log(f"Connection error: {e}", "red")
                time.sleep(3)
        return False

    def run(self):
        self.input_buffer = ""
        self.log("Client started", "cyan")
        print(self.term.clear, end='', flush=True)

        threading.Thread(target=self.connect_to_server, daemon=True).start()
        threading.Thread(target=self.receive_messages, daemon=True).start()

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
                            display_msg = to_pinyin(msg) if self.pinyin else msg
                            if self.connected and self.sock:
                                try:
                                    self.sock.sendall(display_msg.encode('utf-8'))
                                    # Don't add to UI here - wait for server broadcast
                                    # Server will broadcast back and we'll display it then
                                except Exception as e:
                                    self.log(f"Send failed: {e}", "red")
                            else:
                                self.log("Not connected, message not sent", "yellow")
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

        if self.sock:
            try:
                self.sock.close()
            except:
                pass

        print(self.term.normal + self.term.clear)
        print("Client stopped")


def main():
    parser = argparse.ArgumentParser(description='Termchat Client (connect to server)')
    parser.add_argument('-s', '--server', type=str, default='127.0.0.1', help='Server host (default: 127.0.0.1)')
    parser.add_argument('-p', '--port', type=int, default=5000, help='Server port (default: 5000)')
    parser.add_argument('-n', '--name', type=str, default=None, help='Your username (default: auto-generated)')
    parser.add_argument('--pinyin', action='store_true', help='Auto-convert Chinese to pinyin')
    args = parser.parse_args()

    client = ChatClient(args.server, args.port, name=args.name, pinyin=args.pinyin)
    try:
        client.run()
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()
