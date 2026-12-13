# ==============================================================================
# 総合的な探究の時間 研究用アプリケーション
# 研究テーマ: 「ローカル環境（GPU+Ollama）による株式取引判断および実用性の検証」
#
# 【新機能アップデート】
# 1. 銘柄自動スクリーニング & おすすめ検索（日米主要銘柄からAIスコアリング）
# 2. 自動売買（オートトレード）シミュレーション & 仮想ポートフォリオ管理
# 3. ニュース自動スクレイピング（Google News RSS & yfinance APIから大量収集・DB保存）
# 4. クラウドAI導入対応（Google Gemini API / OpenAI API / シミュレーション切り替え）
# 5. 自律運用モード（Auto-Pilot: 一定間隔で自動スクレイピング・おすすめ検索・自動売買）
#
# 【必要な依存ライブラリ】
# pip install streamlit yfinance pandas plotly requests beautifulsoup4
# ==============================================================================

import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import requests
import sqlite3
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

# ==============================================================================
# 1. ページ初期設定 & スタイリング
# ==============================================================================
st.set_page_config(
    page_title="ローカルAI株式投資判断 & 自動売買自律検証システム",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
<style>
    /* タイトル & サブタイトル: Streamlitのテーマカラーに自動追従 */
    .main-title {
        font-size: 1.95rem;
        font-weight: 700;
        margin-bottom: 0.25rem;
        letter-spacing: -0.02em;
    }
    .sub-title {
        font-size: 0.92rem;
        opacity: 0.75;
        margin-bottom: 1.2rem;
        line-height: 1.4;
    }
    
    /* 金融ターミナル風バッジ (透過背景でダーク/ライト両対応・高コントラスト) */
    .badge-buy {
        display: inline-flex;
        align-items: center;
        padding: 0.25rem 0.8rem;
        background-color: rgba(16, 185, 129, 0.15);
        color: #10B981;
        font-weight: 700;
        border-radius: 6px;
        font-size: 0.92rem;
        border: 1px solid rgba(16, 185, 129, 0.35);
    }
    .badge-sell {
        display: inline-flex;
        align-items: center;
        padding: 0.25rem 0.8rem;
        background-color: rgba(239, 68, 68, 0.15);
        color: #EF4444;
        font-weight: 700;
        border-radius: 6px;
        font-size: 0.92rem;
        border: 1px solid rgba(239, 68, 68, 0.35);
    }
    .badge-hold {
        display: inline-flex;
        align-items: center;
        padding: 0.25rem 0.8rem;
        background-color: rgba(245, 158, 11, 0.15);
        color: #F59E0B;
        font-weight: 700;
        border-radius: 6px;
        font-size: 0.92rem;
        border: 1px solid rgba(245, 158, 11, 0.35);
    }
    
    /* RAGニュースカード (どんな背景でも確実に読める透過スタイル) */
    .rag-card {
        background-color: rgba(128, 128, 128, 0.08);
        border-left: 3px solid #3B82F6;
        border-top: 1px solid rgba(128, 128, 128, 0.15);
        border-right: 1px solid rgba(128, 128, 128, 0.15);
        border-bottom: 1px solid rgba(128, 128, 128, 0.15);
        padding: 0.75rem 1rem;
        border-radius: 0 6px 6px 0;
        margin-bottom: 0.6rem;
        font-size: 0.88rem;
        line-height: 1.5;
    }
    .rag-meta {
        opacity: 0.65;
        font-size: 0.78rem;
        margin-bottom: 0.25rem;
    }
    
    /* 自律運用ボックス (洗練されたステータスインジケーター) */
    .autopilot-box {
        background-color: rgba(59, 130, 246, 0.08);
        border-left: 4px solid #3B82F6;
        border-radius: 6px;
        padding: 0.75rem 1.1rem;
        margin-bottom: 1rem;
        font-size: 0.92rem;
    }
    
    /* メトリクスカードの枠線美化 */
    div[data-testid="stMetric"] {
        background-color: rgba(128, 128, 128, 0.04);
        border-radius: 8px;
        padding: 0.5rem 0.8rem;
        border: 1px solid rgba(128, 128, 128, 0.12);
    }
</style>
""", unsafe_allow_html=True)

DB_PATH = "stock_research.db"

# ウォッチリスト（スクリーニング対象の代表銘柄）
WATCHLIST = [
    {"ticker": "7203.T", "name": "トヨタ自動車", "market": "日本株"},
    {"ticker": "6758.T", "name": "ソニーグループ", "market": "日本株"},
    {"ticker": "9984.T", "name": "ソフトバンクグループ", "market": "日本株"},
    {"ticker": "8035.T", "name": "東京エレクトロン", "market": "日本株"},
    {"ticker": "8306.T", "name": "三菱UFJフィナンシャルG", "market": "日本株"},
    {"ticker": "7974.T", "name": "任天堂", "market": "日本株"},
    {"ticker": "AAPL", "name": "Apple Inc.", "market": "米国株"},
    {"ticker": "NVDA", "name": "NVIDIA Corp.", "market": "米国株"},
    {"ticker": "MSFT", "name": "Microsoft Corp.", "market": "米国株"},
]

# ==============================================================================
# 2. SQLiteデータベース初期化 & テーブル管理
# ==============================================================================
def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # newsテーブルの作成
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS news (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticker TEXT NOT NULL,
        title TEXT UNIQUE NOT NULL,
        content TEXT NOT NULL,
        source TEXT DEFAULT 'MANUAL',
        url TEXT DEFAULT '',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)
    
    # 既存テーブルへのカラムマイグレーション
    cursor.execute("PRAGMA table_info(news);")
    existing_cols = [c["name"] for c in cursor.fetchall()]
    if "source" not in existing_cols:
        cursor.execute("ALTER TABLE news ADD COLUMN source TEXT DEFAULT 'MANUAL';")
    if "url" not in existing_cols:
        cursor.execute("ALTER TABLE news ADD COLUMN url TEXT DEFAULT '';")
    
    # 2. 判断ログテーブル
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        ticker TEXT NOT NULL,
        local_action TEXT,
        local_confidence REAL,
        cloud_action TEXT,
        cloud_confidence REAL
    );
    """)
    
    # 3. 仮想ポートフォリオ: 現金残高
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS portfolio_cash (
        id INTEGER PRIMARY KEY,
        balance REAL NOT NULL
    );
    """)
    cursor.execute("SELECT COUNT(*) AS cnt FROM portfolio_cash;")
    if cursor.fetchone()["cnt"] == 0:
        cursor.execute("INSERT INTO portfolio_cash (id, balance) VALUES (1, 1000000.0);")
        
    # 4. 仮想ポートフォリオ: 保有ポジション
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS portfolio_positions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticker TEXT UNIQUE NOT NULL,
        shares INTEGER NOT NULL,
        avg_price REAL NOT NULL,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)
    
    # 5. 自動売買履歴テーブル
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS trade_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        ticker TEXT NOT NULL,
        action TEXT NOT NULL,
        shares INTEGER NOT NULL,
        price REAL NOT NULL,
        total_amount REAL NOT NULL,
        reason TEXT NOT NULL
    );
    """)
    
    conn.commit()
    
    # 初期サンプルニュース（0件の場合のみ）
    cursor.execute("SELECT COUNT(*) AS cnt FROM news;")
    if cursor.fetchone()["cnt"] == 0:
        sample_news = [
            ("GLOBAL", "日銀の追加利上げ観測と為替市場の円安・円高攻防", "日米金利差を背景に為替は円安基調が下支え。輸出関連には追い風。", "INIT", ""),
            ("GLOBAL", "グローバル生成AI・車載AI半導体需要の急拡大", "データセンター向けGPU需要に加え、自動運転・車載AI半導体への投資が活発化。", "INIT", ""),
            ("7203.T", "トヨタ、次世代知能化モビリティと車載OS開発投資を拡大", "次世代EVおよびソフトウェア定義型車両（SDV）に向けた投資強化。", "INIT", ""),
            ("9984.T", "ソフトバンクG、AIエコシステム投資の積極展開を継続", "生成AI基盤モデルおよび先端半導体分野への集中投資を推進。", "INIT", "")
        ]
        cursor.executemany("INSERT OR IGNORE INTO news (ticker, title, content, source, url) VALUES (?, ?, ?, ?, ?);", sample_news)
        conn.commit()
        
    conn.close()

