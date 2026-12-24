# 三維統計分布圖

本檔方法為本技能延伸，採通用統計方法，非六項來源工具之原文。

## 一、選圖

| 使用者要什麼 | 圖型 | 並列的二維圖 |
|------|------|------|
| 各組分布並排比較 | `dist3d` | `ridge`、`box` |
| 低於規範值或設計值的機率 | `dist3d --fit normal --refs 28` | `hist --refs 28` |
| 只有平均值與標準差，畫理論分布 | `dist3d --error-col 標準差` | — |
| 累積機率曲線 | `dist3d --cumulative` | — |
| 兩變數聯合分布 | `kde3d --floor` | `kde2d` |
| 兩變數次數 | `hist3d`，相對次數加 `--percent` | `density2d` |
| 兩因子迴歸平面與殘差 | `surface --fit linear --stems` | `contour` |
| 各組在三變數空間的範圍 | `scatter3d --group … --ellipsoid` | `pca` |

單一組、單一變數不需要三維，用 `hist` 或 `violin`。

## 二、計算方法

| 項目 | 方法 |
|------|------|
| 分布曲線（預設） | 高斯核密度估計，Scott 帶寬 |
| `--fit normal` | 以樣本平均與樣本標準差（n−1）為參數 |
| `--fit lognormal` | 以 ln 值之平均與標準差為參數；資料須全為正 |
| 門檻機率 | 所選分布之 P(X ≤ 門檻)，標於各組名稱後；報告同列「實際低於門檻比例」 |
| 50／80／95% 線 | 最高密度區：包含該機率的最小範圍 |
| `kde3d`、`kde2d --fit normal` | 二維常態，參數為樣本平均與共變異數 |
| `hist3d` 組數 | Freedman–Diaconis，限 5～10 組；可用 `--bins` 指定 |
| 95% 橢球 | 三維常態，馬氏距離平方 = χ²(0.95, 3) |

## 三、判讀規則

- 縱軸是**密度**，單位為 1/(x 單位)，可能大於 1；機率是曲線下的面積或曲面下的體積。
- 門檻機率與實際比例差很多時，先懷疑分布假設，不直接採用。
- 尾端（<1%）推估對分布假設與樣本數非常敏感，100 筆資料不足以證實 0.1% 的機率。
- 門檻須與該組相符；不同設計強度的組別不共用一個門檻，分開畫。
- 混凝土強度是否合格，依適用規範之驗收規定判定，不以本圖機率取代；同時確認資料是單顆試體還是一組試驗平均值，兩者標準差不同。
- 量測值不能為負而核密度延伸到負值時，程式由 0 起畫並提醒。

## 四、範例

```
dataplot.run('plot production.csv --type dist3d --x 強度等級 --y "28天強度 (MPa)" -o d1')
dataplot.run('plot design.csv --type dist3d --x 方案 --y "平均強度 (MPa)" --error-col 標準差 --refs 28 --xlabel "抗壓強度 (MPa)" -o d2')
dataplot.run('plot production.csv --type kde3d --x "坍度 (mm)" --y "28天強度 (MPa)" --floor -o k1')
dataplot.run('plot production.csv --type kde2d --x "坍度 (mm)" --y "28天強度 (MPa)" -o k2')
dataplot.run('plot production.csv --type hist3d --x "坍度 (mm)" --y "28天強度 (MPa)" --percent -o h1')
```

資料由 `sample` 指令產生，為模擬資料。
