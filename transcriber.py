#!/usr/bin/env python3
"""
录屏视频智能笔记生成工具 — 核心模块
输入录屏视频，输出高质量图文笔记（关键帧 + 语音转文字）
"""

import subprocess
import json
import hashlib
from pathlib import Path
from datetime import datetime
from PIL import Image


def _dhash(image_path, hash_size=8):
    """计算图片差异哈希，用于去重"""
    img = Image.open(image_path).convert('L').resize((hash_size + 1, hash_size))
    pixels = list(img.getdata())
    diff = []
    for row in range(hash_size):
        for col in range(hash_size):
            left = pixels[row * (hash_size + 1) + col]
            right = pixels[row * (hash_size + 1) + col + 1]
            diff.append(left > right)
    return sum(1 << i for i, v in enumerate(diff) if v)


def _hamming(h1, h2):
    """两个哈希的汉明距离"""
    x = h1 ^ h2
    count = 0
    while x:
        count += 1
        x &= x - 1
    return count


def _format_time(seconds):
    """格式化秒数为 HH:MM:SS 或 MM:SS"""
    seconds = int(seconds)
    h, m, s = seconds // 3600, (seconds % 3600) // 60, seconds % 60
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def _get_duration(video_path):
    """用 ffprobe 获取视频时长（秒）"""
    cmd = [
        'ffprobe', '-v', 'quiet', '-print_format', 'json',
        '-show_format', str(video_path)
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        info = json.loads(r.stdout)
        return float(info['format']['duration'])
    except Exception:
        return 0


class VideoTranscriber:
    """录屏视频智能笔记生成器"""

    def __init__(self, whisper_model="small", language="zh", device=None):
        """
        Args:
            whisper_model: Whisper 模型名称 (tiny/base/small/medium/large)
            language: 转录语言
            device: 推理设备 (None=自动选择, "mps", "cpu", "cuda")
        """
        self.whisper_model_name = whisper_model
        self.language = language
        self.device = device
        self._model = None

    def _load_model(self):
        """懒加载 Whisper 模型"""
        if self._model is None:
            import whisper
            print(f"📥 加载 Whisper 模型 ({self.whisper_model_name})...")
            device = self.device
            if device is None:
                # macOS 自动使用 MPS 加速
                import platform
                if platform.system() == "Darwin":
                    try:
                        import torch
                        if torch.backends.mps.is_available():
                            device = "mps"
                    except Exception:
                        pass
            if device:
                self._model = whisper.load_model(self.whisper_model_name, device=device)
            else:
                self._model = whisper.load_model(self.whisper_model_name)
            print(f"✅ 模型已加载 (device={device or 'cpu'})")
        return self._model

    def extract_keyframes(self, video_path, output_dir, interval=None,
                          scene_threshold=0.3, dedup_threshold=5):
        """
        提取视频关键帧

        Args:
            video_path: 视频文件路径
            output_dir: 关键帧输出目录
            interval: 固定间隔（秒）。None 表示使用场景检测
            scene_threshold: 场景检测阈值 (0-1)，越低越敏感
            dedup_threshold: 去重汉明距离阈值，<=此值视为重复

        Returns:
            list[dict]: [{index, timestamp, time_str, path}, ...]
        """
        frames_dir = Path(output_dir) / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)

        video_path = Path(video_path)
        output_pattern = str(frames_dir / "frame_%04d.jpg")

        if interval is not None:
            # 方案B：固定间隔
            print(f"🎬 提取关键帧（每 {interval} 秒）...")
            cmd = [
                'ffmpeg', '-i', str(video_path),
                '-vf', f'fps=1/{interval}',
                '-q:v', '2', '-y', output_pattern
            ]
        else:
            # 方案A：场景变化检测（用 metadata=print 获取精确时间戳）
            print(f"🎬 提取关键帧（场景检测，阈值={scene_threshold}）...")
            cmd = [
                'ffmpeg', '-i', str(video_path),
                '-vf', f"select='gt(scene,{scene_threshold})',metadata=print",
                '-vsync', 'vfr', '-q:v', '2', '-y', output_pattern
            ]

        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=600
            )

            raw_frames = sorted(frames_dir.glob("frame_*.jpg"))

            # 场景检测帧太少或分布不均时回退到固定间隔
            duration = _get_duration(video_path)
            if interval is None:
                min_frames = max(3, int(duration / 30))  # 至少每30秒1帧
                if len(raw_frames) < min_frames:
                    # 清理已提取的少量帧
                    for f in raw_frames:
                        f.unlink()
                    print(f"⚠️  场景检测仅提取 {len(raw_frames)} 帧（不足 {min_frames}），回退到固定间隔（30秒）...")
                    return self.extract_keyframes(
                        video_path, output_dir, interval=30,
                        dedup_threshold=dedup_threshold
                    )

            if not raw_frames:
                print("⚠️  未提取到关键帧")
                return []

            # 从 ffmpeg metadata 输出中提取时间戳（场景检测模式）
            timestamps = []
            if interval is None:
                for line in result.stderr.split('\n'):
                    if 'pts_time:' in line:
                        try:
                            pts = float(line.split('pts_time:')[1].strip())
                            timestamps.append(pts)
                        except (ValueError, IndexError):
                            pass

            # 去重
            print(f"📊 原始帧数: {len(raw_frames)}，去重中...")
            kept_frames = []
            kept_hashes = []

            for i, frame_path in enumerate(raw_frames):
                h = _dhash(frame_path)
                is_dup = any(
                    _hamming(h, kh) <= dedup_threshold for kh in kept_hashes
                )
                if is_dup:
                    frame_path.unlink()
                else:
                    kept_frames.append(frame_path)
                    kept_hashes.append(h)

            # 重命名保持连续编号
            frame_info = []

            for new_idx, old_path in enumerate(kept_frames):
                new_name = frames_dir / f"frame_{new_idx + 1:04d}.jpg"
                if old_path != new_name:
                    old_path.rename(new_name)

                # 计算时间戳
                if interval is not None:
                    # 固定间隔模式：直接按原始序号推算
                    orig_idx = int(old_path.stem.split('_')[1]) - 1
                    ts = orig_idx * interval
                elif new_idx < len(timestamps):
                    ts = timestamps[new_idx]
                else:
                    ts = 0

                frame_info.append({
                    'index': new_idx + 1,
                    'timestamp': round(ts, 2),
                    'time_str': _format_time(ts),
                    'path': str(new_name),
                })

            print(f"✅ 保留 {len(frame_info)} 个关键帧（去重删除 {len(raw_frames) - len(kept_frames)} 个）")
            return frame_info

        except subprocess.TimeoutExpired:
            print("❌ 关键帧提取超时")
            return []
        except Exception as e:
            print(f"❌ 关键帧提取失败: {e}")
            return []

    def transcribe(self, video_path, initial_prompt=None):
        """
        语音转文字

        Args:
            video_path: 音频/视频文件路径
            initial_prompt: 提示词，帮助 Whisper 识别领域术语

        Returns:
            list[dict]: [{start, end, text}, ...]
        """
        model = self._load_model()
        video_path = Path(video_path)

        print(f"🎤 转录音频: {video_path.name}...")
        print(f"   大小: {video_path.stat().st_size / 1024 / 1024:.1f} MB")

        kwargs = {
            'language': self.language,
            'verbose': False,
        }
        # 自动添加中文 prompt 引导简体中文输出，提升识别准确率
        if initial_prompt:
            kwargs['initial_prompt'] = initial_prompt
        elif self.language == 'zh':
            kwargs['initial_prompt'] = "以下是普通话的句子，使用简体中文输出。"

        try:
            result = model.transcribe(str(video_path), **kwargs)

            segments = []
            for seg in result['segments']:
                text = seg['text'].strip()
                if text:
                    segments.append({
                        'start': round(seg['start'], 2),
                        'end': round(seg['end'], 2),
                        'text': text,
                    })

            print(f"✅ 转录完成: {len(segments)} 个段落")
            return segments

        except Exception as e:
            print(f"❌ 转录失败: {e}")
            import traceback
            traceback.print_exc()
            return []

    def process(self, video_path, output_dir=None, interval=None,
                scene_threshold=0.3, initial_prompt=None, title=None):
        """
        处理单个视频：提取关键帧 + 转录 + 生成笔记

        Args:
            video_path: 视频文件路径
            output_dir: 输出目录，默认为视频同目录下的 notes/
            interval: 关键帧固定间隔（秒），None=场景检测
            scene_threshold: 场景检测阈值
            initial_prompt: Whisper 提示词
            title: 笔记标题，默认使用文件名

        Returns:
            dict: {title, source, duration, frames, transcript, output_dir, note_path, meta_path}
        """
        video_path = Path(video_path).resolve()
        if not video_path.exists():
            print(f"❌ 文件不存在: {video_path}")
            return None

        if output_dir is None:
            output_dir = video_path.parent / "notes" / video_path.stem
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        if title is None:
            title = video_path.stem

        duration = _get_duration(video_path)

        print(f"\n{'='*60}")
        print(f"📹 处理视频: {video_path.name}")
        print(f"   时长: {_format_time(duration)}")
        print(f"   输出: {output_dir}")
        print(f"{'='*60}\n")

        # Step 1: 提取关键帧
        frames = self.extract_keyframes(
            video_path, output_dir,
            interval=interval, scene_threshold=scene_threshold,
        )

        # Step 2: 转录
        transcript = self.transcribe(video_path, initial_prompt=initial_prompt)

        # Step 3: 组装结果
        result = {
            'title': title,
            'source': str(video_path),
            'duration': round(duration, 2),
            'duration_str': _format_time(duration),
            'frames': frames,
            'transcript': transcript,
            'output_dir': str(output_dir),
            'generated_at': datetime.now().isoformat(),
        }

        # Step 4: 保存元数据
        meta_path = output_dir / "meta.json"
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        result['meta_path'] = str(meta_path)

        # Step 5: 生成 Markdown 笔记
        note_path = output_dir / "note.md"
        self._generate_note(result, note_path)
        result['note_path'] = str(note_path)

        # Step 6: 保存纯文字字幕
        subtitle_path = output_dir / "subtitle.txt"
        with open(subtitle_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(seg['text'] for seg in transcript))

        print(f"\n{'='*60}")
        print(f"🎉 处理完成！")
        print(f"   📄 笔记: {note_path}")
        print(f"   📋 字幕: {subtitle_path}")
        print(f"   🖼️  关键帧: {len(frames)} 张")
        print(f"   📝 段落: {len(transcript)} 个")
        print(f"{'='*60}\n")

        return result

    def process_batch(self, video_paths, output_dir=None, merge=False, **kwargs):
        """
        批量处理多个视频

        Args:
            video_paths: 视频文件路径列表
            output_dir: 输出根目录
            merge: 是否合并为完整笔记
            **kwargs: 传给 process() 的额外参数

        Returns:
            list[dict]: 每个视频的处理结果
        """
        results = []
        for i, vp in enumerate(video_paths, 1):
            vp = Path(vp)
            print(f"\n📦 [{i}/{len(video_paths)}] {vp.name}")
            if output_dir:
                vod = Path(output_dir) / vp.stem
            else:
                vod = None
            r = self.process(vp, output_dir=vod, **kwargs)
            if r:
                results.append(r)

        if merge and len(results) > 1:
            merge_dir = Path(output_dir) if output_dir else Path(results[0]['output_dir']).parent
            merged_path = self._merge_notes(results, merge_dir)
            print(f"\n📚 合并笔记: {merged_path}")

        return results

    def _generate_note(self, result, note_path):
        """生成单个视频的 Markdown 笔记"""
        frames = result['frames']
        transcript = result['transcript']

        with open(note_path, 'w', encoding='utf-8') as f:
            f.write(f"# {result['title']}\n\n")
            f.write(f"**来源**: {Path(result['source']).name}\n")
            f.write(f"**时长**: {result['duration_str']}\n")
            f.write(f"**生成时间**: {result['generated_at'][:10]}\n\n")
            f.write("---\n\n")

            if frames:
                # 按关键帧时间段组织图文
                for i, frame in enumerate(frames):
                    # 计算当前帧覆盖的时间范围
                    t_start = frame['timestamp']
                    if i + 1 < len(frames):
                        t_end = frames[i + 1]['timestamp']
                    else:
                        t_end = result['duration']

                    f.write(f"## {_format_time(t_start)} - {_format_time(t_end)}\n\n")

                    # 使用相对路径引用图片
                    rel_path = Path(frame['path']).relative_to(Path(note_path).parent)
                    f.write(f"![关键帧 {frame['index']}]({rel_path})\n\n")

                    # 对应时段的转录文字
                    relevant = [
                        seg['text'] for seg in transcript
                        if t_start <= seg['start'] < t_end
                    ]
                    if relevant:
                        f.write(' '.join(relevant) + '\n\n')

            else:
                # 无关键帧时直接输出转录
                f.write("## 转录内容\n\n")
                for seg in transcript:
                    ts = _format_time(seg['start'])
                    f.write(f"**[{ts}]** {seg['text']}\n\n")

        print(f"   📄 笔记已生成: {note_path}")

    def _merge_notes(self, results, output_dir):
        """合并多个视频笔记"""
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        merged_path = output_dir / "merged_note.md"

        total_duration = sum(r['duration'] for r in results)
        total_frames = sum(len(r['frames']) for r in results)
        total_segments = sum(len(r['transcript']) for r in results)

        with open(merged_path, 'w', encoding='utf-8') as f:
            f.write("# 课程完整笔记\n\n")
            f.write(f"**视频数**: {len(results)}\n")
            f.write(f"**总时长**: {_format_time(total_duration)}\n")
            f.write(f"**关键帧**: {total_frames} 张\n")
            f.write(f"**生成时间**: {datetime.now().strftime('%Y-%m-%d')}\n\n")

            # 目录
            f.write("## 目录\n\n")
            for i, r in enumerate(results, 1):
                f.write(f"{i}. [{r['title']}](#{i}-{r['title']})\n")
            f.write("\n---\n\n")

            # 各章节
            for i, r in enumerate(results, 1):
                f.write(f"## {i}. {r['title']}\n\n")
                f.write(f"**时长**: {r['duration_str']}\n\n")

                frames = r['frames']
                transcript = r['transcript']

                if frames:
                    for j, frame in enumerate(frames):
                        t_start = frame['timestamp']
                        if j + 1 < len(frames):
                            t_end = frames[j + 1]['timestamp']
                        else:
                            t_end = r['duration']

                        f.write(f"### {_format_time(t_start)} - {_format_time(t_end)}\n\n")
                        f.write(f"![关键帧]({frame['path']})\n\n")

                        relevant = [
                            seg['text'] for seg in transcript
                            if t_start <= seg['start'] < t_end
                        ]
                        if relevant:
                            f.write(' '.join(relevant) + '\n\n')
                else:
                    for seg in transcript:
                        ts = _format_time(seg['start'])
                        f.write(f"**[{ts}]** {seg['text']}\n\n")

                f.write("\n---\n\n")

        # 合并 JSON
        merged_json = output_dir / "merged_meta.json"
        with open(merged_json, 'w', encoding='utf-8') as f:
            json.dump({
                'generated_at': datetime.now().isoformat(),
                'total_videos': len(results),
                'total_duration': round(total_duration, 2),
                'total_frames': total_frames,
                'total_segments': total_segments,
                'videos': results,
            }, f, ensure_ascii=False, indent=2)

        return merged_path