init_db()

# ==============================================================================
# 3. ニュース自動スクレイピング機能 (Google News RSS & yfinance API)
# ==============================================================================
def scrape_market_news(max_items: int = 40):
    """
    1. Google News RSS（日本語市場ニュース）
    2. yfinanceニュースAPI
    からリアルタイムニュースを取得し、SQLiteのnewsテーブルに自動蓄積する。
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    saved_count = 0
    
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    
    # 1. Google News 日本市場ニュースRSS
    rss_queries = [
        ("GLOBAL", "https://news.google.com/rss/search?q=%E6%A0%AA%E5%BC%8F+%E6%97%A5%E6%9C%AC%E7%B5%8C%E6%B8%88&hl=ja&gl=JP&ceid=JP:ja"),
        ("7203.T", "https://news.google.com/rss/search?q=%E3%83%88%E3%83%A7%E3%82%BF%E8%87%AA%E5%8B%95%E8%BB%8A+%E6%A0%AA&hl=ja&gl=JP&ceid=JP:ja"),
        ("9984.T", "https://news.google.com/rss/search?q=%E3%82%BD%E3%83%95%E3%83%88%E3%83%90%E3%83%B3%E3%82%AF%E3%82%B0%E3%83%AB%E3%83%BC%E3%83%97+%E6%A0%AA&hl=ja&gl=JP&ceid=JP:ja"),
        ("NVDA", "https://news.google.com/rss/search?q=NVIDIA+%E5%8D%8A%E5%B0%8E%E4%BD%93+%E6%A0%AA&hl=ja&gl=JP&ceid=JP:ja")
    ]
    
    for ticker_tag, url in rss_queries:
        try:
            res = requests.get(url, headers=headers, timeout=6)
            if res.status_code == 200:
                root = ET.fromstring(res.content)
                items = root.findall("./channel/item")
                for item in items[:12]:
                    title_elem = item.find("title")
                    link_elem = item.find("link")
                    pub_elem = item.find("pubDate")
                    desc_elem = item.find("description")
                    
                    title = title_elem.text.strip() if title_elem is not None and title_elem.text else ""
                    link = link_elem.text.strip() if link_elem is not None and link_elem.text else ""
                    desc = desc_elem.text.strip() if desc_elem is not None and desc_elem.text else ""
                    # HTMLタグの除去
                    clean_desc = re.sub(r"<[^>]+>", "", desc).strip()
                    content = clean_desc if clean_desc else title
                    
                    if title:
                        cursor.execute(
                            "INSERT OR IGNORE INTO news (ticker, title, content, source, url) VALUES (?, ?, ?, ?, ?);",
                            (ticker_tag, title, content[:250], "GoogleNews", link)
                        )
                        if cursor.rowcount > 0:
                            saved_count += 1
        except Exception:
            continue
            
    # 2. yfinanceニュース（代表銘柄）
    for w in WATCHLIST[:4]:
        try:
            tk = yf.Ticker(w["ticker"])
            yf_news = tk.news
            if yf_news:
                for n in yf_news[:5]:
                    title = n.get("title", "")
                    link = n.get("link", "")
                    publisher = n.get("publisher", "YahooFinance")
                    if title:
                        cursor.execute(
                            "INSERT OR IGNORE INTO news (ticker, title, content, source, url) VALUES (?, ?, ?, ?, ?);",
                            (w["ticker"], title, f"{publisher}提供: {title}", "yfinance", link)
                        )
                        if cursor.rowcount > 0:
                            saved_count += 1
        except Exception:
            continue
            
    conn.commit()
    conn.close()
    return saved_count

def get_rag_context(ticker: str):
    """指定銘柄およびGLOBALの最新ニュースをDBから抽出"""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
    SELECT id, ticker, title, content, source, created_at
    FROM news
    WHERE ticker = ? OR ticker = 'GLOBAL'
    ORDER BY id DESC
    LIMIT 4;
    """, (ticker.strip().upper(),))
    rows = cursor.fetchall()
    conn.close()
    
    news_items = []
    rag_lines = []
    for r in rows:
        item = {
            "id": r["id"],
            "ticker": r["ticker"],
            "title": r["title"],
            "content": r["content"],
            "source": r["source"],
            "created_at": str(r["created_at"])[:16]
        }
        news_items.append(item)
        rag_lines.append(f"・【{item['ticker']}】{item['title']} ({item['source']})\n  概要: {item['content']}")
        
    rag_text = "\n".join(rag_lines) if rag_lines else "現在参照可能な関連ニュースはありません。"
    return rag_text, news_items

