#!/usr/bin/env python3
"""
post-commit から呼ばれ、整形外科臨床/ 以下の .md を Notion に自動登録・同期する。

- 直前のコミットで追加/変更された .md → Notion に同期（未登録なら先にページ作成）
- コミットに含まれていなくても未登録の .md があれば登録（取りこぼし防止）
- 親ページ：手術計画・記事の upper_limb/lower_limb は固定ID、それ以外は
  同じフォルダ（なければ上位フォルダ）の登録済みファイルと同じ親ページ
- 通信エラーは3回までリトライ

トークンは NOTION_TOKEN 環境変数（sync_to_notion.py と同じ）。
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

WORKSPACE = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                           capture_output=True, text=True, check=True).stdout.strip()
MAP_FILE = os.path.join(WORKSPACE, ".cursor", "notion-page-map.json")
SYNC_SCRIPT = os.path.join(WORKSPACE, ".cursor", "sync_to_notion.py")
TARGET_ROOT = "整形外科臨床"
API_BASE = "https://api.notion.com/v1"
RETRIES = 3

# 手術計画・記事は従来の auto_register_notion.py と同じ親ページに置く
FIXED_PARENTS = {
    "整形外科臨床/手術計画・記事/upper_limb/": "35165fad-9a7d-8114-805d-f0673560a91a",
    "整形外科臨床/手術計画・記事/lower_limb/": "35165fad-9a7d-8144-bc1a-fde2952a9450",
}


def log(msg):
    print(f"[notion-auto-sync] {msg}", flush=True)


def api(method, path, body=None):
    req = urllib.request.Request(
        API_BASE + path, method=method,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {os.environ['NOTION_TOKEN']}",
                 "Notion-Version": "2022-06-28",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def load_map():
    with open(MAP_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_map(m):
    with open(MAP_FILE, "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=2)


def extract_title(rel_path):
    """H1（＋H2）からタイトルを作る（auto_register_notion.py と同じ規則）。"""
    h1 = h2 = ""
    with open(os.path.join(WORKSPACE, rel_path), encoding="utf-8") as f:
        for line in f:
            line = line.rstrip()
            if not h1 and line.startswith("# "):
                h1 = line[2:].strip()
            elif not h2 and line.startswith("## "):
                h2 = line[3:].strip()
            if h1 and h2:
                break
    if h1 and h2:
        return f"{h1}（{h2}）"
    return h1 or h2 or os.path.basename(rel_path)[:-3]


def resolve_parent(rel_path, page_map):
    for prefix, parent_id in FIXED_PARENTS.items():
        if rel_path.startswith(prefix):
            return {"type": "page_id", "page_id": parent_id}
    folder = os.path.dirname(rel_path)
    while folder.startswith(TARGET_ROOT):
        sibling = next((pid for p, pid in page_map.items()
                        if os.path.dirname(p) == folder), None)
        if sibling:
            return api("GET", f"/pages/{sibling}")["parent"]
        folder = os.path.dirname(folder)
    return None


def register(rel_path, page_map):
    parent = resolve_parent(rel_path, page_map)
    if not parent:
        log(f"親ページが決められないためスキップ: {rel_path}（同じフォルダに登録済みファイルがありません）")
        return False
    title = extract_title(rel_path)
    page = api("POST", "/pages", {
        "parent": parent,
        "properties": {"title": {"title": [{"text": {"content": title}}]}}})
    page_map = load_map()
    page_map[rel_path] = page["id"]
    save_map(page_map)
    log(f"新規登録: {rel_path} -> {page['id']}（{title}）")
    return True


def sync(rel_path):
    for attempt in range(1, RETRIES + 1):
        r = subprocess.run([sys.executable, "-u", SYNC_SCRIPT, rel_path], cwd=WORKSPACE)
        if r.returncode == 0:
            return True
        log(f"同期失敗（{attempt}/{RETRIES}）: {rel_path}")
        time.sleep(10 * attempt)
    return False


def main():
    changed = subprocess.run(
        ["git", "diff-tree", "--no-commit-id", "--name-only", "--diff-filter=AMR", "-r", "HEAD"],
        cwd=WORKSPACE, capture_output=True, text=True, check=True).stdout.splitlines()
    changed = [p for p in changed if p.startswith(TARGET_ROOT + "/") and p.endswith(".md")
               and os.path.exists(os.path.join(WORKSPACE, p))]

    page_map = load_map()
    unregistered = []
    for root, dirs, files in os.walk(os.path.join(WORKSPACE, TARGET_ROOT)):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), WORKSPACE)
            if name.endswith(".md") and rel not in page_map:
                unregistered.append(rel)

    targets = sorted(set(changed) | set(unregistered))
    if not targets:
        log("対象ファイルなし")
        return
    log(f"対象 {len(targets)} 件: {', '.join(targets)}")

    failed = []
    for rel in targets:
        try:
            if rel not in load_map() and not register(rel, load_map()):
                failed.append(rel)
                continue
        except (urllib.error.URLError, KeyError, RuntimeError) as e:
            log(f"登録エラー: {rel}: {e}")
            failed.append(rel)
            continue
        if not sync(rel):
            failed.append(rel)
    if failed:
        log(f"失敗 {len(failed)} 件: {', '.join(failed)}（次回コミット時、または手動で再実行）")
    else:
        log("完了")


if __name__ == "__main__":
    main()
