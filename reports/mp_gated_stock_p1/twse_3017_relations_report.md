# MP-Gated Stock Phase 1 關係引擎報告（3017 奇鋐）

- **截止日期（PIT Cutoff）**：`2026-12-28`（資料最新日 `2026-12-28`）
- **樣本池大小**：`30` 檔代表性台股（排除標的後共 `29` 檔 peers）
- **市場代理 ETF**：`0050`（用於 OLS 殘差化，非含息加權指數）
- **主觀察視窗**：`60d`（同步計算 `[20, 60, 120]`）
- **GNN/DQN 訓練狀態**：`gnn_trained=False`、`dqn_retrained=False`
- **研究閘門**：`RI-001=OPEN`、`RI-002=OPEN`
- **關係圖 SHA-256**：`a3345e96cad63e1003463a578de68170c5a934a1e6db24f196c3b4ddab7e4661`（`twse_3017_ego_network.png`）

## 1. 前 10 大動態統計殘差相關同業（排除標的自身）

| Peer | 產業 / 主題 | 報酬相關 60d | 殘差相關 60d | 淨領先落後 60d | 信心度 | 動態權重 | 流動性代理權重 | 等權 | 邊來源 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| 2345 智邦 | - | +0.806 | +0.456 | +0.117 | 1.00 | 9.43% | 4.81% | 3.45% | `statistical_correlation` |
| 2308 台達電 | - | +0.835 | +0.397 | -0.018 | 1.00 | 6.74% | 6.70% | 3.45% | `statistical_correlation, official_classification, documented_supply_chain` |
| 3037 欣興 | - | +0.824 | +0.388 | -0.155 | 1.00 | 6.56% | 8.28% | 3.45% | `statistical_correlation, official_classification` |
| 6669 緯穎 | - | +0.763 | +0.356 | +0.091 | 1.00 | 6.82% | 4.14% | 3.45% | `statistical_correlation, official_classification, documented_supply_chain` |
| 3324 雙鴻 | - | +0.798 | +0.342 | -0.215 | 1.00 | 5.75% | 1.73% | 3.45% | `statistical_correlation, documented_supply_chain` |
| 3711 日月光投控 | - | +0.830 | +0.303 | -0.120 | 1.00 | 5.15% | 4.03% | 3.45% | `statistical_correlation` |
| 3008 大立光 | - | +0.699 | +0.195 | -0.023 | 1.00 | 3.79% | 2.53% | 3.45% | `statistical_correlation` |
| 3034 聯詠 | - | +0.555 | +0.169 | +0.208 | 1.00 | 4.73% | 0.35% | 3.45% | `statistical_correlation` |
| 2609 陽明 | - | +0.583 | +0.161 | -0.121 | 1.00 | 3.43% | 0.26% | 3.45% | `statistical_correlation` |
| 3231 緯創 | - | +0.749 | +0.157 | -0.024 | 1.00 | 3.39% | 1.55% | 3.45% | `statistical_correlation, official_classification, documented_supply_chain` |

## 2. 動態領先指標排行（Top 8 Outward Lead-Lag + Liquidity）

| 標的 | 平均淨領先 (peer→others) | 流動性分位 | 綜合領先分數 |
|---|---:|---:|---:|
| 6669 緯穎 | +0.1804 | 0.68 | +0.2350 |
| 2345 智邦 | +0.1712 | 0.71 | +0.2276 |
| 2454 聯發科 | +0.1518 | 0.90 | +0.2236 |
| 3034 聯詠 | +0.1865 | 0.29 | +0.2094 |
| 2303 聯電 | +0.1284 | 0.63 | +0.1788 |
| 2382 廣達 | +0.1240 | 0.49 | +0.1635 |
| 2308 台達電 | +0.0939 | 0.76 | +0.1547 |
| 1301 台塑 | +0.1234 | 0.37 | +0.1529 |

## 3. 產業廣度與相對強度（嚴格排除標的自身）

- **官方產業群組（`official_industry:電子工業`）**：n=5、站上 MA20 比例=0.4、相對強度 20d=-0.067691
- **主題群組（`thematic_group:AI伺服器/散熱/零組件`）**：n=8、站上 MA20 比例=0.5、相對強度 20d=-0.102662
- **全樣本池（排除標的）**：n=29、站上 MA20 比例=0.2069、相對強度 20d=-0.109834

## 4. 限制與揭露

- Proxy using trailing 20d median Trading_money (TWD); free FinMind lacks historical float market cap.
- 0050 ETF used as market-return proxy (not total-return TAIEX).
- 本階段僅完成 Phase 0/1 關係引擎與視覺化，不構成任何投資建議或已驗證之交易優勢。
