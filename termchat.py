#!/usr/bin/env python3
# termchat.py - P2P Terminal Chat (blessed version)
#
# Usage:
#   1. Install dependencies:
#      pip install blessed pypinyin
#
#      Offline install:
#      pip install --no-index --find-links=. blessed pypinyin
#
#      If pypinyin is not installed, Chinese text will be sent as-is
#
#   5. Enable pinyin conversion:
#      python termchat.py -p 5000 --connect 192.168.1.5:5000 --pinyin
#
#   2. Start server (listen mode):
#      python termchat.py -p 5000
#
#   3. Start client (connect to peer):
#      python termchat.py -p 5000 --connect 192.168.1.5:5000
#
#   4. Start both sides (mutual connect):
#      # Host A (IP: 192.168.1.10)
#      python termchat.py -p 5000 --connect 192.168.1.20:5000
#      
#      # Host B (IP: 192.168.1.20)
#      python termchat.py -p 5000 --connect 192.168.1.10:5000
#
# Shortcuts:
#   Ctrl+L  - Clear screen
#   Enter   - Send message
#   Backspace - Delete char
#   Ctrl+C / Ctrl+D / Esc - Exit
#   /quit   - Quit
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
    """Convert Chinese text to pinyin, return original if no pypinyin"""
    if not HAS_PYPINYIN:
        return text
    has_chinese = any('一' <= char <= '鿿' for char in text)
    if not has_chinese:
        return text
    return ' '.join(lazy_pinyin(text))


def strip_ansi(text):
    """Remove ANSI escape sequences"""
    ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
    return ansi_escape.sub('', text)


