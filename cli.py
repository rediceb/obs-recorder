#!/usr/bin/env python3
"""
OBS 自动录制课程 — 命令行入口
"""

import argparse
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from recorder import OBSRecorder


def wait_until(time_str):
    now = datetime.now()
    target = datetime.strptime(time_str, "%H:%M").replace(year=now.year, month=now.month, day=now.day)
    if target <= now:
        target += timedelta(days=1)
    wait_sec = (target - now).total_seconds()
    print(f"[*] 定时: {target.strftime('%Y-%m-%d %H:%M')} 开始 (还有 {int(wait_sec//60)} 分钟)")
    while datetime.now() < target:
        remaining = (target - datetime.now()).total_seconds()
        time.sleep(min(30, remaining) if remaining > 1 else 0.5)


def progress_cb(remaining):
    m, s = divmod(int(remaining), 60)
    print(f"\r    录制中... 剩余 {m:02d}:{s:02d}  ", end="", flush=True)


def main():
    parser = argparse.ArgumentParser(description="OBS 自动录制课程（浏览器源版）")
    parser.add_argument("--url", type=str, nargs="+", help="课程URL（支持多个）")
    parser.add_argument("-d", "--duration", type=int, default=None, help="手动指定录制时长(秒)，不指定则自动探测")
    parser.add_argument("--at", type=str, help="定时开始 HH:MM")
    parser.add_argument("--compress", action="store_true", help="录完自动压缩")
    args = parser.parse_args()

    print("=" * 50)
    print("  OBS 自动课程录制")
    print("  自动探测时长 / 自动从头播放")
    print("=" * 50)

    if not args.url:
        print("\n用法: python3 cli.py --url <课程URL> [--url <URL2> ...] [-d 秒数] [--compress] [--at HH:MM]")
        return

    if args.at:
        wait_until(args.at)

    rec = OBSRecorder()
    rec.connect()
    print("[*] 已连接 OBS")

    recorded = []
    try:
        for url in args.url:
            print(f"\n[*] 处理: {url}")
            try:
                path = rec.record(
                    url=url,
                    duration=args.duration,
                    compress=args.compress,
                    on_progress=progress_cb,
                )
                print()  # 换行（进度条后）
                if path:
                    size = os.path.getsize(path) / 1024 / 1024
                    print(f"    文件: {path} ({size:.1f}MB)")
                    recorded.append(path)
            except Exception as e:
                print(f"\n[!] 录制失败: {e}")

            if url != args.url[-1]:
                print("[*] 5秒后录制下一个...")
                time.sleep(5)
    except KeyboardInterrupt:
        print("\n[!] 用户中断")
    finally:
        rec.disconnect()
        print("[*] 已断开 OBS")

    print(f"\n{'='*50}")
    print(f"  完成！共 {len(recorded)} 个文件")
    print(f"{'='*50}")
    for f in recorded:
        if os.path.isfile(f):
            size = os.path.getsize(f) / 1024 / 1024
            print(f"  {f}  ({size:.1f}MB)")


if __name__ == "__main__":
    main()
