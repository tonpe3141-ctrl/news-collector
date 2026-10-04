# news-collector — 今日の20本

Claude のルーティン「日次ニュースブリーフィング」（毎日 7:00 JST）が使うリポジトリです。
国内外のニュース20本を、中学生にも伝わる言葉でまとめた Artifact「今日の20本」を毎朝更新します。

- 公開先: https://claude.ai/code/artifact/ced07649-e43c-4bb5-884f-4d2c6d934a1f
- ルーティンの実行手順: [BRIEFING_TASK.md](BRIEFING_TASK.md)

## 中身

| パス | 役割 |
|---|---|
| `BRIEFING_TASK.md` | ルーティンが毎回読む手順書（ニュースの選び方・記事の型・文章のルール・公開手順） |
| `scripts/briefing.py` | 記事データの検証と、HTML の5か所（記事データ・お気に入りワード・日付2か所・既読キー）の差し替え |
| `template/briefing.html` | ページのデザインの控え（2026.10.04 時点）。正本は公開中の Artifact |

## お気に入りワード

ページ上部の「★ お気に入りワード」欄の「編集」から、追いかけたい単語（例: 東京ガス）を最大10個登録できます。
ワードは Artifact のデータベース（`settings/favorites` の `words`）に保存され、毎朝のルーティンがそれを読んで関連ニュースを探し、「★ お気に入り」欄に1ワードあたり最大2本載せます。
主要20本の中に関係する記事があれば、その記事にも ★ 印が付きます。登録・削除は次の朝の更新から反映されます。
編集できるのは Artifact の持ち主（と編集者）だけです。

## スクリプトの使い方

Python 3.9 以上、追加のライブラリは不要です。

```bash
python3 scripts/briefing.py date                                   # JST の今日（例: 2026.10.04 SUN）
python3 scripts/briefing.py extract --html work/current.html --out work/previous.json
python3 scripts/briefing.py check --data work/articles.json --favs work/favorites.json   # 記事データの検証のみ
python3 scripts/briefing.py build --html work/current.html --data work/articles.json --favs work/favorites.json --out work/briefing.html
```

`work/` は作業用で、git には入りません。

## 手順を変えたいとき

ニュースの本数・分野の内訳・文章のルールなどは `BRIEFING_TASK.md` を編集して main に push すれば、次回の実行から反映されます。
本数や字数の機械チェックを変えるときは、`scripts/briefing.py` の先頭にある定数（`TOTAL`、`BODY_MIN`、`BODY_MAX` など）もあわせて直してください。
