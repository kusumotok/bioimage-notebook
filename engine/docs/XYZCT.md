# XYZCT モンタージュと選択した平面の処理（試用版）

**v0.1.5標準は単一TのC別Z最大値投影＋別ファイルの同一視野Z参照。README_JA.md冒頭の projection_adaptive.py / TASK_PROJECTION.txt を使用します。v0.1.4の独立Z/Tモードは個別平面マスクが必要な場合に利用できます。** 以下は従来のC別表示と単独XY処理の説明で、--montage-mode separate を明示して選択します。C番号と意味、元のT/Z・XYを読み誤らない基本事項は共通です。

Agy が 5 次元の撮影データ全体を眺め、処理すべき **Z/T 平面とチャネル** を選ぶための補助です。画像生成にモンタージュ全体を入れるのではなく、選択後に同じ平面の原寸 PNG を渡します。3D の細胞対応付け、時間方向の追跡、投影の自動決定、体積・蛍光定量は行いません。

## 1. Fiji から入力を用意する

- Bio-Formats 等で元画像を開き、Fiji の Image Properties で Width / Height / Channels / Slices / Frames とチャネルの意味を確認します。ROI が有効なままの切り出しや、RGB 化、Z projection はしません。
- 元のスタックを別名の ImageJ TIFF または軸情報を持つ OME-TIFF として保存します。元画像・元 ROI はそのまま保持します。
- Python に NumPy / Pillow が必要。複数平面の ImageJ TIFF・OME-TIFF には別途 `tifffile` が必要です（既存の環境にある場合は追加不要）。単一の通常グレースケール TIFF と NPY は tifffile なしで読めます。
- TIFF が複数シリーズを含む場合、正しいシリーズを選びます。番号は TIFF の `--series` だけ 0 始まり。C/Z/T の指定はすべて Fiji と同じ 1 始まりです。
- NPY を使う場合、ndarray の実際の次元順序を `--axes` に渡します。たとえば array.shape が (T,Z,C,Y,X) なら TZCYX。単に「XYZCT の画像だから XYZCT」とは指定しません。軸情報がない TIFF も正しい次元順序を確認のうえ明示してください。既知の TIFF 軸情報と矛盾する指定は拒否されます。

## 2. モンタージュと処理候補の PNG を作る

例: DNA=C1, pH3=C2, C3 も参考に表示し、T1〜2・Z1〜5 を対象にする。

```sh
python xyzct.py my_stack.ome.tif --primary-channel 1 --channel-map "1:DNA:#0000FF" --marker-channel 2 --channel-map "2:pH3:#00FF00" --extra-channel 3 --montage-mode separate --t 1-2 --z 1-5 --out review_stack
```

NPY の例:

```sh
python xyzct.py my_stack.npy --axes TZCYX --primary-channel 1 --channel-map "1:DNA:#0000FF" --marker-channel 2 --channel-map "2:pH3:#00FF00" --all-channels --montage-mode separate --out review_stack
```

- 主チャネルは `--primary-channel`（旧 `--dna-channel` と同じスロット）。染色名は `--channel-map` で明示。スロット名だけからDNAとは推定しない。
- `--marker-channel` は省略可能。実際の染色名・意味は Agy に伝えます（コードが pH3 と仮定するわけではありません）。
- `--extra-channel 3 --extra-channel 4` のように追加の参照チャネルを指定できます。`--all-channels` は残りもすべて含む選択肢です（最大16チャネル、2つの指定は併用不可）。膜/actin/細胞質チャネルをマスク生成に使わせない試験の場合は含めないでください。
- `--z` / `--t` は `1,3-5` などの集合を指定可能。省略すると全平面ですがデフォルトで200平面を超える選択は拒否します。必要に応じて範囲を絞ります。 `--tile` `--columns` `--page-planes` でモンタージュの大きさを調整できます。
- 出力先は新規ディレクトリで、既存の出力を上書きしません。

結果:

