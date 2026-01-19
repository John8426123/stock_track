import twstock
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm
import time
import warnings
warnings.filterwarnings('ignore')

# =========================================================
# 可調整參數區 (做空觀察名單專用)
# =========================================================

PARAMS = {
    # 基本門檻
    'min_price': 10,              # 最低股價 (元)
    'min_turnover': 30_000_000,   # 最低成交金額 (台幣)
    'min_pct_change': 9.0,        # 最低漲幅 (%) - 鎖定漲停/準漲停
    
    # 技術指標門檻
    'min_vol_ratio': 1.5,         # 最低量比 (倍)
    'min_turnover_rate': 5.0,     # 最低周轉率 (%) - 稍微調降至 5% 避免篩選過嚴
    'max_upper_shadow': 3.0,      # 最大上影線 (%) - 稍微放寬
}

# 診斷統計
STATS = {
    'total': 0,
    'fail_data': 0,
    'fail_price': 0,
    'fail_turnover': 0,
    'fail_pct_change': 0,
    'fail_vol_ratio': 0,
    'fail_upper_shadow': 0,
    'fail_turnover_rate': 0,
    'fail_capital': 0,
    'pass': 0
}

# =========================================================
# 技術指標計算函數
# =========================================================

def calc_ma(df, period):
    """計算移動平均線"""
    return df['Close'].rolling(window=period).mean()

def calc_bias(close_price, ma_price):
    """計算乖離率"""
    if ma_price == 0 or pd.isna(ma_price):
        return 0
    return ((close_price - ma_price) / ma_price) * 100

def get_turnover_rate_yf(ticker, volume, price):
    """
    透過 yfinance 計算周轉率
    """
    try:
        # 嘗試從 info 取得流通股數
        info = ticker.info
        shares = info.get('sharesOutstanding')
        
        # 如果沒有股數，嘗試用市值反推
        if not shares:
            mcap = info.get('marketCap')
            if mcap and price > 0:
                shares = mcap / price
        
        if not shares:
            return 0
            
        turnover_rate = (volume / shares) * 100
        return turnover_rate
    except:
        return 0

# =========================================================
# 單檔股票分析函數
# =========================================================

