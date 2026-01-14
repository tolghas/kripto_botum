import streamlit as st
import ccxt
import pandas as pd
import time
import datetime
import numpy as np

# ==========================================
# 🔐 GÜVENLİK AYARLARI 
# ==========================================
try:
    API_KEY = st.secrets["binance"]["api_key"]
    SECRET_KEY = st.secrets["binance"]["api_secret"]
except:
    st.error("Lütfen .streamlit/secrets.toml dosyasını kontrol et!")
    st.stop()

# ==========================================

# --- AYARLAR (SCALPING MODU) ---
TIMEFRAME = '1m'         # 1 Dakikalık Grafik
STOP_LOSS_ORANI = 0.01   # %1 Zarar ederse sat
KAR_AL_ORANI = 0.007     # %0.7 Kâr görünce sat
SYMBOL = "DOGE/USDT"     # İşlem yapılacak coin

# Streamlit Başlığı
st.set_page_config(page_title="Kripto Botu", page_icon="🤖")
st.title(f"🤖 {SYMBOL} Scalping Botu")
st.caption(f"Hedefler: Kâr %{KAR_AL_ORANI*100} | Stop %{STOP_LOSS_ORANI*100}")

log_area = st.empty() # Logların akacağı yer

# Borsa Bağlantısı
exchange = ccxt.binance({
    'apiKey': API_KEY,
    'secret': SECRET_KEY,
    'enableRateLimit': True,
    'options': {'defaultType': 'spot'} 
})

# --- ANALİZ FONKSİYONLARI ---
def bollinger_bands(df, window=20, num_std=2):
    df['sma'] = df['close'].rolling(window=window).mean()
    df['std'] = df['close'].rolling(window=window).std()
    df['bollinger_up'] = df['sma'] + (df['std'] * num_std)
    df['bollinger_low'] = df['sma'] - (df['std'] * num_std)
    return df

def rsi_hesapla(df, period=14):
    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))

# Bakiye Kontrolü
def bakiye_kontrol(symbol):
    try:
        balance = exchange.fetch_balance()
        usdt_balance = balance['total']['USDT']
        coin_name = symbol.split('/')[0] # DOGE/USDT -> DOGE
        coin_balance = balance['total'].get(coin_name, 0)
        return usdt_balance, coin_balance
    except:
        return 0, 0

# ==========================================
# 🚀 AKILLI BAŞLANGIÇ (SMART START)
# ==========================================
st.write("--- SİSTEM KONTROLÜ YAPILIYOR ---")

# 1. Cüzdan ve Fiyat Verisini Al
usdt_var, coin_var = bakiye_kontrol(SYMBOL)
ticker = exchange.fetch_ticker(SYMBOL)
anlik_fiyat_start = ticker['last']
elindeki_malin_degeri = coin_var * anlik_fiyat_start

# 2. Karar Ver: İçeride miyiz, Dışarıda mı?
if elindeki_malin_degeri > 2.0: # Eğer 2 dolardan fazla mal varsa
    in_position = True
    alis_fiyati = anlik_fiyat_start # DİKKAT: Robot maliyeti şu anki fiyat kabul eder!
    alinan_miktar = coin_var
    st.info(f"✅ Cüzdanda {coin_var:.2f} adet {SYMBOL} bulundu. SATIŞ MODUNDA BAŞLANIYOR.")
    st.write(f"Başlangıç Kabul Edilen Maliyet: {alis_fiyati}")
else:
    in_position = False
    alis_fiyati = 0
    alinan_miktar = 0
    st.info(f"ℹ️ Cüzdan boş (veya bakiye az). ALIM MODUNDA BAŞLANIYOR.")

# ==========================================
# 🔄 ANA DÖNGÜ
# ==========================================
while True:
    try:
        # Son Verileri Çek
        bars = exchange.fetch_ohlcv(SYMBOL, timeframe=TIMEFRAME, limit=50)
        df = pd.DataFrame(bars, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        
        # Hesaplamalar
        df = bollinger_bands(df)
        df['rsi'] = rsi_hesapla(df)
        
        current_price = df['close'].iloc[-1]
        low_band = df['bollinger_low'].iloc[-1]
        up_band = df['bollinger_up'].iloc[-1]
        rsi = df['rsi'].iloc[-1]
        
        now = datetime.datetime.now().strftime("%H:%M:%S")
        
        # Ekrana Yazdır (Anlık Durum)
        with log_area.container():
            col1, col2, col3 = st.columns(3)
            col1.metric("Fiyat", f"{current_price}")
            col2.metric("RSI", f"{rsi:.1f}")
            
            # Eğer pozisyondaysak Kâr/Zarar durumunu göster
            if in_position:
                kar_zarar_yuzde = ((current_price - alis_fiyati) / alis_fiyati) * 100
                col3.metric("Kâr/Zarar", f"%{kar_zarar_yuzde:.2f}", delta_color="normal")
            else:
                col3.write("Alım Bekleniyor...")

            st.write(f"[{now}] Alt Bant: {low_band:.5f} | Üst Bant: {up_band:.5f}")

        # --- ALIM ALGORİTMASI ---
        if not in_position:
            # RSI < 35 VE Fiyat Alt Banda Yakınsa
            if rsi < 35 and current_price <= (low_band * 1.002):
                
                usdt_var, _ = bakiye_kontrol(SYMBOL)
                harcanacak_usdt = usdt_var * 0.98 

                if harcanacak_usdt > 5.1: 
                    miktar = harcanacak_usdt / current_price
                    order = exchange.create_market_buy_order(SYMBOL, miktar)
                    
                    alis_fiyati = current_price
                    alinan_miktar = order['amount']
                    in_position = True
                    
                    st.success(f"🚀 ALIM YAPILDI! Fiyat: {alis_fiyati} | Adet: {alinan_miktar}")
                else:
                    st.warning(f"⚠️ Sinyal var ama bakiye yetersiz! (Mevcut: {usdt_var:.2f} $)")

        # --- SATIŞ ALGORİTMASI ---
        elif in_position:
            # 1. STOP LOSS (Zarar Kes)
            if current_price <= (alis_fiyati * (1 - STOP_LOSS_ORANI)):
                exchange.create_market_sell_order(SYMBOL, alinan_miktar)
                in_position = False
                st.error(f"🛑 STOP-LOSS! Zararına Satıldı. (Fiyat: {current_price})")
            
            # 2. KÂR AL (Hedef veya Bollinger Tepesi)
            elif current_price >= up_band or current_price >= (alis_fiyati * (1 + KAR_AL_ORANI)):
                exchange.create_market_sell_order(SYMBOL, alinan_miktar)
                in_position = False
                st.balloons() 
                st.success(f"💰 KÂRLI SATIŞ! Hedefe ulaşıldı. (Fiyat: {current_price})")

        time.sleep(10) # 10 saniye bekle

    except Exception as e:
        st.error(f"Hata: {e}")
        time.sleep(5)