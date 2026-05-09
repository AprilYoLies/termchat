# Termchat

轻量级终端聊天应用，支持 **P2P 点对点** 和 **服务端/客户端** 两种模式。

---

## 功能特性

- 基于 blessed 库的终端 UI，上下分屏布局清晰
- 消息区和输入区均支持长文本自动换行
- 支持中文输入，可选拼音转换（`--pinyin`）
- 3 行输入区域，告别输入内容被截断
- 跨平台支持：Linux、macOS、Windows

---

## 安装

### 在线安装

```bash
pip install blessed
# 如需拼音转换功能（可选）
pip install pypinyin
```

### 离线安装

在有网络的机器上下载依赖包：

```bash
pip download blessed pypinyin -d ./packages
```

将 `./packages` 目录拷贝到离线机器后安装：

```bash
pip install --no-index --find-links=./packages blessed pypinyin
```

---

## 模式一：P2P 点对点（termchat.py）

无需服务端，两台机器直接互联。

### 使用方法

**主机 A**（IP：`192.168.1.10`）：
```bash
python termchat.py -p 5000 --connect 192.168.1.20:5000
```

**主机 B**（IP：`192.168.1.20`）：
```bash
python termchat.py -p 5000 --connect 192.168.1.10:5000
```

### 参数说明

| 参数 | 说明 |
|------|------|
| `-p, --port` | 本地监听端口（默认：5000） |
| `--connect` | 对端地址，格式 `host:port` |
| `--pinyin` | 发送前将中文转为拼音 |

### 快捷键

| 按键 | 功能 |
|------|------|
| `Ctrl+L` | 清屏 |
| `Enter` | 发送消息 |
| `Backspace` | 删除字符 |
| `Ctrl+C` / `Ctrl+D` / `Esc` | 退出 |
| `/quit` | 正常退出 |

---

## 模式二：服务端/客户端（termchat_server.py + termchat_client.py）

支持多人在线的聊天室模式。

### 启动服务端

```bash
python termchat_server.py -p 5000
```

服务端界面显示当前在线人数，支持直接发送广播消息。

### 客户端连接

```bash
# 基础连接
python termchat_client.py -s 192.168.1.5 -p 5000

# 指定用户名
python termchat_client.py -s 192.168.1.5 -p 5000 -n alice

# 开启拼音转换
python termchat_client.py -s 192.168.1.5 -p 5000 -n bob --pinyin
```

### 客户端参数

| 参数 | 说明 |
|------|------|
| `-s, --server` | 服务端地址（默认：127.0.0.1） |
| `-p, --port` | 服务端端口（默认：5000） |
| `-n, --name` | 用户名（默认：自动生成） |
| `--pinyin` | 中文转拼音 |

### 聊天命令（客户端）

| 命令 | 说明 |
|------|------|
| `/name <新名字>` | 修改用户名 |
| `/quit` | 断开连接并退出 |

---

## 拼音转换

开启 `--pinyin` 后的效果：

- 输入：`你好`
- 发送内容：`ni hao`
- 本地显示：`ni hao`（绿色，标记为 me）
- 对端显示：`ni hao`（紫色）

纯英文内容不做转换，原样发送。

---

## 界面布局

```
┌────────────────────────────────────────┐
│ Termchat | Port: 5000 | Connected to...│  ← 顶部信息栏
├────────────────────────────────────────┤
│ [14:05:01] Chat started                │
│ [14:05:10] alice: hello everyone       │  ← 消息展示区
│ [14:05:15] me: ni hao                  │
│                                        │
├────────────────────────────────────────┤
│ Ctrl+L:Clear | /quit:Exit | Enter:Send │  ← 提示栏
│> 在这里输入消息内容                    │  ← 输入区（3行）
│  超过终端宽度会自动换行                │
│  支持多行输入和编辑                    │
└────────────────────────────────────────┘
```

- **绿色** = 自己发送的消息（`me` / `send`）
- **紫色** = 对端/其他用户的消息（`receive` / 其他用户）
- **青色** = 系统通知
- **黄色** = 警告信息
- **红色** = 错误信息

---

## 文件说明

| 文件 | 模式 | 说明 |
|------|------|------|
| `termchat.py` | P2P | 点对点直连聊天 |
| `termchat_server.py` | 服务端 | 多用户聊天服务器 |
| `termchat_client.py` | 客户端 | 连接服务器 |

---

## 许可证

MIT
