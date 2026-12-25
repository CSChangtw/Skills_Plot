# Skills_Plot

<img src="assets/plot_skill_icon.png" width="160" alt="Plot Skill 圖標">

數據分析2D、3D繪圖技能

**工程數據分析繪圖技能**（`plot-data-analysis-figures`）v1.5.0：把 CSV、Excel 或貼上的數值畫成論文、報告等級的統計圖，可用於 Claude 與 Gemini，也可在本機以 Python 執行。

![圖型總覽](examples/images/chart_gallery.png)

網站首頁：<https://cschangtw.github.io/Skills_Plot/>

## 下載與安裝

| 平台 | 檔案 | 安裝方式 |
|---|---|---|
| Claude | [plot-data-analysis-figures.zip](dist/plot-data-analysis-figures.zip) | Plugins → Add → Upload plugin；舊版介面為 Customize → Skills → + → Upload a skill |
| Gemini | [plot-data-analysis-figures.zip](dist/plot-data-analysis-figures.zip) | 限個人 Google 帳號；Settings → Skills → Upload，再回清單確認已出現；檔名不可更改 |
| 安裝操作手冊 | [install_manual.html](https://cschangtw.github.io/Skills_Plot/dist/install_manual.html) | 線上閱讀；也可由 `dist/` 下載 |

## 功能

- 34 種圖型：比較、分布、趨勢、迴歸、熱圖、柏拉圖（縱式柱狀、橫式長條）、三角圖、反應曲面、三維機率分布等
- 依目的與樣本數推薦圖型
- 多子圖組圖，同一類別全圖同色
- 期刊欄寬與字級設定：Nature、Science、Cell、Elsevier（Science、Cell 為二手數值，投稿前須核對官網）
- 成圖檢核：字級、文字重疊、色覺可辨性、縱軸截斷、缺字
- 輸出 PDF、SVG、PNG、檢核報告與可重畫的規格檔

## 本機使用

需要 Python 3.10 以上。

```
pip install numpy pandas matplotlib scipy openpyxl pillow
python plot-data-analysis-figures/scripts/dataplot.py types
python plot-data-analysis-figures/scripts/dataplot.py plot examples/data/defects.csv --type pareto --x 缺失項目 --y 件數 --horizontal -o pareto
python plot-data-analysis-figures/scripts/dataplot.py compose examples/pareto.json -o fig1
```

## 範例

| 規格檔 | 成品 |
|---|---|
| [nature_multipanel.json](examples/nature_multipanel.json) | [Nature 雙欄組圖](examples/images/nature_multipanel.png) |
| [ternary_3d.json](examples/ternary_3d.json) | [三角圖、等高線、曲面、瀑布圖](examples/images/ternary_3d.png) |
| [statistical_3d.json](examples/statistical_3d.json) | [機率分布、直方圖、聯合機率密度](examples/images/statistical_3d.png) |
| [pareto.json](examples/pareto.json) | [柏拉圖](examples/images/pareto.png) |

`examples/data/` 全部為模擬資料，非試驗結果。

## 資料夾

| 路徑 | 內容 |
|---|---|
| `index.html` | 網站首頁 |
| `assets/` | 圖標 |
| `plot-data-analysis-figures/` | 技能原始檔 |
| `dist/` | 安裝檔與說明書 |
| `examples/` | 規格檔、模擬資料、成品圖 |
| `tests/` | 數值與檢核測試：`python tests/test_dataplot.py` |

## 授權

[MIT License](LICENSE)，Copyright (c) 2026 CSChangtw。可自由使用、修改與散布，須保留著作權與授權聲明。此授權不及於下述參考來源工具。

## 來源與限制

- 程式與說明文字為重新撰寫。參考來源、授權與規則裁定見 [sources_license.md](plot-data-analysis-figures/references/sources_license.md)；`journal` 配色色碼取自 [Academic Figure Skill](https://github.com/TingxiYu/academic-figure-skill)（Apache-2.0）。
- 檢核通過只代表符合所列數值，不代表期刊必定接受；統計方法是否適用由使用者判斷。
- Claude、Gemini 的實機上傳尚未驗證。
