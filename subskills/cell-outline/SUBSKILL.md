# 細胞を囲う（最初の仮カード）
細胞全体の輪郭下書きが目的の時だけ選ぶ。核・特定の染色領域・任意の構造を求める依頼には使わない。細胞全体という対象と、出力が断面・投影XY・XYZボリュームかという指定は別。
- 細胞全体の外周を描く。観察できる細胞境界を利用し、不完全な境界は形態や空間的な文脈から未染色・弱染色領域も含めて妥当な外周を推定する。染色領域の縁を細胞全体の境界とみなさない。推定輪郭は計測値ではなく、人が確認する下書き。
- 核が見え、核周囲の未染色細胞質を推定する具体的な手掛かりが適用できる場合は、任意の候補 `unstained-cytoplasm` を追加できる。このcueなしでも細胞全体の外周を推定する。別の対象や実験で黙って流用しない。
- 多核・密集・Z重なり・弱信号では1核1細胞を強制しない。修正時は位置、何が違うか、根拠、反例をノートへ。モデルによる推量を人の承認として記録しない。
- 現行の実行文面は [0.1.1.json](0.1.1.json)。旧版 [0.1.0.json](0.1.0.json) は再現用に保存。根拠と限界は [evidence.md](evidence.md)。新版の生成精度は未検証。

F-actinと核染色を使う場合だけ [アクチンの文献メモと仮説](actin-prior.md) を参照。自動適用されるcueではない。過去の採点を比較に使う時は [BBBC018のReference変換上の注意](bbbc018-scoring-note.md) も確認。

HT-29固有の形態・染色が該当する場合のみ [文献メモ](pilot-ht29.md) を参照。文献上の事実と輪郭推定を分ける。評価者用の試験結果は描画に使わない。

## 核染色がある場合の判断材料
核染色を確認できる場合（または核信号であるとの根拠が十分ある場合）だけ利用する。染色名や表示色を固定しない。
- 核は細胞内の構造であり、核外周は細胞外周ではない。細胞全体が標的なら、核とその周囲の細胞質を同一インスタンスとして扱い、他の細胞内構造も適用可能な根拠として利用する。
- Gemini は各チャネルが示す構造と標的との包含・位置関係を、画像、実験情報、適用可能な生物学的知識から整理する。染色名が不明でも根拠がある構造の関係は明示し、推定は確定事実と区別する。細胞外空間や隣接細胞との境界も考慮する。暗い領域をそれだけで細胞外と断定しない。
- 核数は分割の手掛かりであり強制条件ではない。無核、多核、分裂中、視野端やZ重なりなどの例外を考慮する。
- 適用する関係だけを短い実験固有の `--note` にまとめ、NBに明示する。例（核染色が確認され、細胞全体が標的の場合）：`The nuclear signal marks an internal cellular structure, not the outer cell boundary. For nucleated cells, include the nucleus and surrounding cytoplasm within the same whole-cell instance. Use the available morphological evidence to infer its outer contour.` 他のチャネルや組織に関する説明は実際の情報に応じて組み立てる。
- 基礎知識の出典：NHGRI [Nucleus](https://www.genome.gov/genetics-glossary/Nucleus)、[Cytoplasm](https://www.genome.gov/genetics-glossary/Cytoplasm)、[Cell Membrane](https://www.genome.gov/genetics-glossary/Cell-Membrane-Plasma-Membrane)。包含関係を明示することによる輪郭推定の改善は予備的な仮説であり、実際の輪郭精度を保証しない。
