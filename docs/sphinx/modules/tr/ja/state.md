# 出力されるパラメータ・物理量 (`TrState`)

`tr.get_state()` は `TrState` dataclass を返します. これがシミュレーション
結果として取得できる量の全リストです. フィールドは `tr/tr_api.h` の
C 構造体 `tr_state_t` と対応します.

## 次元情報 (dimension fields)

```python
state.nt              # 時刻ステップカウンタ
state.nrmax           # 実働の半径点数 (<= TR_MAX_NRMAX=500)
state.nsmax           # 実働の粒子種数 (<= TR_MAX_NSMAX=8)
```

## スカラー量 (14 個, `state.scalars` 辞書)

プラズマ全体を代表する時空間積分量. 以下 14 個が常に取得できます. `Trlib.get_state().scalars` には名前つきの 40 個の全体量
(`Trlib.scalar_names()`: 他に `PNFT`, `QF`, `PINT`, `POHT`, `PNBT`, `PRFST`, `PEXST`, `PRLT`, `POUT`, `AJOHT`, `AJNBT`, `AJBST`,
`RIP`, `VLOOP`, `WPDOT`, `H98Y2`, `TAUE98`, `AJTTOR`, `WPT` の内訳 `WBULKT` と `WTAILT`, および下の表の損失パワー `PRBT`, `PRCT`, `PRSUMT`, `PLST`, `PCXT`, `PIET`)
が入り, `to_dict()` はこの 14 個のままです. 時間履歴は `Trlib.history()` で読みます
(単精度, 最大 10001 行).

