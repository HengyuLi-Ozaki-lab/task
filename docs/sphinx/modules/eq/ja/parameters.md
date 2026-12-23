# サポートされている入力パラメータ

`eq/eq_param_registry.f90` には全 95 件 (83 数値スカラー, 5 配列ファミリ,
7 文字列) が登録されています. 名前は Fortran の `/EQ/` ネームリストと
一致しています. 既定値は `eq/eqinit.f90::EQINIT` で設定されます.

## 必須・推奨パラメータ

ほとんどのパラメータは既定値があるため最小構成では何も指定しなくても
`run(mode=0)` (Grad-Shafranov 求解) できます. `run()` (`mode=1`) には
`MODELG` でファイル形式を指定する必要があり, 既定の 2 では失敗します. ただし **特定の条件で必須** になるものと, **物理的に
意味のある結果を得るには上書きすべき** ものがあります.

### 必須 (条件付き)

| 条件 | 必須パラメータ | 理由 |
|---|---|---|
| `MODELG ∈ {3, 5, 8, 9, 25}` | **`KNAMEQ`** (文字列) | 平衡データファイル名. 空かファイルが無いと `validate()` が `FILE_MISSING` 診断を返し, `run()` はそのファイル名を示して失敗する. `MODELG = 8` は `KNAMEQ2` も読む. 代わりに固定ファイル `eqdb.dat` を読む `MODELG = 15` は `run()` が拒否する (読み込みルーチンが `equ_set_psi` に 3 つの配列のうち 1 つしか渡さず, 正しい形式のファイルの読み込みはプロセスを終わらせていた). `validate()` は `MODELG` の `OUT_OF_RANGE` として報告する |

```python
eq.set_param("MODELG", 3)
eq.set_param_str("KNAMEQ", "eqdata.ITER01")
```

`MODELG=2` (トロイダル形状, 既定. `run(mode=0)` で解く) なら `KNAMEQ` 不要なので
**厳密な意味で必須なパラメータはありません**.

### 強く推奨 (既定値が generic すぎる)

既定値はジェネリック小型トカマクを想定したダミーなので, 解析対象の装置
が決まっているなら以下は明示的に上書きすべきです.

| 名前 | 既定値 | 推奨上書き例 (ITER 想定) |
|---|---|---|
| `RR`     | 3.0 m  | 6.2 m |
| `RA`     | 1.0 m  | 2.0 m |
| `BB`     | 3.0 T  | 5.3 T |
| `RIP`    | 3.0 MA | 15.0 MA |
| `RKAP`   | 1.0    | 1.7 |
| `RDLT`   | 0.0    | 0.5 |

### グリッド寸法 (通常は既定で十分)

| 名前 | 既定値 | 上限 |
|---|---|---|
| `NSGMAX` (Grad-Shafranov 半径) | 32 | コンパイル時最大値 |
| `NRGMAX` (R-Z 横メッシュ) | 33 | 同上 |
| `NPSMAX` (磁束面サンプル) | 21 | 同上 |
| `NRMAX` (磁束座標半径) | 50 | 同上 |
| `NTHMAX` (ポロイダル) | 64 | 同上 |

`validate()` でコンパイル時最大値超過は `OUT_OF_RANGE` 診断として
事前検出できます.

### 推奨ワークフロー

```python
from eqlib import Eq, EqDiagCode

with Eq() as eq:
    # 1. 必ず指定するもの
    eq.set_params(RR=6.2, RA=2.0, BB=5.3, RIP=15.0,
                  RKAP=1.7, RDLT=0.5)

    # 2. MODELG=3 にするなら KNAMEQ 必須
    eq.set_param("MODELG", 3)
    eq.set_param_str("KNAMEQ", "eqdata.ITER01")

    # 3. 設定後, run の前に validate
    diags = eq.validate()
    for d in diags:
        print(f"[{EqDiagCode(d.code).name}] {d.param}: {d.message}")
    if diags:
        raise SystemExit("fix the diagnostics before running")

    eq.run()  # mode=1
    state = eq.get_state()
```

