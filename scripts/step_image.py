#!/usr/bin/env python3
"""Extract an article still and optionally number click targets on the same image."""
import argparse
import filecmp
import io
import math
import os
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def load_source(args):
    if args.image:
        with Image.open(args.image) as source:
            return source.convert("RGB")
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", args.at, "-i", str(args.video),
           "-map", "0:v:0", "-frames:v", "1", "-c:v", "ppm", "-f", "image2pipe", "-"]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip())
    if not result.stdout:
        raise ValueError("所选时间没有视频画面。")
    with Image.open(io.BytesIO(result.stdout)) as frame:
        return frame.convert("RGB")


def number_font(size):
    for font in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(font, size)
        except OSError:
            continue
    raise ValueError("未找到编号字体。请使用本机已有的粗体字制作编号。")


def make_still(args):
    image = load_source(args)
    left, top, width, height = args.crop or (0, 0, *image.size)
    if not (left >= 0 and top >= 0 and width > 0 and height > 0
            and left + width <= image.width and top + height <= image.height):
        raise ValueError("裁切范围超出原图。")
    view = image.crop((left, top, left + width, top + height))
    if not args.mark:
        return view

    radius = max(14, round(min(width, height) * .032))
    line = max(2, radius // 5)
    font = number_font(round(radius * 1.45))
    ink = "#613e83"
    draw = ImageDraw.Draw(view)
    for number, (x, y, tx, ty) in enumerate(args.mark, 1):
        x, tx, y, ty = x-left, tx-left, y-top, ty-top
        if not (radius <= x < width-radius and radius <= y < height-radius
                and 0 <= tx < width and 0 <= ty < height):
            raise ValueError(f"编号 {number} 或箭头不在裁切范围内。")
        distance = math.hypot(tx-x, ty-y)
        if distance <= radius + line:
            raise ValueError(f"编号 {number} 遮住了操作位置，请把圆点移开。")
        ux, uy = (tx-x)/distance, (ty-y)/distance
        head = min(radius, distance-radius)
        bx, by = tx-head*ux, ty-head*uy
        draw.line([(x, y), (bx, by)], fill="white", width=line+3)
        draw.line([(x, y), (bx, by)], fill=ink, width=line)
        draw.polygon([(tx, ty), (bx-uy*head*.38, by+ux*head*.38),
                      (bx+uy*head*.38, by-ux*head*.38)], fill=ink)
        draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=ink, outline="white", width=2)
        draw.text((x, y), str(number), fill="white", font=font, anchor="mm")
    return view


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--image", type=Path)
    source.add_argument("--video", type=Path)
    parser.add_argument("--at", help="视频时间，单位为秒或 HH:MM:SS.mmm")
    parser.add_argument("--crop", nargs=4, type=int, metavar=("X", "Y", "W", "H"))
    parser.add_argument("--mark", nargs=4, type=int, action="append", metavar=("X", "Y", "TIP_X", "TIP_Y"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--replace", action="store_true", help="允许替换同名的输出图片")
    args = parser.parse_args()
    if bool(args.video) != (args.at is not None):
        parser.error("视频截帧需要 --at；使用已有图片请省略 --at。")
    formats = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG"}
    fmt = formats.get(args.out.suffix.lower())
    if not fmt or args.out.resolve() == (args.image or args.video).resolve():
        parser.error("输出应为独立的 JPG 或 PNG 文件。")
    try:
        image = make_still(args)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.out.parent) as scratch:
            staged = Path(scratch) / args.out.name
            image.save(staged, format=fmt, **({"quality": 94} if fmt == "JPEG" else {}))
            if args.replace:
                os.replace(staged, args.out)
            else:
                try:
                    os.link(staged, args.out)
                except FileExistsError:
                    if not filecmp.cmp(staged, args.out, shallow=False):
                        raise ValueError(f"{args.out} 已存在。请使用新文件名，或指定 --replace。")
        print(f"{args.out}  {image.width} × {image.height}")
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
