# news-collector — 今日の20本

Claude のルーティン「日次ニュースブリーフィング」（毎日 7:00 JST）が使うリポジトリです。
国内外のニュース20本を、中学生にも伝わる言葉でまとめた Artifact「今日の20本」を毎朝更新します。

「見やすく・理解しやすく・人に話しやすく・楽しく・スキルアップにつながる」をめざして、ページには次のしかけがあります。

| しかけ | 場所 | ねらい |
|---|---|---|
| 今日を3行で（コピーできる） | ページ上部 | 開いて10秒で全体がわかる。家族やチャットにそのまま送れる |
| まずはこの3本・ほっとひと息 | ページ上部 | どれから読むか迷わない。重い話題ばかりにならない |
| 分野の色・記事の絵文字 | 一覧 | 見出しを読む前に、分野と中身の見当がつく |
| 「くらし」の印・くらしとのつながり | 一覧・記事 | 自分の暮らしに関係する記事がひと目でわかる |
| 本文中の用語（点線） | 記事 | 押すとその場で意味が出る。読む流れを止めない |
| 話のネタ・聞かれたら・聞いてみる（コピーできる） | 記事 | 家族や同僚にそのまま話せる一言、突っ込まれたときの答え、会話が続く質問 |
| 今日のニュースクイズ（3問） | 一覧の最後 | 読んだ内容を楽しく確かめる。回答はその端末にだけ保存 |
| 考える（思考の型・ヒント・考え方の一例） | 記事 | 数字を読む・立場を変える・反対から考えるなど、型のある問いで考える力をきたえる。ヒントと一例は押すまで隠れている |
| ニュースをつなげて考える | 一覧の最後 | 今日の記事を2〜4本つなぐ問い。手順にそって考え、自分の考えをメモ（その端末にだけ保存）してから一例と比べる |
| 今日の言葉 | 一覧の最後 | 今日の記事に出た、仕事や会話で使える言葉を1つ。意味と使い方の例文つき |

- 公開先: https://claude.ai/code/artifact/ced07649-e43c-4bb5-884f-4d2c6d934a1f
- ルーティンの実行手順: [BRIEFING_TASK.md](BRIEFING_TASK.md)

## 中身

| パス | 役割 |
|---|---|
| `BRIEFING_TASK.md` | ルーティンが毎回読む手順書（ニュースの選び方・記事の型・文章のルール・公開手順） |
| `scripts/briefing.py` | 記事データ・特集データの検証と、HTML の6か所（記事データ・特集データ・お気に入りワード・日付2か所・既読キー）の差し替え |
| `template/briefing.html` | ページのデザインの正本。ルーティンは毎朝これを土台に組み立てる（見本として 2026.10.12 分のデータ入り） |

## お気に入りワード

ページ上部の「★ お気に入りワード」欄の「編集」から、追いかけたい単語（例: 東京ガス）を最大10個登録できます。
ワードは Artifact のデータベース（`settings/favorites` の `words`）に保存され、毎朝のルーティンがそれを読んで関連ニュースを探し、「★ お気に入り」欄に1ワードあたり最大2本載せます。
主要20本の中に関係する記事があれば、その記事にも ★ 印が付きます。登録・削除は次の朝の更新から反映されます。
編集できるのは Artifact の持ち主（と編集者）だけです。

## スクリプトの使い方

Python 3.9 以上、追加のライブラリは不要です。

```bash
python3 scripts/briefing.py date                                   # JST の今日（例: 2026.10.04 SUN）
python3 scripts/briefing.py extract --html work/current.html --out work/previous.json [--day-out work/previous_day.json]
python3 scripts/briefing.py check --data work/articles.json --day work/day.json --favs work/favorites.json   # 検証のみ
python3 scripts/briefing.py build --html template/briefing.html --data work/articles.json --day work/day.json --favs work/favorites.json --out work/briefing.html
```

`work/` は作業用で、git には入りません。

## 手順を変えたいとき

ニュースの本数・分野の内訳・文章のルールなどは `BRIEFING_TASK.md` を編集して main に push すれば、次回の実行から反映されます。
本数や字数の機械チェックを変えるときは、`scripts/briefing.py` の先頭にある定数（`TOTAL`、`BODY_MIN`、`BODY_MAX`、`TALK_MAX`、`THINK_TYPES`、`QUIZ_N` など）もあわせて直してください。

デザインを変えたいときは `template/briefing.html` を編集して main に push します。次の朝の実行から公開中のページに反映されます。書き換えの目印（`const S = [`〜`\n];`、`const DAY = {`〜`\n};`、`const FAV = [...]`、日付2か所、`const KEY`）は消さないでください。