def analyze_stock(code):
    """分析單檔股票並記錄失敗原因 - 修復版"""
    STATS['total'] += 1
    
    try:
        # 1. 基本資料確認
        if code not in twstock.codes:
            return None
        stock_info = twstock.codes[code]
        yahoo_code = code + ".TWO" if stock_info.market == '上櫃' else code + ".TW"
        
        ticker = yf.Ticker(yahoo_code)
        df = ticker.history(period="60d")
        
        if len(df) < 25:
            STATS['fail_data'] += 1
            return None
        
        today = df.iloc[-1]
        prev = df.iloc[-2]
        
        # ============================================
        # 第一道門檻：價格與成交量 (快速過濾)
        # ============================================
        
        # 股價過濾
        if today['Close'] < PARAMS['min_price']:
            STATS['fail_price'] += 1
            return None
        
        # 成交金額過濾
        turnover = today['Close'] * today['Volume']
        if turnover < PARAMS['min_turnover']:
            STATS['fail_turnover'] += 1
            return None
        
        # 漲幅過濾 (核心：先確認是否漲停/大漲)
        # 這是最重要的過濾器，大部分股票會在這裡被踢掉，節省後續計算時間
        pct_change = (today['Close'] - prev['Close']) / prev['Close'] * 100
        if pct_change < PARAMS['min_pct_change']:
            STATS['fail_pct_change'] += 1
            return None
        
        # ============================================
        # 第二道門檻：技術指標計算
        # ============================================
        
        # A. 量比
        avg_vol = df['Volume'].iloc[-6:-1].mean()
        if avg_vol == 0:
            avg_vol = 1
        vol_ratio = today['Volume'] / avg_vol
        
        if vol_ratio < PARAMS['min_vol_ratio']:
            STATS['fail_vol_ratio'] += 1
            return None

        # B. 上影線
        upper_shadow = (today['High'] - today['Close']) / today['Close'] * 100
        if upper_shadow > PARAMS['max_upper_shadow']:
            STATS['fail_upper_shadow'] += 1
            return None
            
        # ============================================
        # 第三道門檻：周轉率 (最耗時，放最後)
        # ============================================
        
        # 只有通過前面所有測試的「準名單」，才去網路抓股本資料
        turnover_rate = get_turnover_rate_yf(ticker, today['Volume'], today['Close'])
        
        # 如果抓不到周轉率，為了不錯過飆股，我們暫時給予通過 (但在報表中標示)
        # 或者你可以選擇嚴格執行：
        if turnover_rate > 0 and turnover_rate < PARAMS['min_turnover_rate']:
            STATS['fail_turnover_rate'] += 1
            return None
            
        # 如果周轉率是 0 (抓不到資料)，我們預設給它一個標記，以免誤刪
        if turnover_rate == 0:
            turnover_rate = -1 # 標記為資料缺失
        
        # ============================================
        # 計算輔助指標 (乖離率)
        # ============================================
        
        df['MA5'] = calc_ma(df, 5)
        df['MA20'] = calc_ma(df, 20)
        ma5 = df['MA5'].iloc[-1]
        ma20 = df['MA20'].iloc[-1]
        
        bias_5 = calc_bias(today['Close'], ma5)
        bias_20 = calc_bias(today['Close'], ma20)
        
        # ============================================
        # 通過篩選
        # ============================================
        
        STATS['pass'] += 1
        
        return {
            'code': code,
            'name': stock_info.name,
            'price': today['Close'],
            'pct_change': pct_change,
            'vol_ratio': vol_ratio,
            'volume': today['Volume'] / 1000,
            'turnover_rate': turnover_rate,
            'bias_5': bias_5,
            'bias_20': bias_20,
            'ma5': ma5,
            'ma20': ma20
        }
        
    except Exception as e:
        # print(f"Error analyzing {code}: {e}") # Debug用
        STATS['fail_data'] += 1
        return None

# =========================================================
# 主程式
# =========================================================

