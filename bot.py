"""
Bot Trading Syariah — Railway Deployment
Berjalan 24/7 di server Railway, notifikasi via Gmail
"""

import os
import time
import smtplib
import logging
import pandas as pd
import yfinance as yf
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce

# ─────────────────────────────────────────────
#  KONFIGURASI — diambil dari Environment Variables
#  (diisi di dashboard Railway, bukan di sini)
# ─────────────────────────────────────────────

API_KEY        = os.environ.get('ALPACA_API_KEY')
API_SECRET     = os.environ.get('ALPACA_API_SECRET')
PAPER_MODE     = os.environ.get('PAPER_MODE', 'true').lower() == 'true'
GMAIL_PENGIRIM = os.environ.get('GMAIL_PENGIRIM')
GMAIL_PASSWORD = os.environ.get('GMAIL_PASSWORD')
GMAIL_PENERIMA = os.environ.get('GMAIL_PENERIMA')

MA_SHORT   = 20
MA_LONG    = 50
MAX_ALLOC  = 0.10
LOOP_DELAY = 3600  # 1 jam

# ─────────────────────────────────────────────
#  DAFTAR SAHAM
# ─────────────────────────────────────────────

SHARIAH_STOCKS = [
    'AAPL','MSFT','GOOGL','META','NVDA','AMD','QCOM','ADBE','CRM','ORCL',
    'JNJ','PFE','MRK','ABT','TMO','AMGN','GILD','VRTX',
    'AMZN','TSLA','HD','NKE','SBUX','COST','TGT',
    'HON','CAT','NEE','ENPH',
]

HARAM_STOCKS = [
    'JPM','BAC','WFC','C','GS','MS','USB','PNC',
    'BUD','TAP','STZ','MO','PM','BTI',
    'MGM','WYNN','LVS','CZR','PENN',
    'LMT','RTX','NOC','GD','BA',
    'HRL','TSN',
]

# ─────────────────────────────────────────────
#  LOGGING
# ─────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
log = logging.getLogger(__name__)

# ─────────────────────────────────────────────
#  KONEKSI ALPACA
# ─────────────────────────────────────────────

client = TradingClient(API_KEY, API_SECRET, paper=PAPER_MODE)

# ─────────────────────────────────────────────
#  FUNGSI
# ─────────────────────────────────────────────

def is_halal(symbol):
    if symbol in HARAM_STOCKS:
        log.warning(f'HARAM: {symbol} dilewati.')
        return False
    if symbol not in SHARIAH_STOCKS:
        log.warning(f'TIDAK TERDAFTAR: {symbol} dilewati.')
        return False
    return True

def get_price_data(symbol, period='6mo'):
    try:
        df = yf.download(symbol, period=period, interval='1d',
                         progress=False, auto_adjust=True)
        if df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df
    except Exception as e:
        log.error(f'Gagal ambil data {symbol}: {e}')
        return None

def calculate_signals(df):
    close    = df['Close'].squeeze()
    ma_short = close.rolling(window=MA_SHORT).mean()
    ma_long  = close.rolling(window=MA_LONG).mean()
    signals  = pd.DataFrame({
        'close': close, 'MA_short': ma_short, 'MA_long': ma_long
    }).dropna()
    if len(signals) < 2:
        return {'signal': 'HOLD', 'price': 0, 'ma_short': 0, 'ma_long': 0}
    prev, curr = signals.iloc[-2], signals.iloc[-1]
    if prev['MA_short'] <= prev['MA_long'] and curr['MA_short'] > curr['MA_long']:
        signal = 'BUY'
    elif prev['MA_short'] >= prev['MA_long'] and curr['MA_short'] < curr['MA_long']:
        signal = 'SELL'
    else:
        signal = 'HOLD'
    return {
        'signal':   signal,
        'price':    round(float(curr['close']),    2),
        'ma_short': round(float(curr['MA_short']), 2),
        'ma_long':  round(float(curr['MA_long']),  2),
    }

def get_position(symbol):
    try:    return client.get_open_position(symbol)
    except: return None

