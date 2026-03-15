# OBS 自动录制课程 & 视频笔记生成

通过 OBS 内置浏览器源自动录制在线课程（B站等），自动探测时长，自动从头播放。
录制完成后，可智能提取关键帧 + 语音转文字，生成 Markdown 图文笔记。

## 依赖

```bash
pip3 install obsws-python requests beautifulsoup4
# 笔记生成需要
pip3 install openai-whisper Pillow
# ffmpeg（压缩、关键帧提取）
brew install ffmpeg  # 如未安装
```

## OBS 配置

1. 打开 OBS → **工具 → WebSocket服务器设置** → 勾选"启用WebSocket服务器"
2. 记录端口（默认4455）和密码，填入 `recorder.py` 的 `DEFAULT_CONFIG`
3. 场景中需要有一个**浏览器**源（脚本会自动创建或复用）

## 使用

### 命令行

```bash
cd obs-recorder

# 单个课程（自动探测时长）
python3 cli.py --url "https://www.bilibili.com/cheese/play/ep2303563"

# 多个课程连续录制
python3 cli.py --url "https://...ep1" --url "https://...ep2" --url "https://...ep3"

# 手动指定时长 + 压缩
python3 cli.py --url "https://..." -d 600 --compress

# 定时录制
python3 cli.py --url "https://..." --at 09:00
```

### Python 调用

```python
from recorder import OBSRecorder

rec = OBSRecorder()
rec.connect()

# 单个录制（自动探测时长）
path = rec.record(url="https://www.bilibili.com/cheese/play/ep2303563")
print(f"录制完成: {path}")

# 批量录制
paths = rec.record_batch([
    {"url": "https://...ep1"},
    {"url": "https://...ep2"},
    {"url": "https://...ep3", "duration": 600},
])

rec.disconnect()
```

## 文件结构

```
obs-recorder/
├── recorder.py      # 录制模块（OBSRecorder 类）
├── cli.py           # 录制命令行入口
├── transcriber.py   # 笔记生成模块（VideoTranscriber 类）
├── note_cli.py      # 笔记生成命令行入口
└── README.md        # 本文件
```

## 笔记生成

### 命令行

```bash
cd obs-recorder

# 处理单个视频（场景检测关键帧 + medium 模型转录）
python3 note_cli.py ~/Downloads/obs/recording.mov

# 多个视频合并为完整笔记
python3 note_cli.py *.mov --merge

# 指定输出目录
python3 note_cli.py video.mov --output ./notes/

# 固定间隔关键帧（每30秒）
python3 note_cli.py video.mov --interval 30

# 自定义prompt提升识别精度
python3 note_cli.py video.mov --prompt "这是一门Python编程课程"
```

### Python 调用

```python
from transcriber import VideoTranscriber

vt = VideoTranscriber(whisper_model="medium")

# 处理单个视频
result = vt.process("video.mov")
# result = {title, frames, transcript, note_path, meta_path, ...}

# 批量处理 + 合并
results = vt.process_batch(["ch1.mov", "ch2.mov"], merge=True)
```

### 输出

```
notes/video_name/
├── note.md        # Markdown 图文笔记
├── subtitle.txt   # 纯文字字幕
├── meta.json      # 完整元数据
└── frames/        # 关键帧图片
    ├── frame_0001.jpg
    ├── frame_0002.jpg
    └── ...
```