---

## 1. 幾何・装置 (Geometry / device)

プラズマの空間形状と磁場強度. `RR`, `RA`, `BB`, `RIP` の 4 つが最も
重要です.

| 名前 | 型 | 既定値 | 単位 | 意味 |
|---|---|---|---|---|
| `RR`    | double | 3.0 | m | プラズマ大半径 |
| `RA`    | double | 1.0 | m | プラズマ小半径 |
| `RB`    | double | 1.2 | m | 壁の小半径 |
| `RKAP`  | double | 1.0 | — | elongation (楕円率) |
| `RDLT`  | double | 0.0 | — | triangularity |
| `BB`    | double | 3.0 | T | 中心トロイダル磁場 |
| `RIP`   | double | 3.0 | MA | プラズマ電流 |
| `FRBIN` | double | 1.0 | — | $(R_{B,\text{in}} - R_A) / (R_{B,\text{out}} - R_A)$ |

## 2. 安全係数 (Safety factor)

| 名前 | 型 | 既定値 | 意味 |
|---|---|---|---|
| `Q0`     | double | 1.0 | 中心 $q$ |
| `QA`     | double | 3.0 | 表面 $q$ |
| `QMIN`   | double | 1.5 | 反転シア時の最小 $q$ |
| `RHOMIN` | double | 0.0 | 最小 $q$ の位置 (規格化半径; 通常シアなら 0) |
| `RHOEDG` | double | 1.0 | 端での平滑化開始位置 (1 で平滑化なし) |

## 3. 圧力プロファイル (Pressure profile)

$$p(\psi) = P_{P0}(1-\psi^{P_{R0}})^{P_{PROFP0}} + P_{P1}(1-\psi^{P_{R1}})^{P_{PROFP1}} + P_{P2}\,(\text{ITB 内部のみ})$$

| 名前 | 型 | 既定値 | 単位 | 意味 |
|---|---|---|---|---|
| `PP0`     | double | 0.001 | MPa | 主成分の圧力振幅 |
| `PP1`     | double | 0.0   | MPa | 副成分 |
| `PP2`     | double | 0.0   | MPa | ITB 内部の追加成分 |
| `PROFP0`  | double | 1.5   | — | 主成分の指数 |
| `PROFP1`  | double | 1.5   | — | 副成分の指数 |
| `PROFP2`  | double | 2.0   | — | ITB 成分の指数 |

## 4. 電流プロファイル (Current profile)

| 名前 | 型 | 既定値 | 意味 |
|---|---|---|---|
| `PJ0`     | double | 1.0 | 中心電流密度 (主成分) |
| `PJ1`     | double | 0.0 | 副成分 |
| `PJ2`     | double | 0.0 | ITB 成分 |
| `PROFJ0`  | double | 1.5 | 主成分の指数 |
| `PROFJ1`  | double | 1.5 | 副成分の指数 |
| `PROFJ2`  | double | 1.5 | ITB 成分の指数 |

## 5. $F(\psi)$ 関数 (toroidal flux function)

$$F(\psi) = B_T R + \mathrm{FF}_0 (1-\psi^{P_{R0}})^{P_{F0}} + \cdots$$

| 名前 | 型 | 既定値 | 意味 |
|---|---|---|---|
| `FF0`     | double | 1.0 | 主成分振幅 |
| `FF1`     | double | 0.0 | 副成分 |
| `FF2`     | double | 0.0 | ITB 成分 |
| `PROFF0`  | double | 1.5 | 主成分の指数 |
| `PROFF1`  | double | 1.5 | 副成分の指数 |
| `PROFF2`  | double | 1.5 | ITB 成分の指数 |

## 6. 温度・密度プロファイル (Temperature / density)

