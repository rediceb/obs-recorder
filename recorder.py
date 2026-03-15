#!/usr/bin/env python3
"""
OBS 自动录制课程 — 核心模块
通过 OBS WebSocket + 内置浏览器源录制在线课程。
自动探测时长、自动从头播放、自动录制。
"""

import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

try:
    import obsws_python as obs
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "obsws-python"], capture_output=True)
    import obsws_python as obs

try:
    import requests as http_requests
    from bs4 import BeautifulSoup
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "requests", "beautifulsoup4"], capture_output=True)
    import requests as http_requests
    from bs4 import BeautifulSoup


# ===== 默认配置 =====
DEFAULT_CONFIG = {
    "obs_host": "localhost",
    "obs_port": 4455,
    "obs_password": "",  # 填入你 OBS WebSocket 的密码，或留空（如果关闭了认证）
    "browser_source_name": "浏览器",
    "browser_width": 1920,
    "browser_height": 1080,
    "buffer_seconds": 10,
}

# B站播放器 CSS：隐藏干扰元素 + 播放器全屏
BILIBILI_CSS = (
    ".bili-header, .fixed-header, .van-popover, "
    ".bpx-player-toast-wrap, .bpx-player-top-wrap, "
    ".float-nav, .bili-mini-mask, .login-tip, "
    ".cheese-sidebar, .follow-btn-inner, "
    ".bilibili-player-danmaku, .bpx-player-dm-wrap "
    "{ display: none !important; }\n"
    ".bpx-player-container { position: fixed !important; "
    "top: 0 !important; left: 0 !important; "
    "width: 100vw !important; height: 100vh !important; "
    "z-index: 99999 !important; }\n"
    "body { overflow: hidden !important; }"
)


def _notify(title, msg):
    """macOS 系统通知"""
    subprocess.run(
        ["osascript", "-e", f'display notification "{msg}" with title "{title}" sound name "Glass"'],
        capture_output=True,
    )


