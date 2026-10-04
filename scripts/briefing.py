#!/usr/bin/env python3
"""「今日の20本」Artifact の記事データを検証し、HTML を差し替えるツール。

使い方:
  python3 scripts/briefing.py date
      JST の今日の日付を表示する（例: 2026.10.04 SUN）。
  python3 scripts/briefing.py extract --html work/current.html --out work/previous.json
      既存 HTML から記事データ（const S）を JSON として取り出す。
  python3 scripts/briefing.py check --data work/articles.json
      記事データを手順書のルールで検証する。エラーがあれば終了コード 1。
  python3 scripts/briefing.py build --html work/current.html --data work/articles.json --out work/briefing.html
      検証に通ったら、許可された4か所（記事データ・日付2か所・既読キー）だけを書き換えた HTML を出力する。

標準ライブラリのみで動く（Python 3.9 以上）。
"""
import argparse
import datetime
import json
import re
import sys
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

CATS = ['国際', '政治', '経済', 'テック', '社会', 'スポーツ']
CAT_RANGE = {'国際': (3, 5), '政治': (2, 3), '経済': (4, 4), 'テック': (2, 3), '社会': (4, 5), 'スポーツ': (2, 3)}
TOTAL = 20
BODY_MIN, BODY_MAX = 120, 180
KEYS = ['cat', 'title', 'lead', 'figs', 'body', 'tl', 'terms', 'dig', 'note', 'rel', 'srcs']

S_RE = re.compile(r'const S = \[.*?\n\];', re.S)
DATELINE_RE = re.compile(r'(<div class="dateline">\s*<span>)\d{4}\.\d{2}\.\d{2} [A-Z]{3}(</span>)')
COLOPHON_RE = re.compile(r'(<div class="colophon">)\d{4}\.\d{2}\.\d{2}( 日次ブリーフィング)')
KEY_RE = re.compile(r"const KEY = 'brief-\d{8}-read';")

# 日本語の記事に混ざってはいけない文字（キリル・ハングル・アラビア・タイ・ギリシャなど）
FOREIGN_RE = re.compile(r'[Ͱ-ϿЀ-ӿ֐-׿؀-ۿ฀-๿'
                        r'ᄀ-ᇿ㄰-㆏가-힯]')
# 小文字を含む4文字以上の英単語（AI・NATO などの略語は対象外）
LATIN_WORD_RE = re.compile(r'[A-Za-z]*[a-z][A-Za-z]*')
EMOJI_RE = re.compile(r'[\U0001F000-\U0001FAFF☀-➿️]')


def jst_today():
    return datetime.datetime.now(ZoneInfo('Asia/Tokyo')).date()


def parse_date(s):
    if not s:
        return jst_today()
    return datetime.datetime.strptime(s, '%Y.%m.%d').date()


def label(d):
    return f"{d:%Y.%m.%d} {d.strftime('%a').upper()}"


def load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def extract_s(html):
    m = S_RE.search(html)
    if not m:
        raise SystemExit('エラー: HTML に `const S = [ ... ];` が見つかりません')
    return json.loads(m.group(0)[len('const S = '):-1])


def is_str(x):
    return isinstance(x, str) and x.strip() != ''


