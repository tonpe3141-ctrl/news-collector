#!/usr/bin/env python3
"""Antigravity 定期タスク用の準備・公開スクリプト。

使い方:
  python3 scripts/publish.py prepare [--edition 朝刊|昼刊|夕刊]
      1. JST の今日の日付を表示
      2. 公開用リポジトリ (daily-briefing) を同期し、前回の index.html を work/current.html にコピー
      3. Google スプレッドシートからお気に入りワードを読み込み work/favorites.json に保存
      4. 朝刊は history、昼刊・夕刊は edition チェックを表示（朝刊未公開なら終了コード 2）

  python3 scripts/publish.py deploy --html work/briefing.html --edition 朝刊 [--summary "1文要約"]
      組み立て済みの HTML と PWA アセットを公開用リポジトリ (daily-briefing) にコピーし、
      GitHub Pages (https://tonpe3141-ctrl.github.io/daily-briefing/) へ push する。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / 'work'
TEMPLATE_HTML = ROOT / 'template' / 'briefing.html'
PWA_DIR = ROOT / 'template' / 'pwa'
BRIEFING_PY = ROOT / 'scripts' / 'briefing.py'

PUBLISH_REPO = os.environ.get('BRIEFING_PUBLISH_REPO', 'tonpe3141-ctrl/daily-briefing')
PUBLISH_DIR = Path(os.environ.get('BRIEFING_PUBLISH_DIR', f'/home/antigravity/{PUBLISH_REPO}'))
PUBLISH_URL = os.environ.get('BRIEFING_PUBLISH_URL', 'https://tonpe3141-ctrl.github.io/daily-briefing/')
FAV_SHEET_ID = os.environ.get('BRIEFING_FAV_SHEET_ID', '1O3LhY__CG8DoKP2psnWHzBBWY5Cts5OOAjFJVYEDp44')
FAV_SHEET_RANGE = os.environ.get('BRIEFING_FAV_SHEET_RANGE', 'お気に入り!A2:A11')
FAV_MAX = 10
FAV_LEN = 30


def run(cmd, cwd=None, check=True, capture=False):
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        check=check,
        text=True,
        capture_output=capture,
    )


def sync_publish_repo():
    if (PUBLISH_DIR / '.git').exists():
        run(['git', 'fetch', 'origin', 'main'], cwd=PUBLISH_DIR, capture=True)
        run(['git', 'checkout', 'main'], cwd=PUBLISH_DIR, capture=True)
        run(['git', 'pull', '--ff-only', 'origin', 'main'], cwd=PUBLISH_DIR, capture=True)
    else:
        PUBLISH_DIR.parent.mkdir(parents=True, exist_ok=True)
        run(['git', 'clone', f'https://github.com/{PUBLISH_REPO}.git', str(PUBLISH_DIR)], capture=True)


def sanitize_words(rows):
    out = []
    seen = set()
    for row in rows:
        if not isinstance(row, list) or not row:
            continue
        raw = str(row[0] or '')
        w = unicodedata.normalize('NFKC', raw)
        w = re.sub(r'\s+', ' ', w).strip()
        w = re.sub(r'[\n\];]', '', w)[:FAV_LEN].strip()
        if w and w not in seen:
            seen.add(w)
            out.append(w)
        if len(out) >= FAV_MAX:
            break
    return out


def fetch_favorites():
    if not FAV_SHEET_ID:
        return [], 'お気に入りシートIDが未設定のため [] で続行します'
    try:
        res = run(
            ['gsheets', 'readonly', 'read', FAV_SHEET_ID, FAV_SHEET_RANGE, '--json'],
            check=True,
            capture=True,
        )
        rows = json.loads(res.stdout) if res.stdout.strip() else []
        if not isinstance(rows, list):
            rows = []
        words = sanitize_words(rows)
        return words, None
    except Exception as e:
        return [], f'注意: Google スプレッドシートからお気に入りワードを取得できませんでした（{e}）。[] で続行します'


def cmd_prepare(edition):
    WORK.mkdir(parents=True, exist_ok=True)

    # 1. JST 日付
    d_res = run([sys.executable, str(BRIEFING_PY), 'date'], capture=True)
    today = d_res.stdout.strip()
    print(f'=== 今日 (JST): {today} / 刊: {edition} ===')

    # 2. 公開リポジトリを同期して前回ページを取得
    prev_ok = False
    try:
        sync_publish_repo()
        prev_src = PUBLISH_DIR / 'index.html'
        cur_dst = WORK / 'current.html'
        if prev_src.exists():
            shutil.copy2(prev_src, cur_dst)
            prev_ok = True
            print(f'前回ページを {cur_dst} に保存しました')
        else:
            if cur_dst.exists():
                cur_dst.unlink()
            print('注意: 公開リポジトリに前回の index.html がありません（初回公開扱い）。build 時は --prev を付けないでください')
    except Exception as e:
        print(f'注意: 公開リポジトリの同期に失敗しました（{e}）。--prev なしで続行してください')

    # 3. 見本 JSON の書き出し
    run(
        [
            sys.executable,
            str(BRIEFING_PY),
            'extract',
            '--html',
            str(TEMPLATE_HTML),
            '--out',
            str(WORK / 'sample.json'),
            '--day-out',
            str(WORK / 'sample_day.json'),
        ],
        capture=True,
    )

    # 4. お気に入りワードの取得
    words, warn = fetch_favorites()
    fav_path = WORK / 'favorites.json'
    fav_path.write_text(json.dumps(words, ensure_ascii=False) + '\n', encoding='utf-8')
    if warn:
        print(warn)
    print(f'お気に入りワード ({len(words)} 件): {json.dumps(words, ensure_ascii=False)}')

    # 5. 履歴 / 刊チェック
    if not prev_ok:
        if edition != '朝刊':
            print('→ 前回のページがないため、朝刊として作ってください。')
            sys.exit(2)
        return

    if edition == '朝刊':
        print('\n--- 過去の記録 (history) ---')
        run([sys.executable, str(BRIEFING_PY), 'history', '--html', str(WORK / 'current.html')], check=False)
    else:
        print(f'\n--- {edition} チェック ---')
        res = run(
            [sys.executable, str(BRIEFING_PY), 'edition', '--html', str(WORK / 'current.html'), '--edition', edition],
            check=False,
        )
        if res.returncode != 0:
            sys.exit(res.returncode)


def cmd_deploy(html_path, edition, summary):
    src = Path(html_path)
    if not src.exists():
        raise SystemExit(f'エラー: {src} が見つかりません')

    sync_publish_repo()

    # HTML と PWA アセットを配置
    shutil.copy2(src, PUBLISH_DIR / 'index.html')
    if PWA_DIR.exists():
        for item in PWA_DIR.iterdir():
            if item.is_file():
                shutil.copy2(item, PUBLISH_DIR / item.name)
    (PUBLISH_DIR / '.nojekyll').write_text('', encoding='utf-8')

    # Git ユーザー設定が未設定の場合のフォールバック
    for key, val in (('user.name', 'Antigravity Bot'), ('user.email', 'bot@antigravity.local')):
        r = run(['git', 'config', '--get', key], cwd=PUBLISH_DIR, check=False, capture=True)
        if r.returncode != 0 or not r.stdout.strip():
            run(['git', 'config', key, val], cwd=PUBLISH_DIR)

    run(['git', 'add', '-A'], cwd=PUBLISH_DIR)
    status = run(['git', 'status', '--porcelain'], cwd=PUBLISH_DIR, capture=True).stdout.strip()
    if not status:
        print(f'変更なし（すでに最新が公開済み）: {PUBLISH_URL}')
        return

    d_res = run([sys.executable, str(BRIEFING_PY), 'date'], capture=True)
    today = d_res.stdout.strip().split()[0]
    msg = f'{today} {edition}' + (f': {summary}' if summary else '')
    run(['git', 'commit', '-m', msg], cwd=PUBLISH_DIR, capture=True)
    run(['git', 'push', 'origin', 'main'], cwd=PUBLISH_DIR, capture=True)
    print(f'公開完了: {PUBLISH_URL}')


def main():
    ap = argparse.ArgumentParser(description='「今日のニュース」Antigravity 準備・公開ツール')
    sp = ap.add_subparsers(dest='cmd', required=True)

    p_prep = sp.add_parser('prepare', help='前回ページとお気に入りワードを取得し、履歴/刊チェックを行う')
    p_prep.add_argument('--edition', choices=['朝刊', '昼刊', '夕刊'], default='朝刊')

    p_dep = sp.add_parser('deploy', help='生成した HTML と PWA ファイルを GitHub Pages へ公開する')
    p_dep.add_argument('--html', required=True, help='ビルド済みの HTML パス（例: work/briefing.html）')
    p_dep.add_argument('--edition', choices=['朝刊', '昼刊', '夕刊'], default='朝刊')
    p_dep.add_argument('--summary', default='', help='コミットメッセージに添える1文要約')

    args = ap.parse_args()
    if args.cmd == 'prepare':
        cmd_prepare(args.edition)
    elif args.cmd == 'deploy':
        cmd_deploy(args.html, args.edition, args.summary)


if __name__ == '__main__':
    main()