def main():
    print("\n" + "=" * 80)
    print("🔻 隔日做空觀察名單選股器 (主力拉抬過熱股) - 修復版")
    print("=" * 80)
    
    # 顯示當前參數設定
    print("\n📊 當前篩選參數 (做空策略):")
    print(f"   股價門檻: ≥ {PARAMS['min_price']} 元")
    print(f"   成交金額: ≥ {PARAMS['min_turnover']/10000000:.0f} 千萬")
    print(f"   漲幅門檻: ≥ {PARAMS['min_pct_change']}% (鎖定漲停/準漲停)")
    print(f"   量比門檻: ≥ {PARAMS['min_vol_ratio']} 倍")
    print(f"   周轉率門檻: ≥ {PARAMS['min_turnover_rate']}%")
    print(f"   上影線限制: ≤ {PARAMS['max_upper_shadow']}%")
    
    # 準備股票清單
    print("\n📖 正在整理全台股清單...")
    full_list = [code for code in twstock.codes if twstock.codes[code].type == "股票"]
    print(f"📋 總共找到 {len(full_list)} 檔股票")
    
    # 多執行緒掃描
    print(f"\n🔍 開始多執行緒掃描 (鎖定過熱股)...")
    
    candidates = []
    
    # 這裡可以根據電腦效能調整 max_workers，建議 10-20
    with ThreadPoolExecutor(max_workers=20) as executor:
        future_to_code = {executor.submit(analyze_stock, code): code for code in full_list}
        
        for future in tqdm(as_completed(future_to_code), total=len(full_list), desc="掃描進度"):
            result = future.result()
            if result:
                candidates.append(result)
            # 稍微休息一下避免被 yfinance 封鎖
            # time.sleep(0.01) 
    
    # 診斷報告
    print("\n" + "=" * 80)
    print("📈 篩選診斷報告")
    print("=" * 80)
    print(f"總掃描數: {STATS['total']}")
    print(f"✅ 通過篩選: {STATS['pass']} ({STATS['pass']/STATS['total']*100:.1f}%)")
    print(f"\n❌ 未通過原因統計:")
    print(f"   資料不足/錯誤: {STATS['fail_data']}")
    print(f"   股價太低: {STATS['fail_price']}")
    print(f"   成交金額不足: {STATS['fail_turnover']}")
    print(f"   漲幅不足 (<{PARAMS['min_pct_change']}%): {STATS['fail_pct_change']}")
    print(f"   量比不足: {STATS['fail_vol_ratio']}")
    print(f"   上影線過長: {STATS['fail_upper_shadow']}")
    print(f"   周轉率不足: {STATS['fail_turnover_rate']}")
    
    # 排序與輸出
    print("\n" + "=" * 80)
    print("🔻 隔日做空觀察名單 - Top 30 (依周轉率排序)")
    print("=" * 80)
    
    if not candidates:
        print("\n⚠️  未找到符合條件的股票")
        print("💡 建議: 今天可能行情不好，沒有漲幅 > 9% 的股票。")
        print("   嘗試將 min_pct_change 降為 5.0 再跑一次。")
        return
    
    # 依周轉率由大到小排序
    # 注意：-1 代表抓不到資料，我們把它排在最後面
    candidates.sort(key=lambda x: x['turnover_rate'], reverse=True)
    top_30 = candidates[:30]
    
    print(f"\n{'排名':<4} {'代號':<6} {'名稱':<8} {'價格':<7} {'漲幅%':<7} {'周轉率%':<9} {'量比':<6} {'乖離20%':<8}")
    print("-" * 80)
    
    for i, stock in enumerate(top_30, 1):
        t_rate = f"{stock['turnover_rate']:.1f}" if stock['turnover_rate'] > 0 else "N/A"
        print(f"{i:<4} {stock['code']:<6} {stock['name']:<8} "
              f"{stock['price']:<7.1f} {stock['pct_change']:<7.1f} "
              f"{t_rate:<9} {stock['vol_ratio']:<6.1f} "
              f"{stock['bias_20']:<8.1f}")
    
    print("-" * 80)
    print(f"✅ 共找到 {len(candidates)} 檔符合條件的做空觀察名單\n")
    
    # 存成 CSV
    today_str = datetime.now().strftime("%Y%m%d")
    filename = f"short_target_{today_str}.csv"
    
    df_result = pd.DataFrame(candidates)
    df_result = df_result.sort_values('turnover_rate', ascending=False)
    
    # 處理周轉率顯示
    df_result['周轉率%'] = df_result['turnover_rate'].apply(lambda x: round(x, 2) if x > 0 else 'N/A')
    
    cols = ['code', 'name', 'price', 'pct_change', '周轉率%', 'vol_ratio', 
            'volume', 'bias_5', 'bias_20', 'ma5', 'ma20']
    
    # 重新命名欄位以符合 CSV 輸出
    rename_dict = {
        'code': '股票代號', 'name': '股票名稱', 'price': '收盤價', 
        'pct_change': '漲幅%', 'vol_ratio': '量比', 'volume': '成交量(張)',
        'bias_5': '乖離5%', 'bias_20': '乖離20%', 'ma5': 'MA5', 'ma20': 'MA20'
    }
    df_result = df_result.rename(columns=rename_dict)
    
    # 選取最終輸出欄位
    final_cols = ['股票代號', '股票名稱', '收盤價', '漲幅%', '周轉率%', '量比', 
                  '成交量(張)', '乖離5%', '乖離20%', 'MA5', 'MA20']
    
    df_result[final_cols].to_csv(filename, index=False, encoding='utf-8-sig')
    print(f"💾 名單已儲存至：{filename}")
    print("=" * 80 + "\n")

if __name__ == "__main__":
    main()