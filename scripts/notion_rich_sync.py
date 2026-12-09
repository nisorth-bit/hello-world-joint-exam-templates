#!/usr/bin/env python3
"""
Markdown を Notion の本来のブロック形式に変換して、対応ページを全置換で同期する。

.cursor/sync_to_notion.py（全行を段落・見出し・箇条書きにする簡易版）の代わりに使う。
対応：見出し1〜3（####以下は見出し3）、段落、箇条書き、番号付き、チェックボックス（- [ ] / - [x]）、
引用（> の連続行を1ブロック）、区切り線（---）、コード（```lang、mermaid可）、表（| 行 |）、
インライン：**太字**、`コード`、[文字](URL)。相対 .md リンクは対応表にあれば Notion ページへのリンクにする。

使い方：python3 scripts/notion_rich_sync.py <file.md> [...]
  - ページ対応表は <git toplevel>/.cursor/notion-page-map.json（worktree でも動く）
  - トークンは NOTION_TOKEN 環境変数、なければ .cursor/auto_register_notion.py の _load_token()
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

WORKSPACE = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                           capture_output=True, text=True, check=True).stdout.strip()
MAP_FILE = os.path.join(WORKSPACE, ".cursor", "notion-page-map.json")
API = "https://api.notion.com/v1"
MAX_TEXT = 2000
CODE_LANGS = {"mermaid": "mermaid", "python": "python", "py": "python", "bash": "bash", "sh": "shell",
              "shell": "shell", "json": "json", "yaml": "yaml", "js": "javascript", "javascript": "javascript",
              "markdown": "markdown", "md": "markdown", "html": "html", "css": "css", "sql": "sql"}


def load_token():
    tok = os.environ.get("NOTION_TOKEN")
    if tok:
        return tok
    sys.path.insert(0, os.path.join(WORKSPACE, ".cursor"))
    import auto_register_notion  # noqa: E402
    return auto_register_notion._load_token()


TOKEN = None


def api(method, path, body=None):
    for attempt in range(5):
        req = urllib.request.Request(
            API + path, method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {TOKEN}", "Notion-Version": "2022-06-28",
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            msg = e.read().decode()
            if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"{method} {path} -> {e.code}: {msg[:500]}")
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt < 4:
                time.sleep(2 ** attempt)
                continue
            raise


# ---------- inline ----------
INLINE = re.compile(r"\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)")


def _chunks(text, ann=None, link=None):
    out = []
    for i in range(0, len(text), MAX_TEXT):
        item = {"type": "text", "text": {"content": text[i:i + MAX_TEXT]}}
        if link:
            item["text"]["link"] = {"url": link}
        if ann:
            item["annotations"] = ann
        out.append(item)
    return out


def resolve_link(url, src_rel, page_map):
    if re.match(r"^https?://", url):
        return url
    path = url.split("#")[0]
    if path.endswith(".md"):
        rel = os.path.normpath(os.path.join(os.path.dirname(src_rel), path))
        pid = page_map.get(rel)
        if pid:
            return "https://www.notion.so/" + pid.replace("-", "")
    return None


def rich(text, src_rel="", page_map=None):
    page_map = page_map or {}
    out, pos = [], 0
    for m in INLINE.finditer(text):
        if m.start() > pos:
            out += _chunks(text[pos:m.start()])
        if m.group(1) is not None:
            out += _chunks(m.group(1), {"bold": True})
        elif m.group(2) is not None:
            out += _chunks(m.group(2), {"code": True})
        else:
            label, url = m.group(3), m.group(4)
            link = resolve_link(url, src_rel, page_map)
            out += _chunks(label, link=link) if link else _chunks(label)
        pos = m.end()
    if pos < len(text):
        out += _chunks(text[pos:])
    return out[:100]


# ---------- blocks ----------
def split_row(line):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", s)]


def is_sep(cells):
    return all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells if c) and any(cells)


def md_to_blocks(text, src_rel, page_map):
    R = lambda t: rich(t, src_rel, page_map)  # noqa: E731
    lines = text.splitlines()
    blocks, i = [], 0
    while i < len(lines):
        line = lines[i].rstrip()
        s = line.strip()
        if not s:
            i += 1
            continue
        if s.startswith("```"):
            lang = s[3:].strip().lower()
            body = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                body.append(lines[i])
                i += 1
            i += 1
            blocks.append({"type": "code", "code": {"rich_text": _chunks("\n".join(body)) or _chunks(" "),
                                                    "language": CODE_LANGS.get(lang, "plain text")}})
            continue
        if s.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = split_row(lines[i])
                if not is_sep(cells):
                    rows.append(cells)
                i += 1
            width = max(len(r) for r in rows)
            children = [{"type": "table_row", "table_row": {
                "cells": [R(c.replace("\\|", "|")) for c in r + [""] * (width - len(r))]}} for r in rows[:100]]
            blocks.append({"type": "table", "table": {"table_width": width, "has_column_header": True,
                                                      "has_row_header": False, "children": children}})
            continue
        if re.fullmatch(r"-{3,}|\*{3,}", s):
            blocks.append({"type": "divider", "divider": {}})
            i += 1
            continue
        if s.startswith(">"):
            q = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            blocks.append({"type": "quote", "quote": {"rich_text": R("\n".join(q).strip())}})
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", s)
        if m:
            level = min(len(m.group(1)), 3)
            t = f"heading_{level}"
            blocks.append({"type": t, t: {"rich_text": R(m.group(2))}})
            i += 1
            continue
        m = re.match(r"^[-*]\s+\[([ xX])\]\s*(.*)$", s)
        if m:
            blocks.append({"type": "to_do", "to_do": {"rich_text": R(m.group(2)), "checked": m.group(1) != " "}})
            i += 1
            continue
        m = re.match(r"^[-*]\s+(.*)$", s)
        if m:
            blocks.append({"type": "bulleted_list_item", "bulleted_list_item": {"rich_text": R(m.group(1))}})
            i += 1
            continue
        m = re.match(r"^\d+\.\s+(.*)$", s)
        if m:
            blocks.append({"type": "numbered_list_item", "numbered_list_item": {"rich_text": R(m.group(1))}})
            i += 1
            continue
        blocks.append({"type": "paragraph", "paragraph": {"rich_text": R(s)}})
        i += 1
    return blocks


def clear_page(page_id):
    while True:
        res = api("GET", f"/blocks/{page_id}/children?page_size=100")
        ids = [b["id"] for b in res.get("results", [])]
        if not ids:
            return
        for bid in ids:
            api("DELETE", f"/blocks/{bid}")


def append(page_id, blocks):
    batch, weight = [], 0
    for b in blocks:
        w = 1 + len(b.get("table", {}).get("children", []))
        if batch and (len(batch) >= 100 or weight + w > 900):
            api("PATCH", f"/blocks/{page_id}/children", {"children": batch})
            batch, weight = [], 0
        batch.append(b)
        weight += w
    if batch:
        api("PATCH", f"/blocks/{page_id}/children", {"children": batch})


def sync(path, page_map):
    rel = os.path.relpath(os.path.realpath(path), os.path.realpath(WORKSPACE))
    pid = page_map.get(rel)
    if not pid:
        print(f"[notion-rich] 対応ページなし: {rel}", file=sys.stderr)
        return False
    text = open(os.path.join(WORKSPACE, rel), encoding="utf-8").read()
    blocks = md_to_blocks(text, rel, page_map)
    print(f"[notion-rich] {rel} -> {pid}（{len(blocks)} ブロック）")
    clear_page(pid)
    append(pid, blocks)
    got, cur = 0, None
    while True:
        res = api("GET", f"/blocks/{pid}/children?page_size=100" + (f"&start_cursor={cur}" if cur else ""))
        got += len(res["results"])
        if not res.get("has_more"):
            break
        cur = res["next_cursor"]
    ok = got == len(blocks)
    print(f"[notion-rich] 完了: 送信 {len(blocks)} / 取得 {got} {'OK' if ok else 'MISMATCH'}")
    return ok


def main():
    global TOKEN
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    TOKEN = load_token()
    page_map = json.load(open(MAP_FILE, encoding="utf-8"))
    results = [sync(p, page_map) for p in sys.argv[1:]]
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
