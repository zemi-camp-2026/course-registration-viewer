# ブラウザ内PDF解析の技術検証

本番デプロイ対象の `src/` から分離した検証用ページ。DB接続や登録処理は行わない。

## 起動方法

リポジトリ直下で実行する。

```powershell
python -m http.server 8080 --bind 127.0.0.1 --directory experiments/pdf-browser
```

ブラウザで http://127.0.0.1:8080/ を開き、受領した `input/2026schedule.pdf` を選択する。比較用CSVに `output/2026schedule.csv` を指定して解析開始すると、件数と全行の一致判定（順序を除く）が表示される。CSVの保存も可能。PDFとCSVはこのリポジトリにはコピーしていない。

## 構成

- `pdf_to_courses_csv.py`: 他チームから受領した解析スクリプト（変更なし）。
- `worker.js`: Web Worker上でPyodide 0.29.3を起動し、pdfplumber 0.11.8とpdfminer.six 20251107で解析する。
- `app.js`: ファイル選択、解析結果表示、中止、CSV保存。
- `test.mjs`: Playwrightによる実PDFと既存CSVの比較。

Pyodideの配布元（jsDelivr）とPyPIへのネットワーク接続が必要。PDFはブラウザのメモリ上に置き、外部へ送信しない。画像描画用のpypdfium2は使用しないため、依存関係の自動解決を無効にし、文字・表の抽出に必要なライブラリを明示的にロードする。画像描画機能は検証対象外。

## 自動検証

既存の `e2e/` にPlaywrightとChromiumがインストールされている状態で実行する。

```powershell
node experiments/pdf-browser/test.mjs '<受領したcourses_csvフォルダのパス>'
```

## 検証結果（2026年12月30日）

WindowsのPlaywright Chromiumで2回実行し、両方とも受領CSVと全行一致した。2回目の計測結果:

| 項目 | 結果 |
|---|---:|
| 読み取った行 | 2403 |
| 出力件数 | 773 |
| 不足・追加 | 各0件 |
| 環境準備 | 約4.3秒 |
| 解析・比較 | 約21.3秒 |

PDF内の色指定に関するpdfminerの警告が2440件発生したが、抽出結果に差はなかった。メモリ使用量の計測は未実施。

## 本番統合前の確認

- 2026年度以外のPDF形式、低性能PC・スマートフォンでの処理時間とメモリ使用量を確認する。
- 外部CDN・PyPIへの依存、ライブラリのライセンス、配布方法、バージョン更新方針を決める。
- 解析結果のプレビュー・年度指定・サーバー側の入力検証・取り込み権限を実装する。
- CSV取り込みを代替手段として残す。