| キー | 単位 | 意味 |
|---|---|---|
| `T`       | s  | シミュレーション時刻 |
| `WPT`     | MJ | 全蓄積プラズマエネルギー: 熱エネルギー `WBULKT` と高速粒子の `WTAILT` の和 (どちらも名前で読めます). `TAUE1`, `TAUE2`, `H98Y2` とベータの圧力はこの和で計算されます. IPB98(y,2) は熱エネルギーの閉じ込め時間の比例則なので, 1 と比べるのは `H98Y2 * WBULKT / WPT` です: 燃焼する ITER の計算では 1.14 に対して 0.99 (task-web-client #362) |
| `AJT`     | MA | 平行電流密度 `AJ` (`<j.B>/B0`) を断面で積分したもの. `AJOHT`, `AJNBT`, `AJRFT`, `AJBST` はその内訳. プラズマ電流と一致するのは `TTRHO` が全ての面で `RR BB` のとき (`MODELG` 2 かつ `MDLUF` 0 など) で, それ以外では差が出ます. 差の大きさと符号は分布で決まります (task-web-client #269 の ITER 規模の計算では 2〜12 % 大きい). プラズマ電流は名前で読む `AJTTOR` です |
| `Q0`      | — | 磁気軸上の安全係数 |
| `BETA0`   | — | 軸上トロイダル $\beta$ |
| `BETAP0`  | — | 軸上ポロイダル $\beta$ |
| `BETAA`   | — | セパラトリクス上のトロイダル $\beta$ |
| `BETAN`   | — | 規格化 $\beta_N$ (Troyon $\beta$: $\beta_A \cdot 100 / (I_p / (aB))$) |
| `TAUE1`   | s | エネルギー閉じ込め時間 ($W_{PT}/P_{\mathrm{IN}}$) |
| `TAUE2`   | s | エネルギー閉じ込め時間 ($W_{PT}/(P_{\mathrm{IN}}-\dot{W})$, 定常補正版) |
| `ZEFF0`   | — | 軸上の実効電荷数 $Z_\text{eff}$ |
| `ALI`     | — | プラズマ内部インダクタンス $\ell_i$ |
| `RQ1`     | m | $q=1$ 面の半径 (存在しない場合は `RA`) |
| `AJRFT`   | MA | 全 RF + 外部駆動電流 (L-7b-i) |

取得例:

```python
state.scalars["T"]       # 現在時刻
state.scalars["WPT"]     # 蓄積エネルギー
state.scalars["BETAN"]   # Troyon β
state.scalars["TAUE1"]   # τ_E
```

### 損失パワー (名前で読む)

出力パワー `POUT` とその内訳, およびエネルギー方程式が受け取る放射損失は名前で読みます
(`state.scalars["PLST"]`, `Trlib.get_scalar("PLST")`, `Trlib.history()` の列). `tr_state_t` のフィールドではありません
(task-web-client #303). `TRGLOB` が計算します (`tr/trrslt_globals.f90`):
`POUT = PLST + PCXT + PIET + PRBT + PRCT + PRLT`. これは `tr_init` (`Trlib()`) と `NSMAX` を変えた
最後の準備のうち遅い方の後に 1 ステップ以上進めてから成り立ちます: それまで (`run(0)` を含む) は
`PLST` が 0 で, `POUT` と他の内訳は前の計算の値のままです. 履歴では `PLST` (したがって `POUT`) の
t = 0 の行は初期分布の流束で, 後の行と大きく違うことがあります (既定の計算で 41 MW, 20 ステップ後は
2.1 MW; `RHOA` 0.9 では負): パワーバランスは後の行から読んでください.

| キー | 単位 | 意味 |
|---|---|---|
| `POUT`   | MW | 全出力パワー: 下の 6 個の和 |
| `PLST`   | MW | 端を通る伝導・対流パワー: 最後の格子点 (`RHOA` < 1 では最後に解く点) を通る 4 粒子種の熱流束 (`PLT`) の和 |
| `PCXT`   | MW | 荷電交換損失. 中性粒子密度に比例し, 中性粒子の方程式を解かない限り (`MDLEQ0` 1, ライブラリのパラメータではない) 中性粒子密度は 0 なので, ライブラリの計算では 0 |
| `PIET`   | MW | 電離損失. 同じ理由でライブラリの計算では 0 |
| `PRBT`   | MW | 制動放射: 電子とイオン種 2, 3, 4 の間のもの. `PZ` によらず電荷を 1, 1, 2 (D, T, He) として計算します (`TRLOSS`, `tr/tradat.f90`) |
| `PRCT`   | MW | サイクロトロン放射 (CYTRAN). `MDLPR` が 1 か 2 のとき以外は 0 |
| `PRLT`   | MW | 不純物の線放射: `MDLIMP` 1〜4 と `PNC` による炭素のもの. 鉄の分は `PNFE` が必要ですが, `PNFE` は 0 でライブラリのパラメータではありません. `MDLIMP` 0 (既定) では 0 |
| `PRSUMT` | MW | 電子のエネルギー方程式が受け取る放射損失: `MDLPR` 0 で `PRLT + PRBT`, `MDLPR` 1 か 2 で `PRLT + PRBT + PRCT`. 実験データを使う計算 (`MDLUF` 1, 2, 3) ではデータの損失. `POUT` の内訳ではありません (`POUT` は `PRLT`, `PRBT`, `PRCT` をそれぞれ数えます). `RHOA` < 1 では, これと上の 3 つは格子全体 (`RHOA` の外側の, 初期分布のままの点を含む) の積分なので, 解いている方程式が受け取る量とは一致しません: `MDLPR` 0 では大きくなり, `MDLPR` 1 か 2 では最外側の点でサイクロトロン項が負になるため, 大きくも小さくもなります (既定の計算で `RHOA` 0.9 のとき 3 % 小さく, 0.7 では大きい) |

## プロファイル量 (radial profiles)

半径方向分布. 2 次元量は `[radius_index][species_index]` の順で C 行優先
(共通アーキテクチャの節参照).

```python
state.RN[nr][ns]      # 密度プロファイル [10^20 m^-3]
state.RT[nr][ns]      # 温度プロファイル [keV]
state.AJ[nr]          # 電流密度プロファイル [MA/m^2]
state.QP[nr]          # 安全係数プロファイル
```

インデックスは 0-origin (Python 流儀). 例えば境界値は
`state.RT[state.nrmax-1][0]` で電子温度の縁での値が取れます.

## 補助メソッド

```python
state.to_dict()       # Phase 0 ベースライン互換の JSON-ready dict
```

完全な属性リストは {doc}`api-reference` の `TrState` autodoc を参照.