def place_buy_order(symbol, price, equity):
    alloc = equity * MAX_ALLOC
    qty   = int(alloc / price)
    if qty < 1:
        log.info(f'BUY {symbol}: Dana tidak cukup.')
        return
    log.info(f'BUY {symbol} | Qty: {qty} | ~${price}')
    try:
        client.submit_order(MarketOrderRequest(
            symbol=symbol, qty=qty,
            side=OrderSide.BUY, time_in_force=TimeInForce.DAY
        ))
        log.info(f'✅ BUY {symbol} berhasil.')
    except Exception as e:
        log.error(f'Gagal BUY {symbol}: {e}')

def place_sell_order(symbol, position):
    qty = int(float(position.qty))
    if qty < 1: return
    log.info(f'SELL {symbol} | Qty: {qty}')
    try:
        client.submit_order(MarketOrderRequest(
            symbol=symbol, qty=qty,
            side=OrderSide.SELL, time_in_force=TimeInForce.DAY
        ))
        log.info(f'✅ SELL {symbol} berhasil.')
    except Exception as e:
        log.error(f'Gagal SELL {symbol}: {e}')

def send_email(symbol, signal, price, ma_short, ma_long):
    if not all([GMAIL_PENGIRIM, GMAIL_PASSWORD, GMAIL_PENERIMA]):
        log.warning('Konfigurasi Gmail tidak lengkap, notifikasi dilewati.')
        return
    emoji  = '📈 BELI' if signal == 'BUY' else '📉 JUAL'
    subjek = f'[Bot Syariah] {emoji}: {symbol} @ ${price}'
    isi    = f"""
☽ SINYAL TRADING SYARIAH

Aksi    : {'📈 BELI (BUY)' if signal == 'BUY' else '📉 JUAL (SELL)'}
Saham   : {symbol}
Harga   : ${price}
MA20    : {ma_short}
MA50    : {ma_long}
Waktu   : {datetime.now().strftime('%d/%m/%Y %H:%M WIB')}

--
Bot Trading Syariah | Alpaca Paper Trading
Filter: DJIM / S&P 500 Shariah
Strategi: MA{MA_SHORT} x MA{MA_LONG} Crossover
    """
    try:
        msg = MIMEMultipart()
        msg['From']    = GMAIL_PENGIRIM
        msg['To']      = GMAIL_PENERIMA
        msg['Subject'] = subjek
        msg.attach(MIMEText(isi, 'plain'))
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as server:
            server.login(GMAIL_PENGIRIM, GMAIL_PASSWORD)
            server.sendmail(GMAIL_PENGIRIM, GMAIL_PENERIMA, msg.as_string())
        log.info(f'📧 Email terkirim: {subjek}')
    except Exception as e:
        log.error(f'Gagal kirim email: {e}')

def is_market_open():
    return client.get_clock().is_open

# ─────────────────────────────────────────────
#  LOOP UTAMA
# ─────────────────────────────────────────────

def run():
    log.info('=' * 50)
    log.info('  ☽ BOT TRADING SYARIAH AKTIF DI RAILWAY')
    log.info(f'  Mode: {"PAPER" if PAPER_MODE else "LIVE"} TRADING')
    log.info('=' * 50)

    while True:
        try:
            if not is_market_open():
                log.info('Pasar US tutup. Menunggu...')
                time.sleep(LOOP_DELAY)
                continue

            account = client.get_account()
            equity  = float(account.equity)
            log.info(f'Equity: ${equity:,.2f}')

            for symbol in SHARIAH_STOCKS:
                if not is_halal(symbol): continue
                df = get_price_data(symbol)
                if df is None: continue
                r        = calculate_signals(df)
                position = get_position(symbol)

                if r['signal'] == 'BUY' and position is None:
                    place_buy_order(symbol, r['price'], equity)
                    send_email(symbol, 'BUY', r['price'], r['ma_short'], r['ma_long'])
                elif r['signal'] == 'SELL' and position is not None:
                    place_sell_order(symbol, position)
                    send_email(symbol, 'SELL', r['price'], r['ma_short'], r['ma_long'])
                else:
                    log.info(f'{symbol}: HOLD')

                time.sleep(0.5)

            log.info(f'Siklus selesai. Menunggu {LOOP_DELAY // 60} menit...')
            time.sleep(LOOP_DELAY)

        except KeyboardInterrupt:
            log.info('Bot dihentikan.')
            break
        except Exception as e:
            log.error(f'Error: {e}')
            time.sleep(60)

if __name__ == '__main__':
    run()