def validate(data):
    """(errors, warnings) を返す。"""
    errs, warns = [], []
    if not isinstance(data, list):
        return ['記事データが配列（[...]）になっていません'], []
    if len(data) != TOTAL:
        errs.append(f'記事数が {len(data)} 本です（{TOTAL} 本必要）')

    last_cat, order_ok = -1, True
    for i, s in enumerate(data):
        p = f'[{i}]'
        if not isinstance(s, dict):
            errs.append(f'{p} オブジェクトではありません')
            continue
        missing = [k for k in KEYS if k not in s]
        extra = [k for k in s if k not in KEYS]
        if missing:
            errs.append(f'{p} 項目が足りません: {", ".join(missing)}')
            continue
        if extra:
            errs.append(f'{p} 余分な項目があります: {", ".join(extra)}')
        p = f'[{i}]「{str(s["title"])[:20]}」'

        if s['cat'] not in CATS:
            errs.append(f'{p} cat が不正です: {s["cat"]!r}')
        else:
            c = CATS.index(s['cat'])
            if c < last_cat and order_ok:
                errs.append(f'{p} ここで分野の並び順が崩れています（国際→政治→経済→テック→社会→スポーツ）')
                order_ok = False
            last_cat = max(last_cat, c)

        for k in ('title', 'lead', 'note'):
            if not is_str(s[k]):
                errs.append(f'{p} {k} が空か文字列ではありません')
        if is_str(s['title']) and EMOJI_RE.search(s['title']):
            errs.append(f'{p} title に絵文字が入っています')

        # body: 2段落・各120〜180字
        if not (isinstance(s['body'], list) and len(s['body']) == 2 and all(is_str(b) for b in s['body'])):
            errs.append(f'{p} body は文字列2要素にしてください')
        else:
            for j, b in enumerate(s['body']):
                if not BODY_MIN <= len(b) <= BODY_MAX:
                    errs.append(f'{p} body[{j}] が {len(b)} 字です（{BODY_MIN}〜{BODY_MAX} 字）')

        # dig: 必ず2項目
        if not (isinstance(s['dig'], list) and len(s['dig']) == 2 and all(is_str(d) for d in s['dig'])):
            errs.append(f'{p} dig は文字列2要素にしてください')
        else:
            for j, d in enumerate(s['dig']):
                if d.rstrip().endswith(('？', '?', 'か。')):
                    warns.append(f'{p} dig[{j}] が問いかけで終わっています。調べた事実で書いてください')

        # figs
        figs = s['figs']
        if not isinstance(figs, list) or not all(isinstance(f, dict) and is_str(f.get('v')) and is_str(f.get('l')) and len(f) == 2 for f in figs):
            errs.append(f'{p} figs は {{v, l}} の配列にしてください')
        elif len(figs) > 3:
            errs.append(f'{p} figs が {len(figs)} 個です（最大3個）')
        elif len(figs) == 1:
            warns.append(f'{p} figs が1個です（2〜3個、なければ []）')

        # tl
        tl = s['tl']
        if not isinstance(tl, list) or not all(isinstance(t, dict) and is_str(t.get('d')) and is_str(t.get('t')) and len(t) == 2 for t in tl):
            errs.append(f'{p} tl は {{d, t}} の配列にしてください')
        elif len(tl) > 5 or 0 < len(tl) < 3:
            warns.append(f'{p} tl が {len(tl)} 項目です（3〜5項目、なければ []）')

        # terms
        terms = s['terms']
        if not isinstance(terms, list) or not all(isinstance(t, dict) and is_str(t.get('t')) and is_str(t.get('d')) and len(t) == 2 for t in terms):
            errs.append(f'{p} terms は {{t, d}} の配列にしてください')
        elif len(terms) > 2:
            errs.append(f'{p} terms が {len(terms)} 個です（最大2個）')

        # rel: 実在するインデックスで、自分自身を指さない
        rel = s['rel']
        if not isinstance(rel, list) or not all(isinstance(r, int) and not isinstance(r, bool) for r in rel):
            errs.append(f'{p} rel は整数の配列にしてください')
        else:
            for r in rel:
                if r == i:
                    errs.append(f'{p} rel が自分自身（{r}）を指しています')
                elif not 0 <= r < len(data):
                    errs.append(f'{p} rel の {r} は存在しない記事です（0〜{len(data) - 1}）')
            if len(set(rel)) != len(rel):
                errs.append(f'{p} rel に重複があります')

        # srcs: 2〜3件・URL の形式
        srcs = s['srcs']
        if not isinstance(srcs, list) or not all(isinstance(x, dict) and is_str(x.get('n')) and is_str(x.get('u')) and len(x) == 2 for x in srcs):
            errs.append(f'{p} srcs は {{n, u}} の配列にしてください')
        else:
            if not 2 <= len(srcs) <= 3:
                warns.append(f'{p} srcs が {len(srcs)} 件です（2〜3件）')
            for x in srcs:
                u = urlparse(x['u'])
                if u.scheme not in ('http', 'https') or '.' not in u.netloc or re.search(r'\s', x['u']):
                    errs.append(f'{p} URL の形式が正しくありません: {x["u"]}')

        # 日本語以外の文字の混入（参照元タイトルは原題のままでよいので対象外）
        texts = [s['title'], s['lead'], s['note']] + list(s['body']) + list(s['dig'])
        if isinstance(figs, list):
            texts += [f.get('v', '') + f.get('l', '') for f in figs if isinstance(f, dict)]
        if isinstance(tl, list):
            texts += [t.get('t', '') for t in tl if isinstance(t, dict)]
        if isinstance(terms, list):
            texts += [t.get('t', '') + t.get('d', '') for t in terms if isinstance(t, dict)]
        texts = [t for t in texts if isinstance(t, str)]
        foreign = sorted({ch for t in texts for ch in FOREIGN_RE.findall(t)})
        if foreign:
            errs.append(f'{p} 日本語以外の文字が混ざっています: {"".join(foreign)}')
        words = sorted({w for t in texts for w in LATIN_WORD_RE.findall(t) if len(w) >= 4})
        if words:
            warns.append(f'{p} 英単語が入っています（意図したものか確認）: {", ".join(words)}')

    counts = {c: sum(1 for s in data if isinstance(s, dict) and s.get('cat') == c) for c in CATS}
    for c, (lo, hi) in CAT_RANGE.items():
        if not lo <= counts[c] <= hi:
            warns.append(f'{c} が {counts[c]} 本です（目安 {lo}〜{hi} 本）')
    return errs, warns


