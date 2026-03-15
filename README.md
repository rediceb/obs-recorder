# OBS 自动录制课程

通过 OBS 内置浏览器源自动录制在线课程（B站等），自动探测时长，自动从头播放。

## 依赖

```bash
pip3 install obsws-python requests beautifulsoup4
# 压缩功能需要 ffmpeg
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
├── recorder.py   # 核心模块（OBSRecorder 类）
├── cli.py        # 命令行入口
└── README.md     # 本文件
```