| 名前 | 型 | 既定値 | 単位 | 意味 |
|---|---|---|---|---|
| `PT0`      | double | 1.0  | keV | 中心温度 |
| `PT1`      | double | 0.0  | keV | 副成分 |
| `PT2`      | double | 0.0  | keV | ITB 成分 |
| `PTSEQ`    | double | 0.05 | keV | 端温度 |
| `PROFTP0`  | double | 1.5  | — | 主成分指数 |
| `PROFTP1`  | double | 1.5  | — | 副成分指数 |
| `PROFTP2`  | double | 2.0  | — | ITB 成分指数 |
| `PN0EQ`    | double | 1.0×10²⁰ | m⁻³ | 中心数密度 (定数) |

## 7. トロイダル回転 (Velocity profile)

| 名前 | 型 | 既定値 | 単位 | 意味 |
|---|---|---|---|---|
| `PV0`     | double | 0.0 | m/s | 主成分 |
| `PV1`     | double | 0.0 | m/s | 副成分 |
| `PV2`     | double | 0.0 | m/s | ITB 成分 |
| `PROFV0`  | double | 1.5 | — | 主成分指数 |
| `PROFV1`  | double | 1.5 | — | 副成分指数 |
| `PROFV2`  | double | 2.0 | — | ITB 成分指数 |

## 8. 半径プロファイル形状 (Radial profile shape)

| 名前 | 型 | 既定値 | 意味 |
|---|---|---|---|
| `PROFR0` | double | 1.0 | 主成分の半径ベース指数 |
| `PROFR1` | double | 2.0 | 副成分の半径ベース指数 |
| `PROFR2` | double | 2.0 | ITB 成分の半径ベース指数 |

## 9. メッシュ寸法 (Grid dimensions)

