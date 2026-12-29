# 再現用入力を分ける

**合成デモ**：ルートREADMEのquickstartの後、次のコマンドで同一視野の仮想Z入力を試す。模擬Zの濃淡は人工的な変化で、合焦や精度の実験ではない。
```sh
python engine/xyzct.py local-data/shapes/stack.npy --axes ZYX --primary-channel 1 --channel-map "1:synthetic:#0000FF" --out runs/synthetic-export
python notebook.py projection runs/synthetic-projection --export runs/synthetic-export --t 1 --same-fov --target "明るい図形を投影XYで囲む"
python notebook.py slices runs/synthetic-slices --export runs/synthetic-export --page 1 --target "各平面の明るい図形を独立に囲む"
```
出力の全景・選択チャネル、対象と参照の区別を確認する。この手順はプロンプトを組み立てるだけでモデルを呼ばない。

**過去のBBBC試験**：実画像・正解・モデル出力はGitに同梱しない。正確な旧マスクの再デコードには手元の旧配布ZIPまたは結果ZIPが必要で、再生成しても同じマスクになるとは限らない。BBBC018のDNA/pH3による輪郭推定、別実験のDNA/F-actin composite、BBBC006のZ投影は異なる条件。

- [BBBC018v1](https://bbbc.broadinstitute.org/BBBC018)：取得条件・機関表示・利用条件は配布元を確認。モデルに渡すチャネルと、伏せておく基準／補助チャネルを別ディレクトリに置く。前処理・視野選択・RGB割当・デコーダ・採点時のignore領域・SHAを固定して比較する。
- [BBBC006v1](https://bbbc.broadinstitute.org/BBBC006)：旧投影デモは a02/site1/w1 Hoechst、Z4,8,12,14,16,18,20,24,28、同一視野。元ZIPの正規化済み9平面がある時だけ同ZIP内の prepare_demo.py を用いる。異なる取得条件やLUTから作った画像は「同一入力での再現」と扱わない。

## 次のブラインド試験：渡すものを限定する

生成側に、このリポジトリ全体、過去のprofileの根拠、reports/、評価コード・正解を共有しない。事前に評価者が対象・条件・固定指示を決め、**新しい空フォルダ**に選んだ入力PNG、必要なら添付する言葉の凡例・凍結プロンプトだけをコピーして渡す（画像渡し専用の準備runでも、run全体でなくreceipt-spec記載の入力と該当PROMPT本文だけ）。生成側から評価者の保管場所へアクセスできない環境を選ぶ。検索あり試験では一般的な生物学の問いのみ許可し、データセット名・正解・当該視野を調べない。採点側で適用したデコーダ版と実出力ハッシュを別に保存する。