```text
review_stack/
  manifest.json
  montage_001.png
  montage_002.png
  planes/
    t0001_z0001/
      DNA.png
      marker.png
      C3.png
    t0001_z0002/
      ...
```

各平面 PNG は原寸 X/Y、原点 (0,0)、回転なし、空間補間なし。8-bit グレースケールはそのまま、16-bit 等は同じチャネルの選択 Z/T 全体で共通の表示変換（1/99.7 パーセンタイル、標本点は決定的）を適用します。変換の範囲、例外、元ファイル・生成 PNG の SHA256 を manifest に記録します。この PNG は表示・推論用で、定量には元画像を使います。

物理スケールは次元の対応する OME XML の明示的 PhysicalSize と単位、または物理単位を明示した ImageJ メタデータの対応する校正値だけを記録します。値がない場合は未知のままです。機器の校正自体を検証する機能ではありません。Agy が論文や外部検索で倍率/µm per pixel を推測して補完しないようにしてください。

## 3. Agy にレビュー・選択を依頼

例:

> review_stack/manifest.json と montage_*.png を読み、対象チャネルの意味を確認。全 Z/T を見渡して、核密度が高い平面・重なりがある平面・分裂中・境界が曖昧な領域を選んでください。まず画像生成器は呼ばず、plane_id と理由、参照チャネル C と必要なら原寸 X/Y の矩形候補を列挙してください。モンタージュ座標をそのまま ROI 座標に使わず、選んだ plane_id の原寸 PNG を確認してください。スケール情報がなければ未知のまま扱い、画像と相対的な形状・配置から判断してください。

モンタージュは縮小表示であり、manifest 内の `channel_thumbnails` は参照位置に過ぎません。輪郭生成にモンタージュを渡して複数平面を一度に描かせると各タイルの変形・座標ずれ・別平面間の混同が起こり得ます。まずは選択した平面で独立に、必要なチャネルのみを渡します。入力チャネルの追加は人が明示します。

生成に使う平面は例として次の2ファイル（試用版の通常フローへ）:

```text
review_stack/planes/t0001_z0003/DNA.png
review_stack/planes/t0001_z0003/marker.png
```

C3 等の追加チャネルはモンタージュ確認用です。マスクを描かせる画像に含めるかは別途明示します。XY は切り出し前の原寸で判断し、切り出した場合は試用版の座標変換・パッチマージ機能を利用します。

## 4. Fiji に戻す

- 生成物は候補ラベル／ROI のみ。選択した元平面と正しく対応していることを manifest の `plane_id`, `z`, `t`, `files.*.c`、X/Y サイズで照合してから開きます。
- 平面の整数ラベル TIFF や ROI ZIP は、まず同じ X/Y の 2D 原画像平面上で開き、形状・穴・画像端・隣接関係を目視確認します。既存 ROI Manager の未保存 ROI を壊さないよう別ウィンドウまたは別セッションで作業します。
- 5D hyperstack の ROI Manager に入れる場合は、元の T/Z を明示的に設定し、C の扱い（特定チャネルのみか全チャネル表示か）を作業者が決めます。単一平面での候補変換が成功しただけでは、Fiji が自動で正しい T/Z に割り当てる保証はありません。
- 異なる Z/T の同じラベル番号は同じ細胞を意味しません。3D/linking/tracking は別の検証を要します。承認済み ROI と候補を分け、元の蛍光強度・物理スケールは元スタックで測定してください。

## 現在の検証範囲

ローカルの合成 XYZCT NPY、普通の単一平面 TIFF、軸・画素対応、全チャネルの選択、モンタージュ分割、欠損軸、非有限値の拒否、上書き防止、OME メタデータの寸法照合をテスト。合成 OME-TIFF (TZCYX) と明示校正値を tifffile 2026.12.12 で検証済み。ImageJ Java による ROI ZIP の C/Z/T 保存・読み戻しも検証済み。実機 Fiji GUI と Fiji Macro Bridge での全操作は未実行。
