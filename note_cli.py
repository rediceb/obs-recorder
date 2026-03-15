#!/usr/bin/env python3
"""
录屏视频智能笔记生成工具 — 命令行入口

用法:
    python3 note_cli.py video.mov
    python3 note_cli.py *.mov --merge
    python3 note_cli.py video.mov --model medium --output ./notes/
    python3 note_cli.py video.mov --interval 30
    python3 note_cli.py video.mov --prompt "这是一门Python编程课程"
"""

import argparse
import sys
from pathlib import Path

from transcriber import VideoTranscriber


def main():
    parser = argparse.ArgumentParser(
        description="录屏视频智能笔记生成工具：提取关键帧 + 语音转文字 → Markdown 图文笔记"
    )
    parser.add_argument(
        'videos', nargs='+', help='视频文件路径（支持多个）'
    )
    parser.add_argument(
        '--model', '-m', default='small',
        help='Whisper 模型 (tiny/base/small/medium/large-v3-turbo)，默认 small'
    )
    parser.add_argument(
        '--language', '-l', default='zh',
        help='转录语言，默认 zh（中文）'
    )
    parser.add_argument(
        '--output', '-o', default=None,
        help='输出目录，默认为视频同目录下的 notes/'
    )
    parser.add_argument(
        '--interval', '-i', type=int, default=None,
        help='关键帧固定间隔（秒），默认使用场景检测'
    )
    parser.add_argument(
        '--threshold', '-t', type=float, default=0.3,
        help='场景检测阈值 (0-1)，越低越敏感，默认 0.3'
    )
    parser.add_argument(
        '--prompt', '-p', default=None,
        help='Whisper 提示词，帮助识别领域术语'
    )
    parser.add_argument(
        '--merge', action='store_true',
        help='多视频时合并为完整课程笔记'
    )
    parser.add_argument(
        '--device', default=None,
        help='推理设备 (mps/cpu/cuda)，默认自动选择'
    )

    args = parser.parse_args()

    # 验证文件存在
    video_paths = []
    for v in args.videos:
        p = Path(v).resolve()
        if not p.exists():
            print(f"❌ 文件不存在: {v}")
            sys.exit(1)
        video_paths.append(p)

    vt = VideoTranscriber(
        whisper_model=args.model,
        language=args.language,
        device=args.device,
    )

    common_kwargs = {
        'interval': args.interval,
        'scene_threshold': args.threshold,
        'initial_prompt': args.prompt,
    }

    if len(video_paths) == 1:
        result = vt.process(
            video_paths[0],
            output_dir=args.output,
            **common_kwargs,
        )
        if result:
            print(f"\n📄 打开笔记: open \"{result['note_path']}\"")
    else:
        results = vt.process_batch(
            video_paths,
            output_dir=args.output,
            merge=args.merge,
            **common_kwargs,
        )
        print(f"\n✅ 处理完成: {len(results)}/{len(video_paths)} 个视频")


if __name__ == '__main__':
    main()