`NTVMAX` と `NPFCMAX` を除く 10 個は `validate()` でコンパイル時最大値超過がチェックされます.
平衡計算に小さすぎる値は, ファイルを読むだけの実行でも設定時に拒否されます (`set_param`, `XX eq_param_set:` の 1 行): `NSGMAX`, `NPSMAX`, `NRVMAX` は
2 未満, `NTGMAX`, `NRGMAX`, `NZGMAX` は 3 未満, `NTVMAX`, `NRMAX` は 4 未満, `NTHMAX` は 1 未満, `NSUMAX` は 0 未満.
これより小さいと配列の範囲外参照でプロセスが終了するか, 実行が失敗するか, NaN を返していました (task-web-client #230).
下限の値で必ず解けるわけではありません: 既定値での `run(0)` には `NRMAX` 5, `NTHMAX` 3 が必要です.

| 名前 | 型 | 既定値 | 用途 |
|---|---|---|---|
| `NSGMAX` | int | 32  | Grad-Shafranov 半径方向メッシュ |
| `NTGMAX` | int | 32  | Grad-Shafranov ポロイダルメッシュ |
| `NUGMAX` | int | 32  | 磁束面平均量の半径メッシュ |
| `NRGMAX` | int | 33  | R-Z 平面の R 方向 |
| `NZGMAX` | int | 33  | R-Z 平面の Z 方向 |
| `NPSMAX` | int | 21  | 磁束面サンプル数 |
| `NRMAX`  | int | 50  | 磁束座標の半径メッシュ |
| `NTHMAX` | int | 64  | 磁束座標のポロイダルメッシュ |
| `NSUMAX` | int | 65  | 境界点数 |
| `NRVMAX` | int | 50  | 面平均の半径メッシュ |
| `NTVMAX` | int | 400 | 面平均のポロイダルメッシュ |
| `NPFCMAX` | int | 0  | PF コイル数 |

## 10. 反復・収束 (Iteration / convergence)

| 名前 | 型 | 既定値 | 意味 |
|---|---|---|---|
| `EPSEQ`  | double | 1×10⁻⁶ | 平衡反復の収束判定 |
| `NLPMAX` | int    | 100    | 平衡反復の最大数 |
| `EPSNW`  | double | 1×10⁻² | Newton 法の収束判定 |
| `DELNW`  | double | 1×10⁻² | Newton 法での微分の刻み幅 |
| `NLPNW`  | int    | 20     | Newton 法の最大反復数 |

平衡反復をどこから始めるかは, 11 節のスイッチ `MDLEQW` で決まります.

## 11. 動作モード (Mode switches)

`MODELG` (幾何モデル) が最も重要です.

| 名前 | 型 | 既定値 | 意味 |
|---|---|---|---|
| `MODELG` | int switch | 2 | 幾何モデル選択 |
| `MODELN` | int switch | 0 | プラズマプロファイル供給源 |
| `MODELQ` | int switch | 0 | $q$ プロファイル制御 (`MODELG=0,1,2` 用) |
| `MDLEQF` | int switch | 0 | 与えるプロファイルの種類 |
| `MDLEQA` | int switch | 0 | $\rho$ の取り方 |
| `MDLEQC` | int switch | 0 | ポロイダル座標の選択 |
| `MDLEQX` | int switch | 0 | 自由境界計算の方式. これを読むのはビルドされない自由境界ソルバ `eqcalx.f` だけなので, 何も変えない |
| `MDLEQV` | int switch | 3 | 真空領域での $\psi$ 外挿次数 |
| `MDLEQW` | int switch | 0 | 求解 (`run(mode=0)`) の反復の出発点: 0 はコールドスタート, 1 は同じライフサイクルで最後に収束した解 (下の表). `set_param` はまず小数部を切り捨て (0.5 は 0, 1.5 は 1), 整数部が 0 でも 1 でもない値を拒否します |
| `NPRINT` | int switch | 0 | 出力詳細度 |
| `IDEBUG` | int switch | 0 | デバッグ出力フラグ |
| `MODEFR` | int switch | 0 | `FROPEN` の読み込みモード. 受け付けるのは `KNAMEQ` のファイルを読む 0 だけ: unit 5 (標準入力) からファイル名を尋ねる 1 も, その他の値も `set_param` が拒否する |
| `MODEFW` | int switch | 0 | `FWOPEN` の書き込みモード: 0 は既存ファイルを上書き, 3 は既存ファイルを拒否. 1, 2, 4〜7 は unit 5 を読むことがあり, `eq_save` は 0 と 3 のみ受け付ける |

`MODELG` の許容値:

| 値 | 挙動 |
|---|---|
| 0 | Slab geometry (平板近似) |
| 1 | Cylindrical geometry (円柱近似) |
| 2 (既定) | Toroidal geometry (`run(mode=0)` で解く) |
| 3 | TASK/EQ 形式のファイル, `run(mode=1)` で読み込む (`KNAMEQ` 必要) |
| 4 | VMEC 出力経路 (`run(mode=1)` では読み込まない) |
| 5 | G-EQDSK 形式のファイル, `run(mode=1)` で読み込む (`KNAMEQ` 必要) |
| 6 | Boozer 座標出力 (`run(mode=1)` では読み込まない) |
| 8 | QST/JAEA 形式の 2 ファイル, `run(mode=1)` で読み込む (`KNAMEQ` と `KNAMEQ2` 必要) |
| 9 | TASK/EQ 形式のファイル, 3 と同じ読み込みルーチン (`EQRTSK`) で読む (`KNAMEQ` 必要) |
| 15 | 固定ファイル `eqdb.dat` (`KNAMEQ` ではない). 読み込みルーチンがファイルを読み込めないため `run(mode=1)` は拒否する |
| 25 | G-EQDSK 形式のファイル, 5 と同じ読み込みルーチン (`EQDSKR`) で読む (`KNAMEQ` 必要) |

`MDLEQF` の許容値:

| 値 | 与えるプロファイル |
|---|---|
| 0 (既定) | $P, J_\text{tor}, T, V_\varphi$ + $I_p$ (解析) |
| 1 | $P, F$ + $I_p$ (解析) |
| 2 | $P, J_\parallel$ + $I_p$ (解析) |
| 3 | $P, J_\parallel$ (解析) |
| 4 | $P, q$ (解析) |
| 5–9 | スプライン版 (上記 0–4 と同じ組合せ) |

`MDLEQW` の取りうる値 (`run(mode=0)` の反復, および TR が `MODELG = 9` で要求する各求解の反復の出発点):

| 値 | 反復の出発点 |
|---|---|
| 0 (既定) | コールドスタート: 磁気軸を `RR` に置いた放物型の $\psi$ (`EQPSIN`. `Q0*QA` が正でないときは `EQPSIR`). 求解の間で何も保持せず, 各求解はそれ以前に何を解いたかによらずビット単位で同じです. |
| 1 | 直前の求解の $\psi$, 磁気軸, 磁束. ただしその求解がこの `init` ... `finalize` のライフサイクル内で `MDLEQW = 1` のもとに収束し, `NSGMAX`, `NTGMAX`, `NRGMAX`, `NZGMAX`, `RR`, `RA`, `RB`, `RKAP`, `RDLT` が同じ場合に限ります. それ以外はコールドスタートです. |

1 のとき:

- **保持するもの** は, 収束した直前の求解です. `init` と `finalize`, `set_param` で `MDLEQW` を 0 にする設定, `MDLEQW` が 1 以外の求解,
  収束せずに終わった求解は, 保持した解を捨てます. 上の 9 個の入力は, メッシュ, 境界, $\psi$ の R-Z テーブルを作る入力です.
  そのどれかを変えると次の求解はビット単位でコールドスタートの求解になり, 以後はその解が保持されます. ほかの入力
  (プロファイル, `BB`, `RIP`, `MDLEQF`, `EPSEQ`, 出力のメッシュ) を変えてもウォームスタートのままです.
- **ウォームスタートが収束せずに終わったとき** (0 以外の終了状態すべて. 反復回数の上限到達を含む) は, コールドスタートから
  解き直します. EQ は ` EQCALC: the warm start failed (IERR=n): solving again from the cold start` と出力し,
  呼び出し側が受け取る結果, 終了状態, メッセージはコールドスタートの求解のものです. したがって `MDLEQW = 1` の求解の反復は,
  収束したウォームスタートの反復か, コールドスタートの求解の反復そのものかのどちらかです. これは反復だけの話です.
  ウォームスタートの求解が収束したあと, 後処理 (`EQCALQ`, 磁気面の追跡) が失敗した場合は解き直さず, その解は保持された
  ままです. ウォームスタートからは失敗し, コールドスタートからは成功する例は見つかっていません. 上の 9 個以外の入力を変える
  50 通りの変更では, コールドスタートの求解が成功した 46 通りはウォームスタートからも成功し, 4 通りはどちらからも失敗しました.
- **結果** は, 反復の許容誤差の範囲でコールドスタートの解と一致しますが, ビット単位では一致しません. また, その範囲で
  ライフサイクル内のそれ以前の求解に依存します. 実測 (macOS arm64, gfortran, `EPSEQ` 1e-6. 各配列をその最大値で規格化):
  同じ入力の 2 回目の求解と 1 回目の差は, `MDLEQF` 0 かつ `MDLEQA` 0 (3 ケース) で 6e-7 から 1.2e-6, `MDLEQF` 1 から 4
  または `MDLEQA` 1 の 11 ケースで 1e-7 から 5.0e-6. プロファイル入力を変えたあとの求解と, 同じ入力のコールドスタートの
  求解との差は, 12 組のプロファイルの間の 132 通りの変更で中央値 1.7e-6, 最大 1.7e-5 でした. `EPSEQ` を小さくすると差は
  小さくなります. 1e-8 では, このような比較 6 通りの差は 4e-9 から 3e-8 でした (1e-6 では 5e-7 から 2.5e-6).
- **反復回数**: 同じ入力の 2 回目の求解は, `MDLEQA` が 0 のとき `MDLEQF` 0 と 1 では 1 回です (コールドスタートは 9 から
  18 回). `MDLEQA` 1 (`MDLEQF` 0 で 10 回. コールドスタートは 13 回) と, 平行電流または q プロファイルを与える `MDLEQF` 2,
  3, 4 では, すぐには収束しません. $\psi$ は保持しますが, 体積メッシュ上の配列は保持しません. そのような 10 ケースでは 9 から
  34 回 (コールドスタートは 13 から 45 回) で, 8 ケースではコールドスタートより少なく, 2 ケースでは多くなりました. どちらも
  `MDLEQF` 4 です (`Q0` 2, `QA` 8, `PP0` 0.05 で 15 回に対し 19 回. ITER サイズの整形したケースで 13 回に対し 16 回).
  上の 132 通りでは平均でウォーム 16.5 回, コールド 18.4 回で, うち 17 通りではウォームのほうが多くなりました
  (最大で 6 回多い).
- **ウォームスタートの求解が `NLPMAX` より多くの反復を必要とし**, コールドスタートの求解は必要としないとき, その入力の求解は
  毎回ウォームスタートで試み, 反復回数の上限に達し (EQ は `XX EQLOOP: NLOOP exceeds NLPMAX` に続けて上の行を出力します),
  コールドスタートから解き直し, そのコールドスタートの解を保持します. そのため同じ入力の次の求解も同じことを繰り返します.
  上の 2 ケースの 1 つ目での実測: `NLPMAX` 15 では, 2 回目以降の各求解は, 15 回を使い切るウォームスタートの試行と,
  15 回のコールドスタートの求解になります. `NLPMAX` 19 では 19 回のウォームスタートの求解です. 結果はコールドスタートの
  求解のもので, 各求解に両方の試行の計算がかかります. `NLPMAX` を大きくするか, `MDLEQW` を 0 にすれば起こりません.
  下の 5 つの長時間の `MODELG = 9` の計算では起こりませんでした (失敗したウォームスタートはありません).
- **失敗したウォームスタート**: 上の 132 通りにはありません. 極端なプロファイルへの 75 通りの変更 (保持した 5 つの解それぞれから
  15 通り) では, 29 回のウォームスタートが収束せずに終わりました (19 回は反復回数の上限, 10 回は反復のエラー). そのあとの
  コールドスタートの求解は, 27 回は同じく失敗し, 2 回は成功しました.
- `NPRINT` が 1 以上のとき, ウォームスタートは ` EQCALC: warm start from the last converged solve (MDLEQW=1)` と出力します.
- `set_param` は, ほかの整数名と同じくまず小数部を切り捨てます. 0.5 は 0 で, 0 と同じく保持した解を捨てます. 1.5 は 1 です.
  整数部が 0 でも 1 でもない値 (2, -1, 2.5, 有限でない値) は拒否され, スイッチは元のままです. スタンドアロンのプログラムの
  `/EQ/` ネームリストはスイッチを検査しません. そこでは 1 がウォームスタート, ほかの値はすべてコールドスタートです.
  保持した解を捨てるのは, 読み込みではなく, その値でのメニューの `R` コマンドの次の求解です. そのような求解をはさまずに 0 にして
  1 に戻すと, 保持した解は残ります. メニューの `C` コマンドは `EQLOOP` だけで反復を続けます. ウォームスタートもせず,
  解を保持も破棄もしません.

このスイッチは TR の `MODELG = 9` のために作られました. TR は `NTEQIT` ステップごとに, 時間発展したプロファイルから平衡を
解き直します (TR での名前は `eq:MDLEQW`). ITER 設計点の検討のケースでの実測 (2000 s, 時間刻み 0.1 s, 49 ステップごとに
平衡を計算): 強く整形したケース ($\kappa$ 1.85, $\delta$ 0.48) は, コールドスタートの求解から
`XX EQMAGS: NOT ENOUGH N` を 943 行出力し, 199 回の求解のあと 960 s で失敗しました. `MDLEQW = 1` の計算はその行を
1 行も出さずに 2000 s まで到達しました. ウォームスタートは 411 回で失敗はなく, 1 回の求解の反復は平均 17.7 回でした
(コールドスタートの計算は 25.4 回). 基準ケース ($\kappa$ 1.70, $\delta$ 0.33) では, 2 つの計算の差は履歴 4001 行にわたって
Q, T_e(0), T_i(0), W, q(0), l_i で最大 6.6e-6, ループ電圧で 1.2e-3 です. 1 回の求解の反復は平均でウォーム 16.5 回,
コールド 23.7 回で, 411 回の求解のうち 302 回はコールドスタートの計算の同じ求解より少なく, 56 回は多くなりました
(最大で 5 回多い). このような 5 つの計算の約 2050 回のウォームスタートに失敗はありません. 各計算の数値は
`CHANGELOG.md` にあります. これらの計算は長すぎるため, テストでは繰り返しません.

## 12. 計算領域・リミタ (Computation domain)

| 名前 | 型 | 既定値 | 単位 | 意味 |
|---|---|---|---|---|
| `RGMIN` | double | 1.5  | m | 計算領域の最小 R |
| `RGMAX` | double | 4.5  | m | 計算領域の最大 R |
| `ZGMIN` | double | -2.0 | m | 計算領域の最小 Z |
| `ZGMAX` | double | 2.0  | m | 計算領域の最大 Z |
| `ZLIMP` | double | 2.5  | m | 上側 X 点の Z |
| `ZLIMM` | double | -2.5 | m | 下側 X 点の Z |

## 13. ψ 境界 (`PSIB` — **0-origin**)

ポロイダル磁束 ψ の境界における **多重極展開係数**. 0-origin 配列です.

| 名前 | 型 | 既定値 | 意味 |
|---|---|---|---|
| `PSIB[0]` | double | 2.0 | 0 次 (定数項) |
| `PSIB[1]` | double | 0.5 | 1 次 |
| `PSIB[2]` | double | 0.0 | 2 次 |
| `PSIB[3]` | double | 0.0 | 3 次 |
| `PSIB[4]` | double | 0.0 | 4 次 |
| `PSIB[5]` | double | 0.0 | 5 次 |

```{warning}
他の 1-D 配列 (`RIPFC`, `RPFC`, `ZPFC`, `WPFC`) は 1-origin です. `PSIB`
だけが Fortran 宣言 `PSIB(0:5)` の理由は, $\psi=0$ (磁気軸) から数えるのが
物理的に自然だから ({doc}`faq` Q1 参照).
```

## 14. PF コイル (`RIPFC`, `RPFC`, `ZPFC`, `WPFC` — 1-origin)

| 名前 | 型 | 既定値 | 単位 | 意味 |
|---|---|---|---|---|
| `RIPFC[i]` | double[NPFCM] | 0.0   | MA | i 番目のコイル電流 |
| `RPFC[i]`  | double[NPFCM] | 3.0   | m  | i 番目のコイル R 位置 |
| `ZPFC[i]`  | double[NPFCM] | -1.75 | m  | i 番目のコイル Z 位置 |
| `WPFC[i]`  | double[NPFCM] | 0.75  | m  | i 番目のコイル幅 |

`NPFCMAX` (既定 0) でアクティブなコイル数を制御します.

## 15. 文字列 (Strings — `set_param_str` 専用)

| 名前 | 型 | 既定値 | 意味 |
|---|---|---|---|
| `KNAMEQ`  | CHARACTER(80) | `'eqdata'`  | 平衡データファイル (`MODELG=3,5,8,9,25` で必須) |
| `KNAMEQ2` | CHARACTER(80) | `'eqdata2'` | 追加平衡データ (`MODELG=8` で必須) |
| `KNAMWR`  | CHARACTER(80) | `'wrdata'`  | レイトレースデータ |
| `KNAMWM`  | CHARACTER(80) | `'wmdata'`  | フルウェーブデータ |
| `KNAMFP`  | CHARACTER(80) | `'fpdata'`  | Fokker-Planck データ |
| `KNAMFO`  | CHARACTER(80) | `'fodata'`  | ファイル出力 |
| `KNAMPF`  | CHARACTER(80) | `'pfdata'`  | プロファイルデータ |

文字列パラメータは **`set_param` には渡せません**. `set_param_str` を
使ってください ({doc}`parameter-setting` 方法 C 参照).