class P2PChat:
    def __init__(self, local_port, peer_host=None, peer_port=None, pinyin=False):
        self.local_port = local_port
        self.peer_host = peer_host
        self.peer_port = peer_port
        self.pinyin = pinyin
        self.sock = None
        self.conn = None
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

    def print_msg(self, sender, msg):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.add_message(timestamp, sender, msg, 'green' if sender == "send" else 'magenta')

    def get_display_width(self, text):
        plain = strip_ansi(text)
        return wcswidth(plain) if plain else 0

    def split_text_to_lines(self, text, max_width):
        """Split text into lines by display width"""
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
        """Format message into multiple colored lines"""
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

            if sender == "send":
                return [(self.term.green + line + self.term.normal, line) for line, _ in lines]
            else:
                return [(self.term.magenta + line + self.term.normal, line) for line, _ in lines]

    def draw_ui(self):
        height = self.term.height
        width = self.term.width

        # Header
        header_text = f" Termchat | Port: {self.local_port}"
        if self.peer_host:
            status = f"Connected to {self.peer_host}:{self.peer_port}" if self.connected else f"Connecting to {self.peer_host}:{self.peer_port}..."
            header_text += f" | {status}"
        else:
            header_text += " | Listening..."

        header_text = header_text[:width-1].ljust(width-1)

        # Bottom layout: sep + hint + 3 input lines = 5 rows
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

        # Message area with auto-wrap
        current_row = 2

        # Calculate total lines for visible messages
        total_lines_needed = 0
        msg_line_counts = []
        for msg in visible_msgs:
            lines = self.format_message_lines(msg, width - 1)
            msg_line_counts.append(len(lines))
            total_lines_needed += len(lines)

        # Skip messages from beginning if too many
        skip_count = 0
        while total_lines_needed > msg_area_height and skip_count < len(visible_msgs):
            total_lines_needed -= msg_line_counts[skip_count]
            skip_count += 1

        # Render messages that fit
        for msg_idx in range(skip_count, len(visible_msgs)):
            if current_row >= sep_row:
                break
            lines = self.format_message_lines(visible_msgs[msg_idx], width - 1)
            for colored_line, _ in lines:
                if current_row >= sep_row:
                    break
                output.append(self.term.move(current_row, 0) + self.term.clear_eol + colored_line)
                current_row += 1

        # Clear remaining lines
        while current_row < sep_row:
            output.append(self.term.move(current_row, 0) + self.term.clear_eol)
            current_row += 1

        # Bottom area
        output.append(self.term.move(sep_row, 0) + self.term.white + '─' * width + self.term.normal)
        hint = " Ctrl+L:Clear | /quit:Exit | Enter:Send ".center(width-1)
        output.append(self.term.move(hint_row, 0) + self.term.gray + hint + self.term.normal)

        # Input area - 3 lines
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

        # Cursor at end of last input line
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
        while self.running:
            try:
                if not self.conn:
                    time.sleep(0.5)
                    continue

                data = self.conn.recv(4096)
                if not data:
                    self.log("Peer disconnected", "red")
                    self.connected = False
                    self.conn = None
                    if self.peer_host:
                        threading.Thread(target=self.connect_to_peer, daemon=True).start()
                    continue

                msg = data.decode('utf-8').strip()
                if msg:
                    self.print_msg("receive", msg)

            except ConnectionResetError:
                self.log("Connection reset", "red")
                self.connected = False
                self.conn = None
            except Exception:
                if self.running:
                    time.sleep(0.5)

    def send_messages(self):
        self.log("Chat started, waiting for connection...", "cyan")
        print(self.term.clear, end='', flush=True)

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
                            # Convert to pinyin if --pinyin flag is set
                            display_msg = to_pinyin(msg) if self.pinyin else msg
                            if self.connected and self.conn:
                                try:
                                    self.conn.sendall(display_msg.encode('utf-8'))
                                    self.print_msg("send", display_msg)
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

    def connect_to_peer(self):
        while self.running and not self.connected:
            try:
                self.log(f"Connecting to {self.peer_host}:{self.peer_port}...", "yellow")
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(5)
                sock.connect((self.peer_host, self.peer_port))

                self.conn = sock
                self.connected = True

                self.log("Connected successfully!", "green")
                return True

            except (ConnectionRefusedError, socket.timeout):
                self.log("Connection failed, retry in 3s...", "yellow")
                time.sleep(3)
            except Exception as e:
                self.log(f"Connection error: {e}", "red")
                time.sleep(3)

        return False

    def accept_connections(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(('0.0.0.0', self.local_port))
        self.sock.listen(1)

        self.log(f"Listening on port {self.local_port}...", "cyan")

        while self.running:
            try:
                self.sock.settimeout(1.0)
                conn, addr = self.sock.accept()

                if self.conn:
                    try:
                        self.conn.close()
                    except:
                        pass
                self.conn = conn
                self.connected = True

                self.log(f"Accepted connection from {addr[0]}:{addr[1]}", "green")

            except socket.timeout:
                continue
            except Exception as e:
                if self.running:
                    self.log(f"Listen error: {e}", "red")

    def shutdown(self):
        self.log("Shutting down...", "yellow")
        self.running = False

        if self.conn:
            try:
                self.conn.close()
            except:
                pass

        if self.sock:
            try:
                self.sock.close()
            except:
                pass

        print(self.term.normal + self.term.clear)
        print("Goodbye!")

    def start(self):
        threading.Thread(target=self.receive_messages, daemon=True).start()
        threading.Thread(target=self.accept_connections, daemon=True).start()

        if self.peer_host and self.peer_port:
            threading.Thread(target=self.connect_to_peer, daemon=True).start()

        self.send_messages()


def main():
    parser = argparse.ArgumentParser(description='P2P Terminal Chat (blessed version)')
    parser.add_argument('-p', '--port', type=int, default=5000, help='Local listen port (default: 5000)')
    parser.add_argument('--connect', type=str, help='Peer address, format: host:port')
    parser.add_argument('--pinyin', action='store_true', help='Auto-convert Chinese to pinyin')

    args = parser.parse_args()

    peer_host = None
    peer_port = None

    if args.connect:
        try:
            peer_host, peer_port = args.connect.split(':')
            peer_port = int(peer_port)
        except ValueError:
            print("Error: Address format should be host:port, e.g. 192.168.1.5:5000")
            sys.exit(1)

    chat = P2PChat(args.port, peer_host, peer_port, pinyin=args.pinyin)

    try:
        chat.start()
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()
