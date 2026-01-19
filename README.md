# 📈 Cat SRE (Stock Reliability Engineering) Tool

**Cat SRE** 是一個基於 Python 的自動化數據監控工具，專門設計用於掃描台股市場中的高波動標的。
本專案模擬了 SRE (Site Reliability Engineering) 的核心精神：**自動化 (Automation)**、**監控 (Monitoring)** 與 **異常偵測 (Anomaly Detection)**。

## 🚀 Key Features (核心功能)

- **High-Concurrency Scanning (高併發掃描)**:
  - 使用 `concurrent.futures.ThreadPoolExecutor` 實作多執行緒爬蟲，大幅縮短 1800+ 檔股票的掃描時間。
- **ETL Pipeline (資料清洗流程)**:
  - 自動從 `twstock` 與 `yfinance` 獲取原始數據，進行清洗、過濾與正規化。
- **Resilience & Error Handling (容錯機制)**:
  - 實作完整的 `try-except` 錯誤處理，確保單一 API 請求失敗不會導致整個自動化任務崩潰。
- **Technical Indicators Analysis**:
  - 自動計算周轉率、乖離率 (Bias)、量比 (Volume Ratio) 等指標，識別市場過熱訊號。

## 🛠️ Tech Stack

- **Language**: Python 3.9+
- **Concurrency**: ThreadPoolExecutor
- **Data Analysis**: Pandas, NumPy
- **Data Source**: yfinance, twstock
- **Progress Tracking**: tqdm

## 📦 Installation & Usage

1. Install dependencies:
   ```bash
   pip install -r requirements.txt

2.Run
python main.py

📝 Script Logic (篩選邏輯)
本腳本透過多層過濾器 (Filters) 模擬漏斗篩選機制：

L1 Filter: 剔除流動性不足 (成交金額 < 3000萬) 的標的。

L2 Filter: 鎖定異常波動 (漲幅 > 9%)。

L3 Filter: 計算技術指標 (量比 > 1.5, 週轉率 > 5%) 判斷籌碼狀態。