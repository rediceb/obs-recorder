---
name: obs-recorder
description: Use when the user wants to record online courses (Bilibili, etc.) using OBS, OR generate notes from recorded videos. Handles automatic duration detection, browser source setup, recording control, batch recording, post-processing compression, and video-to-notes generation (keyframe extraction + speech-to-text). Trigger phrases include "录制课程", "录屏", "record course", "OBS录制", "生成笔记", "转录视频", "视频笔记", "generate notes".
---

# OBS 自动录制课程 & 视频笔记生成 Skill

## Overview

两大功能：
1. **录制**：通过 OBS WebSocket + 内置浏览器源自动录制在线课程
2. **笔记生成**：输入录屏视频，智能提取关键帧 + 语音转文字，输出 Markdown 图文笔记

## 核心文件

| 文件 | 用途 |
|------|------|
| `recorder.py` | 录制模块，`OBSRecorder` 类 |
| `cli.py` | 录制命令行入口 |
| `transcriber.py` | 笔记生成模块，`VideoTranscriber` 类 |
| `note_cli.py` | 笔记生成命令行入口 |

## 安装

```bash
git clone https://github.com/rediceb/obs-recorder.git
cd obs-recorder
pip3 install obsws-python requests beautifulsoup4 openai-whisper Pillow
brew install ffmpeg  # 如未安装
```

### OBS 配置

1. 打开 OBS → **工具 → WebSocket服务器设置** → 启用
2. 记录端口（默认4455）和密码
3. 修改 `recorder.py` 中 `DEFAULT_CONFIG` 的 `obs_password`

### 注册为 Claude Code Skill

```bash
mkdir -p ~/.claude/skills/obs-recorder
cp skill/SKILL.md ~/.claude/skills/obs-recorder/SKILL.md
```

## 环境要求

- macOS（使用 AppleScript 通知 + `open -a OBS`）
- OBS 已安装，WebSocket 已启用
- Python 依赖：`obsws-python requests beautifulsoup4 openai-whisper Pillow`
- `ffmpeg` 用于压缩和关键帧提取

## 笔记生成

### 命令行

```bash
cd obs-recorder

# 处理单个视频（场景检测关键帧 + small 模型转录）
python3 note_cli.py video.mov

# 处理多个视频，合并为完整笔记
python3 note_cli.py *.mov --merge

# 指定输出目录
python3 note_cli.py video.mov --output ./notes/

# 使用固定间隔关键帧（不用场景检测）
python3 note_cli.py video.mov --interval 30

# 自定义prompt提升领域识别精度
python3 note_cli.py video.mov --prompt "这是一门Python编程课程"

# 使用更小的模型加速（牺牲精度）
python3 note_cli.py video.mov --model base
```

### Python API

```python
from transcriber import VideoTranscriber

vt = VideoTranscriber(whisper_model="small")

# 处理单个视频
result = vt.process("video.mov")
# result = {title, frames, transcript, note_path, meta_path, ...}

# 指定输出目录
result = vt.process("video.mov", output_dir="./notes/")

# 批量处理 + 合并笔记
results = vt.process_batch(["ch1.mov", "ch2.mov"], merge=True)
```

### VideoTranscriber API

#### `__init__(whisper_model="small", language="zh", device=None)`
创建转录器。device 默认自动选择（macOS 用 MPS 加速）。

#### `process(video_path, output_dir=None, interval=None, scene_threshold=0.3, initial_prompt=None, title=None)` → dict
处理单个视频：提取关键帧 + 转录 + 生成笔记。返回包含 frames、transcript、note_path 等的 dict。

#### `process_batch(video_paths, output_dir=None, merge=False, **kwargs)` → list[dict]
批量处理。`merge=True` 时合并为完整课程笔记。

#### `extract_keyframes(video_path, output_dir, interval=None, scene_threshold=0.3)` → list[dict]
单独提取关键帧。`interval=None` 使用场景检测，否则固定间隔。自动 dhash 去重。

#### `transcribe(video_path, initial_prompt=None)` → list[dict]
单独转录音频。返回 `[{start, end, text}, ...]`。

### 笔记输出

处理后在输出目录生成：
- `note.md` — Markdown 图文笔记（关键帧图片 + 对应时段转录文字）
- `subtitle.txt` — 纯文字字幕
- `meta.json` — 完整元数据（帧信息、转录段落、时间戳）
- `frames/` — 关键帧图片

## 录制

### 命令行

```bash
cd obs-recorder

# 自动探测时长，录制单个课程
python3 cli.py --url "https://www.bilibili.com/cheese/play/epXXXXXX"

# 多个课程连续录制
python3 cli.py --url "URL1" --url "URL2" --url "URL3"

# 手动指定时长(秒) + 压缩
python3 cli.py --url "URL" -d 600 --compress

# 定时录制
python3 cli.py --url "URL" --at 09:00
```

### Python API

```python
from recorder import OBSRecorder, detect_duration

# 仅探测时长（不录制）
title, duration = detect_duration("https://www.bilibili.com/cheese/play/epXXXXXX")

# 录制单个课程
rec = OBSRecorder()
rec.connect()
path = rec.record(url="https://...", duration=None, compress=False)
rec.disconnect()

# 自定义 OBS 配置
rec = OBSRecorder(config={
    "obs_password": "your_password",
    "browser_source_name": "课程浏览器",
})
rec.connect()

# 批量录制
paths = rec.record_batch([
    {"url": "https://...ep1"},
    {"url": "https://...ep2", "duration": 600, "title": "第2课"},
])
rec.disconnect()
```

## OBSRecorder API

### `__init__(config=None)`
可选 config dict 覆盖默认值：`obs_host`, `obs_port`, `obs_password`, `browser_source_name`, `browser_width`, `browser_height`, `buffer_seconds`

### `connect()` → self
启动 OBS（如未运行）并连接 WebSocket。

### `disconnect()`
断开连接。

### `record(url, duration=None, title=None, compress=False, css=None, on_progress=None)` → str|None
录制单个课程。`duration=None` 自动探测。返回文件路径。

### `record_batch(items, compress=False)` → list[str|None]
批量录制。`items` 格式：`[{"url": "...", "duration": N或None, "title": "..."或None}]`

### `detect_duration(url)` → (title, seconds)
独立函数，仅探测页面时长，不录制。

## 录制流程

1. 启动 OBS（如未运行）
2. 连接 OBS WebSocket
3. 探测课程时长和标题（从页面 HTML 提取 `"duration": N`）
4. 设置浏览器源 URL（追加 `t=0` 从头播放）+ 注入 CSS 隐藏干扰元素
5. 刷新浏览器源，等待 8 秒加载
6. 调用 `start_record()`
7. 等待指定时长（含 10 秒缓冲）
8. 调用 `stop_record()`，获取输出文件路径
9. 可选：ffmpeg 压缩

## 注意事项

- B站课程需要登录态：OBS 浏览器源使用独立的 Chromium，**首次使用需在 OBS 浏览器源属性中手动登录 B站**（之后 cookie 会保持）
- 录制文件保存在 OBS 设置的录制目录（默认 `~/Downloads/obs/`）
- `Ctrl+C` 可安全中断，会自动停止录制并保存已录部分
- 如果自动探测时长失败，需要用 `-d` 手动指定秒数
- `DEFAULT_CONFIG` 中的密码需要改成你自己 OBS 的 WebSocket 密码