# ==============================================================================
# 4. 株価データ & テクニカル指標算出
# ==============================================================================
@st.cache_data(ttl=180)
def fetch_stock_data(ticker: str, days: int = 90):
    try:
        buffer_days = int(days * 1.6) + 40
        end_date = datetime.now()
        start_date = end_date - timedelta(days=buffer_days)
        
        df = yf.download(ticker, start=start_date.strftime("%Y-%m-%d"), end=end_date.strftime("%Y-%m-%d"), progress=False)
        if df.empty or len(df) < 15:
            return None, f"銘柄 '{ticker}' のデータが十分に取得できませんでした。"
            
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
            
        req_cols = ["Open", "High", "Low", "Close", "Volume"]
        for c in req_cols:
            if c not in df.columns:
                return None, f"データ列 '{c}' が不足しています。"
                
        df["SMA20"] = df["Close"].rolling(window=20).mean()
        
        delta = df["Close"].diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)
        avg_gain = gain.ewm(alpha=1/14, min_periods=14, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1/14, min_periods=14, adjust=False).mean()
        rs = avg_gain / (avg_loss + 1e-9)
        df["RSI"] = 100.0 - (100.0 / (1.0 + rs))
        
        return df.tail(days).copy(), None
    except Exception as e:
        return None, f"エラー: {str(e)}"

# ==============================================================================
# 5. 銘柄自動スクリーニング & おすすめ検索 (scan_recommended_stocks)
# ==============================================================================
def scan_recommended_stocks():
    """
    ウォッチリスト銘柄を一括スキャンし、テクニカル指標とRAGニュースから
    おすすめ度（0〜100点）および推奨アクション（BUY/SELL/HOLD）を算出する。
    """
    results = []
    
    for item in WATCHLIST:
        ticker = item["ticker"]
        name = item["name"]
        market = item["market"]
        
        df, err = fetch_stock_data(ticker, days=30)
        if df is None or len(df) < 5:
            continue
            
        latest = df.iloc[-1]
        prev = df.iloc[-2]
        
        price = float(latest["Close"])
        prev_price = float(prev["Close"])
        change_pct = ((price - prev_price) / prev_price) * 100.0
        
        sma20 = float(latest["SMA20"]) if pd.notna(latest["SMA20"]) else price
        rsi = float(latest["RSI"]) if pd.notna(latest["RSI"]) else 50.0
        sma_diff_pct = ((price - sma20) / sma20) * 100.0
        
        # RAGニュースからセンチメント分析
        rag_text, _ = get_rag_context(ticker)
        pos_words = ["好調", "成長", "拡大", "最高益", "増益", "需要", "AI", "改善", "上振れ", "新製品"]
        neg_words = ["懸念", "利上げ", "減益", "下方修正", "リコール", "インフレ", "下落", "コスト増"]
        pos_cnt = sum(1 for w in pos_words if w in rag_text)
        neg_cnt = sum(1 for w in neg_words if w in rag_text)
        
        # 総合おすすめスコアの算出 (0〜100点)
        score = 50.0
        
        # テクニカル寄与
        if rsi < 35:
            score += 20  # 売られすぎ（反発期待）
        elif rsi < 45:
            score += 10
        elif rsi > 70:
            score -= 25  # 過熱（下落警戒）
        elif rsi > 60:
            score -= 10
            
        if price > sma20:
            score += 12  # 上昇トレンド
        else:
            score -= 12  # 下降トレンド
            
        # ニュース寄与
        score += (pos_cnt * 6) - (neg_cnt * 6)
        score = max(5.0, min(95.0, score))
        
        if score >= 65:
            action = "BUY"
            reason = f"RSI({rsi:.1f})とSMA反発(+{sma_diff_pct:.1f}%)に好材料が合致"
        elif score <= 45:
            action = "SELL"
            reason = f"過熱または下落トレンド(SMA乖離{sma_diff_pct:.1f}%)および警戒感"
        else:
            action = "HOLD"
            reason = f"指標中立(RSI:{rsi:.1f})。明確なシグナル待ち"
            
        results.append({
            "ticker": ticker,
            "name": name,
            "market": market,
            "price": price,
            "change_pct": change_pct,
            "rsi": rsi,
            "sma20": sma20,
            "sma_diff_pct": sma_diff_pct,
            "score": round(score, 1),
            "action": action,
            "reason": reason
        })
        
    df_res = pd.DataFrame(results)
    if not df_res.empty:
        df_res.sort_values(by="score", ascending=False, inplace=True)
    return df_res

