#!/usr/bin/env python3
"""Check local article images, optional delivery copy and transcript coverage."""
import argparse
import difflib
import hashlib
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PIL import Image


# House Markdown uses inline images. Angle brackets enclose filenames containing spaces.
IMAGE = re.compile(r"!\[(?:\\.|[^\]\\])*\]\(\s*(?:<([^>\n]+)>|([^()\s]+))\s*\)")
LINK = re.compile(r"(?<!!)\[([^\]]+)\]\((?:<[^>]+>|[^)]+)\)")
CODE = re.compile(r"(`+)(.+?)\1")
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")


def inspect_article(article):
    text = article.read_text(encoding="utf-8-sig")
    images = {}
    prose = []
    errors = []
    fence = ""
    for number, line in enumerate(text.splitlines(), 1):
        marker = FENCE.match(line)
        if not fence and marker:
            fence = marker[1]
            continue
        if fence:
            if re.fullmatch(r"\s*" + re.escape(fence[0]) + "{"+str(len(fence))+",}" + r"\s*", line):
                fence = ""
            else:
                prose.append(line)
            continue

        # Keep literal Markdown examples inside inline code out of image discovery.
        scan = CODE.sub(lambda m: " " * len(m[0]), line)
        if "![" in IMAGE.sub("", scan) or re.search(r"<img\b", scan, re.I):
            errors.append(f"{article.name}:{number} 图片写法未能解析，请核对实际嵌入。")
        for match in IMAGE.finditer(scan):
            dest = match[1] or match[2]
            url = urlsplit(dest)
            if url.scheme or url.netloc or url.query or url.fragment:
                errors.append(f"{article.name}:{number} 需要可随文章复制的本地配图：{dest}")
                continue
            relative = Path(unquote(url.path))
            path = (article.parent / relative).resolve()
            if relative.is_absolute() or not path.is_relative_to(article.parent.resolve()):
                errors.append(f"{article.name}:{number} 图片不在文章目录中：{dest}")
                continue
            if relative in images:
                continue
            try:
                with Image.open(path) as im:
                    im.load()
                images[relative] = hashlib.sha256(path.read_bytes()).digest()
            except (ValueError, OSError) as error:
                errors.append(f"{article.name}:{number} 无法读取图片 {relative}：{error}")
        prose.append(LINK.sub(r"\1", IMAGE.sub("", line)))
    if not images:
        errors.append(f"{article.name} 没有可验证的本地配图。")
    return images, "\n".join(prose), errors


def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def report_transcript(transcript, body):
    source = normalized(transcript.read_text(encoding="utf-8-sig"))
    if not source:
        raise ValueError("逐字稿为空。")
    compared = normalized(body)
    matcher = difflib.SequenceMatcher(None, source, compared, autojunk=False)
    count = 0
    for kind, start, end, _, _ in matcher.get_opcodes():
        if kind in ("delete", "replace") and end-start >= 8:
            print("  待核对原词：", source[start:end])
            count += 1
    print(f"依顺序比对逐字稿，连续 8 字及以上的原词疑点 {count} 处；短词、数字与已确认改稿另行核对。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("article", type=Path)
    parser.add_argument("--copy", type=Path)
    parser.add_argument("--transcript", type=Path)
    args = parser.parse_args()
    try:
        images, body, errors = inspect_article(args.article)
        print(f"主稿可解码的不同配图：{len(images)} 张")
        if args.copy:
            other, _, issues = inspect_article(args.copy)
            errors.extend(issues)
            if args.copy.resolve() == args.article.resolve():
                errors.append("请分别传入主稿和成品副本。")
            if args.article.read_bytes() != args.copy.read_bytes():
                errors.append("主稿与副本正文有差异。")
            for name in sorted(images.keys() | other.keys()):
                if images.get(name) != other.get(name):
                    errors.append(f"两处引用的图片不同或缺失：{name}")
            if not errors:
                print("两份文章及所引配图逐字节一致。")
        if args.transcript:
            report_transcript(args.transcript, body)
        for message in errors:
            print(message, file=sys.stderr)
        return int(bool(errors))
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