def detect_duration(url):
    """从B站课程页面自动探测视频时长和标题。返回 (title, duration_seconds)"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Referer": "https://www.bilibili.com/",
    }
    title = None
    duration = None

    try:
        resp = http_requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        html = resp.text
        soup = BeautifulSoup(html, "html.parser")

        # 标题
        title_tag = soup.find("title")
        if title_tag:
            title = title_tag.get_text(strip=True)
            for suffix in ["_哔哩哔哩_bilibili", " - 哔哩哔哩"]:
                title = title.replace(suffix, "")
            title = title.strip()

        # 方法1: JSON 中的 "duration": N
        match = re.search(r'"duration"\s*:\s*(\d+)', html)
        if match:
            duration = int(match.group(1))

        # 方法2: 当前 ep 的 duration
        if not duration:
            ep_id = re.search(r'ep(\d+)', url)
            if ep_id:
                pattern = r'ep' + ep_id.group(1) + r'.*?"duration"[:\s]*(\d+)'
                match = re.search(pattern, html, re.DOTALL)
                if match:
                    duration = int(match.group(1))

        # 方法3: mm:ss 格式
        if not duration:
            time_matches = re.findall(r'(\d{1,2}):(\d{2})', html)
            for m, s in time_matches:
                total = int(m) * 60 + int(s)
                if 60 <= total <= 10800:
                    duration = total
                    break

    except Exception:
        pass

    return title, duration


class OBSRecorder:
    """OBS 自动录制器"""

    def __init__(self, config=None):
        cfg = {**DEFAULT_CONFIG, **(config or {})}
        self.host = cfg["obs_host"]
        self.port = cfg["obs_port"]
        self.password = cfg["obs_password"]
        self.browser_source = cfg["browser_source_name"]
        self.browser_width = cfg["browser_width"]
        self.browser_height = cfg["browser_height"]
        self.buffer_seconds = cfg["buffer_seconds"]
        self.client = None

    def connect(self):
        """启动OBS（如需）并连接 WebSocket"""
        # 确保 OBS 在运行
        result = subprocess.run(["pgrep", "-x", "OBS"], capture_output=True)
        if result.returncode != 0:
            subprocess.Popen(["open", "-a", "OBS"])
            time.sleep(6)

        self.client = obs.ReqClient(host=self.host, port=self.port, password=self.password)
        return self

    def disconnect(self):
        if self.client:
            self.client.disconnect()
            self.client = None

    def _setup_browser(self, url, css=None):
        """设置 OBS 浏览器源加载 URL，从头播放"""
        play_url = url
        if "t=" not in play_url:
            sep = "&" if "?" in play_url else "?"
            play_url = f"{play_url}{sep}t=0"

        settings = {
            "url": play_url,
            "width": self.browser_width,
            "height": self.browser_height,
            "reroute_audio": True,
            "css": css or BILIBILI_CSS,
        }

        try:
            self.client.get_input_settings(self.browser_source)
            self.client.set_input_settings(self.browser_source, settings, overlay=True)
        except Exception:
            scene = self.client.get_current_program_scene().scene_name
            self.client.create_input(
                scene_name=scene,
                input_name=self.browser_source,
                input_kind="browser_source",
                input_settings=settings,
                scene_item_enabled=True,
            )

        time.sleep(1)
        try:
            self.client.press_input_properties_button(self.browser_source, "refreshnocache")
        except Exception:
            pass

        time.sleep(8)  # 等待页面加载

    def record(self, url, duration=None, title=None, compress=False, css=None, on_progress=None):
        """
        录制单个课程。

        参数:
            url:         课程页面 URL
            duration:    录制秒数，None 则自动探测
            title:       课程标题，None 则自动探测
            compress:    录完是否压缩
            css:         自定义 CSS 注入，None 用默认 B站 CSS
            on_progress: 进度回调 fn(remaining_sec)，可选

        返回:
            录制文件路径 (str) 或 None
        """
        # 自动探测
        if duration is None or title is None:
            det_title, det_dur = detect_duration(url)
            if duration is None:
                if det_dur:
                    duration = det_dur + self.buffer_seconds
                else:
                    raise ValueError(f"无法探测时长，请手动指定 duration 参数")
            if title is None:
                title = det_title or "课程录制"

        # 设置浏览器源
        self._setup_browser(url, css)

        # 开始录制
        self.client.start_record()
        _notify("课程录制", f"开始: {title}")

        # 等待
        start = time.time()
        try:
            while True:
                elapsed = time.time() - start
                remaining = duration - elapsed
                if remaining <= 0:
                    break
                if on_progress:
                    on_progress(remaining)
                time.sleep(min(5, remaining))
        except KeyboardInterrupt:
            pass

        # 停止录制
        resp = self.client.stop_record()
        output_path = getattr(resp, "output_path", None)

        if not output_path:
            try:
                rec_dir = self.client.get_record_directory().record_directory
                if rec_dir:
                    files = sorted(Path(rec_dir).glob("*.*"), key=lambda f: f.stat().st_mtime, reverse=True)
                    if files:
                        output_path = str(files[0])
            except Exception:
                pass

        _notify("课程录制", f"完成: {title}")

        # 压缩
        if compress and output_path and os.path.isfile(output_path):
            output_path = self._compress(output_path)

        return output_path

    def record_batch(self, items, compress=False):
        """
        批量录制。

        参数:
            items: [{"url": "...", "duration": N或None, "title": "..."或None}, ...]
            compress: 是否压缩

        返回:
            [路径列表]
        """
        results = []
        for i, item in enumerate(items):
            path = self.record(
                url=item["url"],
                duration=item.get("duration"),
                title=item.get("title"),
                compress=compress,
            )
            results.append(path)
            if i < len(items) - 1:
                time.sleep(5)
        return results

    @staticmethod
    def _compress(input_path):
        base, ext = os.path.splitext(input_path)
        output = f"{base}_compressed{ext}"
        r = subprocess.run(
            ["ffmpeg", "-i", input_path,
             "-c:v", "libx264", "-crf", "28", "-preset", "fast",
             "-c:a", "aac", "-b:a", "128k",
             "-y", output],
            capture_output=True,
        )
        return output if r.returncode == 0 else input_path