# ==============================================================================
# 6. 自動売買（オートトレード）シミュレーション
# ==============================================================================
def get_portfolio_status():
    """現在の現金残高・保有ポジション・評価額を取得"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("SELECT balance FROM portfolio_cash WHERE id = 1;")
    cash = cursor.fetchone()["balance"]
    
    cursor.execute("SELECT ticker, shares, avg_price FROM portfolio_positions WHERE shares > 0;")
    positions = cursor.fetchall()
    conn.close()
    
    pos_list = []
    total_market_val = 0.0
    
    for p in positions:
        t = p["ticker"]
        sh = p["shares"]
        avg_p = p["avg_price"]
        
        # 現在株価の取得
        df, _ = fetch_stock_data(t, days=5)
        cur_p = float(df.iloc[-1]["Close"]) if df is not None and not df.empty else avg_p
        market_val = cur_p * sh
        pl_val = (cur_p - avg_p) * sh
        pl_pct = ((cur_p - avg_p) / avg_p) * 100.0 if avg_p > 0 else 0.0
        
        total_market_val += market_val
        pos_list.append({
            "ticker": t,
            "shares": sh,
            "avg_price": avg_p,
            "cur_price": cur_p,
            "market_val": market_val,
            "pl_val": pl_val,
            "pl_pct": pl_pct
        })
        
    total_assets = cash + total_market_val
    return cash, pos_list, total_assets

def execute_auto_trading(df_recommendations: pd.DataFrame, max_allocation: float = 300000.0):
    """
    おすすめスクリーニング結果に基づき、
    1. BUYシグナル銘柄を自動購入
    2. 保有銘柄でSELLシグナルが出たものを自動売却
    """
    if df_recommendations is None or df_recommendations.empty:
        return []
        
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("SELECT balance FROM portfolio_cash WHERE id = 1;")
    cash = cursor.fetchone()["balance"]
    
    cursor.execute("SELECT ticker, shares, avg_price FROM portfolio_positions WHERE shares > 0;")
    held_positions = {r["ticker"]: {"shares": r["shares"], "avg_price": r["avg_price"]} for r in cursor.fetchall()}
    
    trade_logs = []
    
    # 1. 売却判定 (SELL) - すでに持っている銘柄でSELL推奨が出た場合
    for ticker, pos in list(held_positions.items()):
        rec_row = df_recommendations[df_recommendations["ticker"] == ticker]
        if not rec_row.empty:
            rec = rec_row.iloc[0]
            if rec["action"] == "SELL":
                shares_to_sell = pos["shares"]
                cur_price = rec["price"]
                sell_total = shares_to_sell * cur_price
                cash += sell_total
                
                # ポジション削除
                cursor.execute("DELETE FROM portfolio_positions WHERE ticker = ?;", (ticker,))
                # 履歴保存
                cursor.execute(
                    "INSERT INTO trade_history (ticker, action, shares, price, total_amount, reason) VALUES (?, ?, ?, ?, ?, ?);",
                    (ticker, "SELL", shares_to_sell, cur_price, sell_total, f"自動売却: {rec['reason']}")
                )
                trade_logs.append(f"🔴 【自動売却】{ticker} を {shares_to_sell}株 @{cur_price:,.1f}円 で全量売却 (計 {sell_total:,.0f}円)")
                del held_positions[ticker]
                
    # 2. 購入判定 (BUY) - スコア上位で未保有の銘柄を購入
    buy_candidates = df_recommendations[(df_recommendations["action"] == "BUY") & (~df_recommendations["ticker"].isin(held_positions.keys()))]
    
    for _, cand in buy_candidates.iterrows():
        ticker = cand["ticker"]
        cur_price = cand["price"]
        
        # 1銘柄あたり購入可能額（残高と配分上限の小さい方）
        alloc = min(max_allocation, cash * 0.8)
        if alloc >= cur_price:
            shares_to_buy = int(alloc // cur_price)
            if shares_to_buy > 0:
                cost = shares_to_buy * cur_price
                cash -= cost
                
                cursor.execute(
                    "INSERT OR REPLACE INTO portfolio_positions (ticker, shares, avg_price) VALUES (?, ?, ?);",
                    (ticker, shares_to_buy, cur_price)
                )
                cursor.execute(
                    "INSERT INTO trade_history (ticker, action, shares, price, total_amount, reason) VALUES (?, ?, ?, ?, ?, ?);",
                    (ticker, "BUY", shares_to_buy, cur_price, cost, f"自動購入: スコア{cand['score']}点 ({cand['reason']})")
                )
                trade_logs.append(f"🟢 【自動購入】{ticker} を {shares_to_buy}株 @{cur_price:,.1f}円 で購入 (計 {cost:,.0f}円)")
                held_positions[ticker] = {"shares": shares_to_buy, "avg_price": cur_price}
                
    # 残高更新
    cursor.execute("UPDATE portfolio_cash SET balance = ? WHERE id = 1;", (cash,))
    conn.commit()
    conn.close()
    return trade_logs

# ==============================================================================
# 7. AI推論エンジン (Ollama & クラウドAI API / シミュレーション)
# ==============================================================================
def get_ollama_installed_models():
    try:
        res = requests.get("http://localhost:11434/api/tags", timeout=2)
        if res.status_code == 200:
            return [m.get("name") for m in res.json().get("models", [])]
    except Exception:
        pass
    return []

def query_ollama(model_name: str, prompt: str, timeout: int = 40):
    url = "http://localhost:11434/api/generate"
    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.2}
    }
    try:
        response = requests.post(url, json=payload, timeout=timeout)
        if response.status_code == 200:
            raw_text = response.json().get("response", "")
            try:
                data = json.loads(raw_text)
            except Exception:
                match = re.search(r"\{.*\}", raw_text, re.DOTALL)
                data = json.loads(match.group(0)) if match else {}
                
            action = str(data.get("action", "HOLD")).strip().upper()
            if action not in ["BUY", "SELL", "HOLD"]:
                action = "HOLD"
            conf = float(data.get("confidence", 0.5))
            if conf > 1.0:
                conf /= 100.0
                
            return {
                "status": "success",
                "action": action,
                "confidence": max(0.0, min(1.0, conf)),
                "reason": str(data.get("reason", "判断根拠が明記されていません。")),
                "tech_score": int(data.get("tech_score", 50)),
                "fund_score": int(data.get("fund_score", 50)),
                "risk_factors": str(data.get("risk_factors", "特段のリスク要因は検出されませんでした。"))
            }
        else:
            return {"status": "error", "message": f"Ollama HTTP {response.status_code}"}
    except requests.exceptions.ConnectionError:
        return {"status": "error", "message": "Ollama未起動。`ollama run <model>` を実行してください。"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def query_cloud_ai(provider: str, api_key: str, prompt: str, price: float, sma20: float, rsi: float, rag_text: str):
    """
    クラウドAIの呼び出し:
    1. Google Gemini API (gemini-1.5-flash)
    2. OpenAI API (gpt-4o-mini)
    3. ルールベースシミュレーション (APIキー不要・デフォルト)
    """

    def _extract_json(text: str) -> dict:
        """レスポンステキストからJSONを安全に抽出（```json ... ``` のコードフェンスにも対応）"""
        import re
        # コードフェンスを除去
        text = re.sub(r"```(?:json)?", "", text).strip().rstrip("`").strip()
        # JSONブロックだけ切り出す
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            return json.loads(m.group())
        return json.loads(text)

    # APIキーが未入力の場合は自動的にシミュレータにフォールバック
    if provider == "Google Gemini API" and api_key.strip():
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={api_key.strip()}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.2}
        }
        try:
            res = requests.post(url, json=payload, timeout=30)
            if res.status_code == 200:
                res_data = res.json()
                text = res_data["candidates"][0]["content"]["parts"][0]["text"]
                data = _extract_json(text)
                return {
                    "status": "success",
                    "action": data.get("action", "HOLD"),
                    "confidence": float(data.get("confidence", 0.6)),
                    "reason": f"【Gemini 1.5 Flash】{data.get('reason', '')}",
                    "tech_score": int(data.get("tech_score", 50)),
                    "fund_score": int(data.get("fund_score", 50)),
                    "risk_factors": data.get("risk_factors", "市場のボラティリティに注意")
                }
            else:
                err_body = res.text[:300] if res.text else "(レスポンスなし)"
                st.warning(f"Gemini API エラー (HTTP {res.status_code}): {err_body}　→ シミュレーションで代替します。")
        except json.JSONDecodeError as e:
            st.warning(f"Gemini レスポンスのJSON解析失敗 ({e})。シミュレーションに切り替えます。")
        except Exception as e:
            st.warning(f"Gemini API 例外 ({type(e).__name__}: {e})。シミュレーションに切り替えます。")

    elif provider == "OpenAI API" and api_key.strip():
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {api_key.strip()}", "Content-Type": "application/json"}
        payload = {
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
            "temperature": 0.2
        }
        try:
            res = requests.post(url, headers=headers, json=payload, timeout=30)
            if res.status_code == 200:
                raw = res.json()["choices"][0]["message"]["content"]
                data = _extract_json(raw)
                return {
                    "status": "success",
                    "action": data.get("action", "HOLD"),
                    "confidence": float(data.get("confidence", 0.6)),
                    "reason": f"【OpenAI GPT-4o-mini】{data.get('reason', '')}",
                    "tech_score": int(data.get("tech_score", 50)),
                    "fund_score": int(data.get("fund_score", 50)),
                    "risk_factors": data.get("risk_factors", "為替およびマクロ動向に注意")
                }
            else:
                err_body = res.text[:300] if res.text else "(レスポンスなし)"
                st.warning(f"OpenAI API エラー (HTTP {res.status_code}): {err_body}　→ シミュレーションで代替します。")
        except json.JSONDecodeError as e:
            st.warning(f"OpenAI レスポンスのJSON解析失敗 ({e})。シミュレーションに切り替えます。")
        except Exception as e:
            st.warning(f"OpenAI API 例外 ({type(e).__name__}: {e})。シミュレーションに切り替えます。")


    # シミュレーション（ルールベース）
    tech_score = 50
    if rsi < 30: tech_score += 25
    elif rsi < 45: tech_score += 10
    elif rsi > 70: tech_score -= 25
    elif rsi > 55: tech_score -= 10
    
    if price > sma20: tech_score += 15
    else: tech_score -= 15
    tech_score = max(10, min(95, tech_score))
    
    pos_words = ["円安", "拡大", "好調", "投資", "成長", "増益", "需要", "AI", "改善"]
    neg_words = ["利上げ", "懸念", "インフレ", "下落", "減益", "リスク", "警戒", "コスト増"]
    pos_cnt = sum(1 for w in pos_words if w in rag_text)
    neg_cnt = sum(1 for w in neg_words if w in rag_text)
    fund_score = max(15, min(95, 50 + (pos_cnt * 8) - (neg_cnt * 8)))
    
    total = (tech_score * 0.55) + (fund_score * 0.45)
    if total >= 65:
        action = "BUY"
        conf = min(0.92, 0.55 + (total - 65) / 70)
        reason = f"【買い推奨 (シミュレーション)】テクニカル({tech_score}点)と好材料が重なり、上昇確率が高いと判定。"
    elif total <= 45:
        action = "SELL"
        conf = min(0.90, 0.55 + (45 - total) / 70)
        reason = f"【売り推奨 (シミュレーション)】過熱または下落基調に加え、マクロ懸念が警戒水準。"
    else:
        action = "HOLD"
        conf = 0.60
        reason = f"【中立・様子見 (シミュレーション)】テクニカル({tech_score}点)と材料が拮抗。"
        
    return {
        "status": "success",
        "action": action,
        "confidence": round(conf, 2),
        "reason": reason,
        "tech_score": int(tech_score),
        "fund_score": int(fund_score),
        "risk_factors": "急激な為替変動およびボラティリティ急増に注意。"
    }

# ==============================================================================
# 8. 過去バックテスト機能 (run_backtest)
# ==============================================================================
def run_backtest(df: pd.DataFrame, initial_capital: float = 1000000.0):
    df_bt = df.dropna(subset=["SMA20", "RSI"]).copy()
    if len(df_bt) < 10:
        return None, "バックテストに必要な十分なデータがありません。"
        
    ai_cash = initial_capital
    ai_shares = 0
    in_pos = False
    
    first_c = float(df_bt.iloc[0]["Close"])
    bh_shares = int(initial_capital // first_c)
    bh_cash = initial_capital - (bh_shares * first_c)
    
    history = []
    trade_cnt = 0
    win_cnt = 0
    last_buy = 0.0
    
    for date, row in df_bt.iterrows():
        c = float(row["Close"])
        sma = float(row["SMA20"])
        rsi = float(row["RSI"])
        
        buy_sig = (rsi < 42) and (c > sma)
        sell_sig = (rsi > 68) or (c < sma)
        
        if not in_pos and buy_sig and ai_cash >= c:
            ai_shares = int(ai_cash // c)
            ai_cash -= ai_shares * c
            in_pos = True
            last_buy = c
            trade_cnt += 1
        elif in_pos and sell_sig:
            if c > last_buy: win_cnt += 1
            ai_cash += ai_shares * c
            ai_shares = 0
            in_pos = False
            trade_cnt += 1
            
        history.append({
            "Date": date,
            "Close": c,
            "AI_Equity": ai_cash + (ai_shares * c),
            "BH_Equity": bh_cash + (bh_shares * c)
        })
        
    df_res = pd.DataFrame(history).set_index("Date")
    final_ai = float(df_res.iloc[-1]["AI_Equity"])
    final_bh = float(df_res.iloc[-1]["BH_Equity"])
    
    stats = {
        "final_ai": final_ai,
        "final_bh": final_bh,
        "diff": final_ai - final_bh,
        "ai_return": ((final_ai - initial_capital) / initial_capital) * 100.0,
        "bh_return": ((final_bh - initial_capital) / initial_capital) * 100.0,
        "trades": trade_cnt,
        "win_rate": (win_cnt / (trade_cnt // 2)) * 100.0 if (trade_cnt // 2) > 0 else 0.0
    }
    return df_res, stats

# ==============================================================================
# 9. サイドバーUI
# ==============================================================================
with st.sidebar:
    st.markdown("### 🎓 総合探究研究テーマ")
    st.caption("ローカル環境（GPU+Ollama）による株式取引判断および実用性の検証")
    st.divider()
    
    st.header("⚡ 自律運用モード (Auto-Pilot)")
    auto_pilot_enabled = st.toggle("🔴 自動巡回・自動取引モード", value=False, help="ONにすると、指定周期で最新ニュース収集、銘柄おすすめスキャン、自動売買を全自動で自律実行します。")
    refresh_interval = st.selectbox(
        "巡回間隔",
        options=[30, 60, 180, 300],
        format_func=lambda x: f"{x}秒 ({x//60}分)" if x >= 60 else f"{x}秒",
        index=1,
        help="PCを放置して運用する場合は、GPU負荷やAPI制限を避けるため1分以上を推奨します。"
    )
    if auto_pilot_enabled:
        st.caption("⚠️ **放置運用の注意**: Windowsの自動スリープを「なし」に設定してください。")
    
    st.divider()
    st.header("🤖 ローカルAI設定 (GPU)")
    installed_models = get_ollama_installed_models()
    if installed_models:
        default_idx = 0
        for i, m in enumerate(installed_models):
            if "gemma" in m.lower() or "llama" in m.lower():
                default_idx = i
                break
        ollama_model = st.selectbox("Ollamaモデル", options=installed_models, index=default_idx)
    else:
        ollama_model = st.text_input("Ollamaモデル名", value="gemma4:latest")
        
    st.divider()
    st.header("☁️ クラウドAI設定")
    cloud_provider = st.selectbox(
        "クラウドAIプロバイダ",
        options=["シミュレーション (無料・APIキー不要)", "Google Gemini API", "OpenAI API"],
        index=0
    )
    cloud_api_key = ""
    if cloud_provider != "シミュレーション (無料・APIキー不要)":
        cloud_api_key = st.text_input("API Key", type="password", placeholder="AIキーを入力...")
        
    st.divider()
    st.header("🔍 個別分析設定")
    ticker_input = st.text_input("個別分析銘柄コード", value="7203.T")
    period_days = st.slider("分析期間 (日)", min_value=30, max_value=180, value=90, step=15)

# ==============================================================================
# 10. メインダッシュボード & タブ構成
# ==============================================================================
st.markdown('<div class="main-title">📈 金融AI分析 & 自動売買自律検証プラットフォーム</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-title">エッジAI（GPU + Ollama）とクラウドAIの判断比較、リアルタイムニュースRAG、および全自動おすすめ銘柄取引</div>', unsafe_allow_html=True)

# 自律運用モード（Auto-Pilot）のヘッダー表示
if auto_pilot_enabled:
    st.markdown(f"""
    <div class="autopilot-box">
        <strong>⚡ 自律運用モード (Auto-Pilot) 稼働中:</strong> {refresh_interval}秒ごとに最新ニュースのスクレイピング、全銘柄のAIおすすめスキャン、自動ポートフォリオ取引を実行しています。
    </div>
    """, unsafe_allow_html=True)

tab_rec, tab_xai, tab_bt, tab_news = st.tabs([
    "🎯 自動おすすめ検索 & 自動売買",
    "🤖 個別AI投資判断 & 比較分析",
    "📈 過去バックテスト",
    "📰 ニュース自動収集 & DB管理 (RAG)"
])

# ------------------------------------------------------------------------------
# タブ1: 自動おすすめ検索 & 自動売買 (Auto-Trading)
# ------------------------------------------------------------------------------
with tab_rec:
    st.subheader("🎯 yfinance銘柄 自動おすすめ検索 & ポートフォリオ取引")
    st.caption("主要銘柄群のテクニカル指標とリアルタイムニュースを高速解析し、AIスコアに基づく売買判断と資産シミュレーションを行います。")
    
    col_act1, col_act2 = st.columns([1, 1])
    with col_act1:
        if st.button("🔍 今すぐ全銘柄をスクリーニング (おすすめ検索)", type="primary", use_container_width=True):
            st.rerun()
    with col_act2:
        if st.button("⚡ おすすめ結果に従って自動売買を実行", use_container_width=True):
            with st.spinner("AIおすすめ判定に従って自動売買を実行中..."):
                df_recs = scan_recommended_stocks()
                logs = execute_auto_trading(df_recs)
                if logs:
                    for l in logs:
                        st.success(l)
                else:
                    st.info("現在の条件では新規購入・売却対象はありませんでした（ポジションを維持します）。")
            st.rerun()

    # スクリーニング実行
    with st.spinner("主要銘柄の株価・指標・ニュースを自動解析中..."):
        df_recs = scan_recommended_stocks()

    # 上部メトリクス: 仮想ポートフォリオ状況
    cash, pos_list, total_assets = get_portfolio_status()
    pl_total = total_assets - 1000000.0
    pl_total_pct = (pl_total / 1000000.0) * 100.0
    
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("総資産評価額", f"{total_assets:,.0f} 円", f"{pl_total_pct:+.2f}%")
    m2.metric("現金残高", f"{cash:,.0f} 円")
    m3.metric("保有株式評価額", f"{(total_assets - cash):,.0f} 円")
    m4.metric("累積損益 (初期100万円)", f"{pl_total:+,.0f} 円", f"{pl_total_pct:+.2f}%")
    
    st.markdown("#### 🏆 本日のAIおすすめ銘柄ランキング (買い・売りシグナル)")
    if df_recs is not None and not df_recs.empty:
        # スタイル付きテーブル用フォーマット
        display_df = df_recs[["ticker", "name", "market", "price", "change_pct", "rsi", "sma_diff_pct", "score", "action", "reason"]].copy()
        display_df.columns = ["銘柄コード", "銘柄名", "市場", "現在値", "前日比(%)", "RSI(14)", "SMA乖離(%)", "AIスコア", "推奨判定", "主な判定根拠"]
        st.dataframe(display_df, use_container_width=True, height=310)
    else:
        st.warning("銘柄データを取得できませんでした。")
        
    st.divider()
    col_pos, col_hist = st.columns([1.1, 0.9])
    with col_pos:
        st.markdown("#### 💼 現在の保有ポートフォリオ")
        if pos_list:
            pos_df = pd.DataFrame(pos_list)
            pos_df.columns = ["銘柄", "保有株数", "平均買付値", "現在値", "評価額", "評価損益", "損益率(%)"]
            st.dataframe(pos_df, use_container_width=True)
        else:
            st.info("現在保有している銘柄はありません。「自動売買を実行」するとおすすめ銘柄を購入します。")
            
    with col_hist:
        st.markdown("#### 📝 自動売買約定履歴 (trade_history)")
        conn = get_db_connection()
        trades_df = pd.read_sql_query("SELECT timestamp, ticker, action, shares, price, total_amount, reason FROM trade_history ORDER BY id DESC LIMIT 10;", conn)
        conn.close()
        if not trades_df.empty:
            st.dataframe(trades_df, use_container_width=True, height=220)
        else:
            st.caption("まだ自動売買の取引履歴はありません。")

# ------------------------------------------------------------------------------
# タブ2: 個別AI投資判断 & 比較分析 (XAI)
# ------------------------------------------------------------------------------
with tab_xai:
    with st.expander("💡 クラウドAIの導入方法・仕組みについて知る"):
        st.markdown("""
        **【クラウドAIとは？】**
        Googleの**Gemini**やOpenAIの**ChatGPT (GPT-4o)**など、クラウド上の超巨大GPUデータセンターで動作するAIです。
        
        **【導入手順（無料枠あり）】**
        1. **Google Gemini**: [Google AI Studio](https://aistudio.google.com/) にGoogleアカウントでログインし、「Get API Key」をクリックして無料のAPIキーを発行します。
        2. **OpenAI**: [OpenAI Platform](https://platform.openai.com/) でアカウントを作成し、APIキーを取得します。
        3. 左側のサイドバーの「クラウドAI設定」でプロバイダを選択し、発行したAPIキーを貼り付けるだけで、本物のクラウドLLMとの比較実験が即座に可能です。
        ※未入力の場合は「シミュレーション」が自動動作するため、APIキーがなくても全機能をお試しいただけます。
        """)

    df_stock, err = fetch_stock_data(ticker_input, days=period_days)
    rag_context_str, news_list = get_rag_context(ticker_input)
    
    if df_stock is not None and not df_stock.empty:
        latest_row = df_stock.iloc[-1]
        latest_p = float(latest_row["Close"])
        latest_s = float(latest_row["SMA20"]) if pd.notna(latest_row["SMA20"]) else latest_p
        latest_r = float(latest_row["RSI"]) if pd.notna(latest_row["RSI"]) else 50.0
        latest_d = df_stock.index[-1].strftime("%Y-%m-%d")
        
        c_ch, c_rg = st.columns([1.4, 1.0])
        with c_ch:
            st.subheader(f"📊 株価テクニカル指標 ({ticker_input})")
            fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08, row_heights=[0.7, 0.3])
            fig.add_trace(go.Candlestick(x=df_stock.index, open=df_stock["Open"], high=df_stock["High"], low=df_stock["Low"], close=df_stock["Close"], name="株価"), row=1, col=1)
            fig.add_trace(go.Scatter(x=df_stock.index, y=df_stock["SMA20"], mode="lines", name="SMA20", line=dict(color="#F59E0B")), row=1, col=1)
            fig.add_trace(go.Scatter(x=df_stock.index, y=df_stock["RSI"], mode="lines", name="RSI(14)", line=dict(color="#3B82F6")), row=2, col=1)
            fig.add_hline(y=70, line_dash="dash", line_color="#EF4444", row=2, col=1)
            fig.add_hline(y=30, line_dash="dash", line_color="#10B981", row=2, col=1)
            fig.update_layout(
                height=420,
                margin=dict(l=10, r=10, t=25, b=10),
                xaxis_rangeslider_visible=False,
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#888888"),
                legend=dict(bgcolor="rgba(0,0,0,0)")
            )
            st.plotly_chart(fig, use_container_width=True)
            
        with c_rg:
            st.subheader("📰 抽出されたRAGニュース")
            if news_list:
                for n in news_list:
                    st.markdown(f"""
                    <div class="rag-card">
                        <strong>【{n['ticker']}】{n['title']}</strong> ({n['source']})<br>
                        <div class="rag-meta">登録日時: {n['created_at']}</div>
                        <div>{n['content']}</div>
                    </div>
                    """, unsafe_allow_html=True)
            else:
                st.info("ニュースが登録されていません。タブ4で自動スクレイピングを実行してください。")
            st.info(f"💡 現在値: {latest_p:,.1f}円 | SMA20: {latest_s:,.1f}円 | RSI: {latest_r:.1f}")

        st.markdown("---")
        if st.button("🚀 ローカルAI vs クラウドAI 投資判断を実行", type="primary", use_container_width=True):
            st.markdown("### 🔍 説明可能AI (XAI) 分析結果の比較")
            prompt = f"""あなたは金融データアナリストAIです。以下のテクニカル指標と市場ニュースに基づき、銘柄【{ticker_input}】の投資判断を行ってください。
基準日: {latest_d}
現在株価: {latest_p:,.1f}円 / SMA20: {latest_s:,.1f}円 / RSI: {latest_r:.1f}
{rag_context_str}

必ず以下のJSON形式のみを出力してください。
{{
  "action": "BUY" または "SELL" または "HOLD",
  "confidence": 0.00〜1.00の少数,
  "reason": "判断根拠（100字程度の日本語）",
  "tech_score": 0〜100の整数,
  "fund_score": 0〜100の整数,
  "risk_factors": "リスク要因（80字程度の日本語）"
}}"""
            rc1, rc2 = st.columns(2)
            with rc1:
                st.markdown(f"#### 🖥️ ローカルAI ({ollama_model})")
                with st.spinner("ローカルGPUで推論中..."):
                    l_res = query_ollama(ollama_model, prompt)
                if l_res.get("status") == "success":
                    st.markdown(f'<span class="badge-{l_res["action"].lower()}">判定: {l_res["action"]}</span>', unsafe_allow_html=True)
                    st.write(f"確信度: {l_res['confidence']*100:.1f}%")
                    st.progress(l_res["confidence"])
                    st.metric("テクニカル / ファンダメンタル", f"{l_res['tech_score']}点 / {l_res['fund_score']}点")
                    st.write(f"**根拠:** {l_res['reason']}")
                    st.warning(f"**リスク:** {l_res['risk_factors']}")
                else:
                    st.error(l_res.get("message"))
                    
            with rc2:
                st.markdown(f"#### ☁️ クラウドAI ({cloud_provider})")
                with st.spinner("クラウド推論を実行中..."):
                    c_res = query_cloud_ai(cloud_provider, cloud_api_key, prompt, latest_p, latest_s, latest_r, rag_context_str)
                if c_res.get("status") == "success":
                    st.markdown(f'<span class="badge-{c_res["action"].lower()}">判定: {c_res["action"]}</span>', unsafe_allow_html=True)
                    st.write(f"確信度: {c_res['confidence']*100:.1f}%")
                    st.progress(c_res["confidence"])
                    st.metric("テクニカル / ファンダメンタル", f"{c_res['tech_score']}点 / {c_res['fund_score']}点")
                    st.write(f"**根拠:** {c_res['reason']}")
                    st.warning(f"**リスク:** {c_res['risk_factors']}")
                    
            # ログ保存
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO logs (ticker, local_action, local_confidence, cloud_action, cloud_confidence) VALUES (?, ?, ?, ?, ?);",
                (ticker_input, l_res.get("action", "ERR"), float(l_res.get("confidence", 0)), c_res.get("action", "ERR"), float(c_res.get("confidence", 0)))
            )
            conn.commit()
            conn.close()
            st.success("両AIの判定ログをデータベースに記録しました。")
    else:
        st.error(err)

# ------------------------------------------------------------------------------
# タブ3: 過去バックテスト
# ------------------------------------------------------------------------------
with tab_bt:
    st.subheader(f"📈 過去検証 (バックテスト): AI売買戦略 vs 単純保有 ({ticker_input})")
    if df_stock is not None and not df_stock.empty:
        df_bt, stats = run_backtest(df_stock, initial_capital=1000000.0)
        if df_bt is not None:
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("AI戦略 最終資産", f"{stats['final_ai']:,.0f} 円", f"{stats['ai_return']:+.2f}%")
            m2.metric("単純保有 最終資産", f"{stats['final_bh']:,.0f} 円", f"{stats['bh_return']:+.2f}%")
            m3.metric("超過損益 (差額)", f"{stats['diff']:+,.0f} 円")
            m4.metric("取引回数 / 勝率", f"{stats['trades']} 回", f"勝率: {stats['win_rate']:.1f}%")
            
            fig_eq = go.Figure()
            fig_eq.add_trace(go.Scatter(x=df_bt.index, y=df_bt["AI_Equity"], mode="lines", name="AIアクティブ売買戦略", line=dict(color="#2563EB", width=2.5)))
            fig_eq.add_trace(go.Scatter(x=df_bt.index, y=df_bt["BH_Equity"], mode="lines", name="単純保有 (Buy & Hold)", line=dict(color="#94A3B8", width=2, dash="dot")))
            fig_eq.update_layout(
                height=420,
                xaxis_title="日付",
                yaxis_title="資産額 (円)",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#888888"),
                legend=dict(bgcolor="rgba(0,0,0,0)")
            )
            st.plotly_chart(fig_eq, use_container_width=True)

# ------------------------------------------------------------------------------
# タブ4: ニュース自動収集 & DB管理 (RAG)
# ------------------------------------------------------------------------------
with tab_news:
    st.subheader("📰 ニュース自動収集 (スクレイピング) & RAGデータベース管理")
    
    col_sc1, col_sc2 = st.columns([1.2, 1.8])
    with col_sc1:
        st.markdown("#### 🌐 リアルタイム自動スクレイピング")
        st.write("Google News RSS（日本市場・主要企業）および yfinance API から最新のニュースを一括スクレイピングし、SQLiteに保存します。")
        if st.button("🚀 今すぐ最新市場ニュースを自動スクレイピング", type="primary", use_container_width=True):
            with st.spinner("ウェブから市場ニュースを自動巡回スクレイピング中..."):
                cnt = scrape_market_news(max_items=40)
                st.success(f"スクレイピング完了: 新たに {cnt} 件の最新ニュースをDBに格納しました！")
                st.rerun()
                
        st.divider()
        st.markdown("#### ➕ ニュース手動追加")
        with st.form("manual_news_form", clear_on_submit=True):
            m_ticker = st.text_input("銘柄コード (または 'GLOBAL')", value="7203.T")
            m_title = st.text_input("ニュース見出し")
            m_content = st.text_area("本文 / 要約", height=100)
            if st.form_submit_button("手動登録"):
                if m_title and m_content:
                    conn = get_db_connection()
                    conn.cursor().execute("INSERT OR IGNORE INTO news (ticker, title, content, source) VALUES (?, ?, ?, 'MANUAL');", (m_ticker.upper(), m_title, m_content))
                    conn.commit()
                    conn.close()
                    st.success("手動ニュースを登録しました！")
                    st.rerun()
                    
    with col_sc2:
        st.markdown("#### 📚 SQLiteデータベース蓄積ニュース一覧 (newsテーブル)")
        conn = get_db_connection()
        all_news_df = pd.read_sql_query("SELECT id, ticker, title, source, created_at FROM news ORDER BY id DESC;", conn)
        conn.close()
        st.caption(f"現在のDB保存総数: {len(all_news_df)} 件")
        st.dataframe(all_news_df, use_container_width=True, height=450)

# ==============================================================================
# 11. 自律運用モード (Auto-Pilot) の自動ループ処理
# ==============================================================================
if auto_pilot_enabled:
    # サイクルごとに自動スクレイピングと自動売買を実行
    time.sleep(1)
    # 進捗バーで次回更新カウントダウンを表示
    progress_bar = st.progress(0)
    status_text = st.empty()
    for s in range(refresh_interval):
        status_text.text(f"次回自動スキャンまで: {refresh_interval - s} 秒...")
        progress_bar.progress((s + 1) / refresh_interval)
        time.sleep(1)
        
    # バックグラウンド自動処理
    scrape_market_news(max_items=20)
    df_auto_rec = scan_recommended_stocks()
    execute_auto_trading(df_auto_rec)
    st.rerun()
