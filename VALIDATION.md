# v0.1.11 ローカル確認
- 通常長方形XY（256×64）で、有効領域外の明らかな色領域61×31のscan停止・raw保持・merge停止、正常な長方形のscan/merge成功、保存済みaccepted planのraw再検査を合成テストで確認。従来投影の閾値と許容幅を変更していない。
- 自動テスト65件（63成功、ImageJ JAR・tifffile未導入の2件はスキップ）。今回の変更は余白チェックのみ。デコーダ・以前の成績・他の見直し項目は変更せず、実モデル・Fiji GUI検証なし。

# v0.1.10 ローカル確認
- 自動テスト63件（61成功、ImageJ JAR・tifffile未導入の2件はスキップ）。新しい合成fixtureは512から256の1px境界を含む2ID保持、長方形パディング、Z投影・独立平面・crop・legacyレビューでのraw先行デコード、4096²の1px予約色、paletteと上限拒否、ID消失/分断のQC・crop保持・ROI停止。
- 4096²の細い枠を持つ合成fixtureで動作確認したが、全4K生物画像のメモリ・実行時間・精度は保証しない。新規モデル呼出し・実Java/Fiji操作・旧成績の再採点はしていない。

# v0.1.9 ローカル確認
- 58件（56成功、ImageJ JAR・tifffile未導入の2件はスキップ）。合成データで1px黒境界、最終cropのrawマゼンタ、marker入力不一致、実overview座標とlegacy isolated run、3経路のdecoder/filter固定、ROI出力メタデータを検証。ROIメタデータの新テストはJavaの呼出しを模擬しており実際のImageJ変換ではない。
- 画像生成モデル・Fiji GUI・画像認識精度の新しい検証なし。実画像9枚の [事後比較](reports/2026-12-29/decoder-filter-trial.md) は旧成績と別の探索的記録。

# v0.1.8 ローカル安全処理の確認
- 分断した色領域、フィルタ後のseedless島とJPEG、異なるrun/crop/生画像のレシート不一致、未検証読込の明示、同一crop rawの拒否、合成表示の原画素一致、ROI分断IDの拒否を合成データで確認。旧成績は再集計していない。今回のテストは実モデル出力やサービスのログ認証を保証しない。
- ローカル自動テスト53件（51成功、ImageJ JARとtifffile未導入の2件はスキップ）。NotebookのXY・投影・独立平面について各全景／明示承認cropのCLIを確認。
- 旧版の出力はコピー済みスクリプトを保持する。新decoderと旧planの混用を拒否。

# v0.1.7 確認範囲
- v0.1.6をベースにした可搬ZIP。既存カード0.1.0の定義・根拠はそのまま。原著に基づく生物学のメモは別ファイルで、デフォルトの描画指示ではない。
- 単一の濃淡入力ではRGB凡例を生成しない。1チャネルの疑似色表示は色名のみ。明示した多色入力のみ、当該配色の短い説明を加える。索引のみの表示はカードを展開しない。
- NotebookのCLI試験は6件。既知/任意のRGB凡例、未使用/不明、全景と選択クロップでの元画像の画素・凡例の一致、改変拒否、projectionと独立平面、3Dの停止、未採用cueの非混入を確認。旧エンジン43件のうち41件成功、2件は環境依存スキップ。新しいNB/Gemini呼出しやFiji GUIでの試験なし。分割精度・文献メモの効果は未検証。
- テスト再実行：`python -m unittest discover -s tests -v` および `python -m unittest discover -s engine/tests -v`。
    
# v0.1.6 確認範囲
- ベース：エンジン v0.1.5（[旧配布物の照合情報](reports/development-history/README.md#archive-checksums)）。既存CLIはengine/へ同梱。メインSkillの追加でNotebook用runだけ専用の意味指示を使う。
- 既存43件のうち41件成功。ImageJ jar使用の往復試験、追加依存tifffile使用のhyperstack試験の2件は環境依存でスキップ。NotebookのCLI試験4件成功（任意細胞カード/手掛かりの有無と証拠固定、別対象の3出力経路の全景＋実際の選択クロップ、3D・不正cue・改変の拒否、観察の記録がプロンプトを更新しないこと）。`python -m unittest discover -s tests -v` および `python -m unittest discover -s engine/tests -v` で再実行。
- 新しいNotebookの実験プロンプトでAgy/NBの実生成やFiji GUIの操作は未実施。2D出力のみで、3Dマスクや学習精度を実証していない。旧版での複数画像受け渡しの成功は、新カードの科学的妥当性を意味しない。
