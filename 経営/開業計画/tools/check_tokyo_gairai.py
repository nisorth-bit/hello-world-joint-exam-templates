#!/usr/bin/env python3
"""東京都外来医療計画ページの月次確認（外来医師過多区域の指定の公表を見逃さないため）。

ページの更新日と「検討を進めております」の文面を基準と比べ、
結果を macOS の通知で知らせ、checklist.md の「定期的に見るページ」表（最終確認日・結果）を
更新してコミットする。

実行: python3 tools/check_tokyo_gairai.py [--no-commit]
定期実行: ~/Library/LaunchAgents/com.nisorth.tokyo-gairai-check.plist（毎月1日 9:00）
  launchd からはデスクトップ配下を読めない（macOSのプライバシー保護）ため、
  このファイルのコピーを ~/Library/Application Support/tokyo-gairai-check/ に置いて実行する。
  その場合 checklist.md は更新できず、通知とログだけになる。
  このファイルを直したら、コピーも置き換えること。
"""
import datetime
import html
import re
import subprocess
import sys
from pathlib import Path

URL = "https://www.hokeniryo.metro.tokyo.lg.jp/iryo/iryo_hoken/kanren/gairaikeikaku"
BASE_UPDATED = "2026年4月24日"  # 基準の更新日。指定公表を反映したら書き換える
BASE_PHRASE = "検討を進めております"  # 未指定の間は節にこの文面がある
SECTION = "外来医師過多区域に係る無床診療所の開設について"

PLAN_DIR = Path.home() / "Desktop/AI/hello-world/経営/開業計画"
CHECKLIST = PLAN_DIR / "checklist.md"
ROW_PREFIX = "| [東京都外来医療計画"


def fetch():
    r = subprocess.run(
        ["/usr/bin/curl", "-sSL", "--max-time", "30", URL],
        capture_output=True,
    )
    if r.returncode != 0 or not r.stdout:
        return None
    return r.stdout.decode("utf-8", errors="replace")


def judge(page):
    """(変更の有無, 結果の文面) を返す。"""
    if page is None:
        return True, "取得失敗（手で確認する）"
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", page)))
    m = re.search(r"更新日\s*(\d{4}年\d{1,2}月\d{1,2}日)", text)
    updated = m.group(1) if m else None
    i = text.find(SECTION)
    section = text[i : i + 800] if i >= 0 else ""

    changes = []
    if updated is None:
        changes.append("更新日を読み取れない")
    elif updated != BASE_UPDATED:
        changes.append(f"更新日が{updated}に変更")
    if not section:
        changes.append("過多区域の節が見つからない")
    elif BASE_PHRASE not in section:
        changes.append("「検討を進めております」の文面が消えた")

    if changes:
        return True, "**変更あり**：" + "、".join(changes) + "。ページを確認する"
    return False, f"未指定（更新日{updated}・「検討を進めております」のまま）"


def update_checklist(today, result):
    lines = CHECKLIST.read_text(encoding="utf-8").split("\n")
    for n, line in enumerate(lines):
        if line.startswith(ROW_PREFIX):
            cells = line.split(" | ")
            cells[-2] = today
            cells[-1] = result + " |"
            lines[n] = " | ".join(cells)
            CHECKLIST.write_text("\n".join(lines), encoding="utf-8")
            return True
    return False


def notify(message):
    subprocess.run(
        [
            "/usr/bin/osascript",
            "-e",
            f'display notification "{message}" with title "外来医師過多区域の月次確認"',
        ],
        capture_output=True,
    )


def main():
    today = datetime.date.today().isoformat()
    changed, result = judge(fetch())
    print(f"{today} {result}", flush=True)
    notify(re.sub(r'[*"]', "", result))

    try:
        found = update_checklist(today, result)
    except OSError as e:
        print(f"checklist.md を更新できない（{e.strerror}）。通知のみ", flush=True)
        return 0
    if not found:
        print("checklist.md の該当行が見つからない", flush=True)
        return 1

    if "--no-commit" not in sys.argv:
        subprocess.run(
            [
                "/usr/bin/git",
                "commit",
                "-q",
                "-m",
                f"chore(clinic): 外来医師過多区域の月次確認 {today}",
                "--",
                str(CHECKLIST),
            ],
            cwd=PLAN_DIR,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