def report(errs, warns):
    for w in warns:
        print(f'注意: {w}')
    for e in errs:
        print(f'エラー: {e}')
    if errs:
        print(f'\n検証失敗: エラー {len(errs)} 件 / 注意 {len(warns)} 件')
    else:
        print(f'検証OK（注意 {len(warns)} 件）')


def sub_once(regex, repl, text, name):
    out, n = regex.subn(repl, text)
    if n != 1:
        raise SystemExit(f'エラー: {name} の置換箇所が {n} か所見つかりました（1か所のはず）。HTML の構造が変わっていないか確認してください')
    return out


def skeleton(html):
    """書き換えてよい4か所を伏せた HTML。デザインが変わっていないかの比較に使う。"""
    html = S_RE.sub('const S = [];', html)
    html = DATELINE_RE.sub(r'\1#\2', html)
    html = COLOPHON_RE.sub(r'\1#\2', html)
    return KEY_RE.sub("const KEY = '#';", html)


def build(html, data, d):
    js = json.dumps(data, ensure_ascii=False, indent=1).replace('</', '<\\/')
    out = sub_once(S_RE, lambda _: f'const S = {js};', html, '記事データ（const S）')
    out = sub_once(DATELINE_RE, lambda m: m.group(1) + label(d) + m.group(2), out, '日付（dateline）')
    out = sub_once(COLOPHON_RE, lambda m: m.group(1) + f'{d:%Y.%m.%d}' + m.group(2), out, '日付（フッター）')
    out = sub_once(KEY_RE, lambda _: f"const KEY = 'brief-{d:%Y%m%d}-read';", out, '既読キー（KEY）')
    if skeleton(out) != skeleton(html):
        raise SystemExit('エラー: 許可された4か所以外が変わっています')
    if extract_s(out) != data:
        raise SystemExit('エラー: 書き込んだ記事データを読み戻せません')
    return out


def main():
    ap = argparse.ArgumentParser(description='「今日の20本」の検証・差し替えツール')
    sp = ap.add_subparsers(dest='cmd', required=True)
    sp.add_parser('date', help='JST の今日の日付を表示')
    p = sp.add_parser('extract', help='既存 HTML から記事データを取り出す')
    p.add_argument('--html', required=True)
    p.add_argument('--out', required=True)
    p = sp.add_parser('check', help='記事データを検証する')
    p.add_argument('--data', required=True)
    p = sp.add_parser('build', help='検証して HTML を差し替える')
    p.add_argument('--html', required=True, help='Artifact から読んだ現在の HTML')
    p.add_argument('--data', required=True, help='今日の記事データ（JSON）')
    p.add_argument('--out', required=True, help='公開用 HTML の出力先')
    p.add_argument('--date', help='YYYY.MM.DD（省略時は JST の今日）')
    a = ap.parse_args()

    if a.cmd == 'date':
        print(label(jst_today()))
        return
    if a.cmd == 'extract':
        with open(a.html, encoding='utf-8') as f:
            data = extract_s(f.read())
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        print(f'{len(data)} 本を {a.out} に書き出しました')
        return

    data = load_json(a.data)
    errs, warns = validate(data)
    report(errs, warns)
    if errs:
        sys.exit(1)
    if a.cmd == 'build':
        d = parse_date(a.date)
        with open(a.html, encoding='utf-8') as f:
            html = f.read()
        out = build(html, data, d)
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write(out)
        print(f'{label(d)} 版を {a.out} に書き出しました')


if __name__ == '__main__':
    main()
