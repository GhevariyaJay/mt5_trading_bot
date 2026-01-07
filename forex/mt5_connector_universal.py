# mt5_connector_universal.py - Universal MT5 Connector for Forex/Gold/Indices
import MetaTrader5 as mt5
import pandas as pd
from datetime import datetime
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class MT5ConnectorUniversal:
    def __init__(self, config):
        self.config = config
        self.connected = False
        self.symbol = config['trading']['symbol']
        self.magic_number = config['execution']['magic_number']
        self.symbol_info_cache = None
        
    def connect(self):
        """Connect to MT5 (auto-detects already logged in session)"""
        try:
            logger.info("🔌 Connecting to MT5 terminal...")
            
            if not mt5.initialize():
                logger.error(f"❌ MT5 initialization failed: {mt5.last_error()}")
                logger.error("👉 Make sure MT5 is running and you're logged in!")
                return False
            
            # Check connection
            account_info = mt5.account_info()
            if account_info is None:
                logger.error("❌ Not logged into MT5")
                logger.error("👉 Please login to MT5 manually first!")
                mt5.shutdown()
                return False
            
            logger.info("=" * 60)
            logger.info("✅ CONNECTED TO MT5!")
            logger.info(f"📊 Account: {account_info.login}")
            logger.info(f"💰 Balance: ${account_info.balance:.2f}")
            logger.info(f"💵 Equity: ${account_info.equity:.2f}")
            logger.info(f"🏦 Server: {account_info.server}")
            logger.info("=" * 60)
            
            # Enable symbol
            symbol_info = mt5.symbol_info(self.symbol)
            if symbol_info is None:
                logger.error(f"❌ Symbol {self.symbol} not found")
                return False
            
            if not symbol_info.visible:
                if not mt5.symbol_select(self.symbol, True):
                    logger.error(f"❌ Failed to select {self.symbol}")
                    return False
            
            # Cache symbol info
            self.symbol_info_cache = symbol_info
            
            # Auto-detect symbol type
            digits = symbol_info.digits
            pip_multiplier = self._get_pip_multiplier(digits)
            spread_pips = (symbol_info.ask - symbol_info.bid) * pip_multiplier
            
            logger.info(f"✅ Symbol {self.symbol} ready")
            logger.info(f"   📊 Bid: {symbol_info.bid:.{digits}f}")
            logger.info(f"   📊 Ask: {symbol_info.ask:.{digits}f}")
            logger.info(f"   📏 Spread: {spread_pips:.1f} pips")
            logger.info(f"   📦 Contract Size: {symbol_info.trade_contract_size}")
            logger.info(f"   🔢 Digits: {symbol_info.digits}")
            logger.info(f"   💱 Type: {self._detect_symbol_type(self.symbol)}")
            logger.info("=" * 60)
            
            self.connected = True
            return True
            
        except Exception as e:
            logger.error(f"❌ Connection error: {e}")
            return False
    
    def _get_pip_multiplier(self, digits):
        """Get pip multiplier based on digits"""
        if digits == 3 or digits == 5:  # Forex: JPY pairs (3) or others (5)
            return 10 ** (digits - 1)
        elif digits == 2:  # Gold/Silver
            return 100
        else:
            return 10 ** digits
    
    def _detect_symbol_type(self, symbol):
        """Detect symbol type"""
        if 'XAU' in symbol or 'GOLD' in symbol:
            return 'Gold'
        elif 'XAG' in symbol or 'SILVER' in symbol:
            return 'Silver'
        elif 'JPY' in symbol:
            return 'Forex (JPY)'
        elif any(curr in symbol for curr in ['USD', 'EUR', 'GBP', 'AUD', 'CAD', 'CHF', 'NZD']):
            return 'Forex (Major)'
        else:
            return 'Other'
    
    def disconnect(self):
        mt5.shutdown()
        self.connected = False
        logger.info("✅ MT5 disconnected")
    
    def get_tick(self):
        """Get latest tick with pip calculation"""
        try:
            tick = mt5.symbol_info_tick(self.symbol)
            if tick is None:
                return None
            
            symbol_info = self.symbol_info_cache or mt5.symbol_info(self.symbol)
            digits = symbol_info.digits
            pip_multiplier = self._get_pip_multiplier(digits)
            spread_pips = (tick.ask - tick.bid) * pip_multiplier
            
            return {
                'time': datetime.fromtimestamp(tick.time),
                'bid': tick.bid,
                'ask': tick.ask,
                'last': tick.last,
                'volume': tick.volume,
                'spread': tick.ask - tick.bid,
                'spread_pips': spread_pips,
                'digits': digits
            }
        except Exception as e:
            logger.error(f"Error getting tick: {e}")
            return None
    
    def get_ticks(self, count=1000):
        """Get historical ticks"""
        try:
            ticks = mt5.copy_ticks_from(self.symbol, datetime.now(), count, mt5.COPY_TICKS_ALL)
            if ticks is None or len(ticks) == 0:
                return None
            
            df = pd.DataFrame(ticks)
            df['time'] = pd.to_datetime(df['time'], unit='s')
            df['spread'] = df['ask'] - df['bid']
            return df
        except Exception as e:
            logger.error(f"Error getting ticks: {e}")
            return None
    
    def get_bars(self, timeframe=mt5.TIMEFRAME_M1, count=1000):
        """Get OHLC bars"""
        try:
            rates = mt5.copy_rates_from_pos(self.symbol, timeframe, 0, count)
            if rates is None or len(rates) == 0:
                return None
            
            df = pd.DataFrame(rates)
            df['time'] = pd.to_datetime(df['time'], unit='s')
            return df
        except Exception as e:
            logger.error(f"Error getting bars: {e}")
            return None
    
    def get_account_info(self):
        """Get account information"""
        try:
            info = mt5.account_info()
            if info is None:
                return None
            
            return {
                'login': info.login,
                'balance': info.balance,
                'equity': info.equity,
                'margin': info.margin,
                'free_margin': info.margin_free,
                'margin_level': info.margin_level,
                'profit': info.profit,
                'leverage': info.leverage,
                'currency': info.currency
            }
        except Exception as e:
            logger.error(f"Error getting account info: {e}")
            return None
    
    def get_positions(self):
        """Get all open positions"""
        try:
            positions = mt5.positions_get(symbol=self.symbol)
            if positions is None:
                return []
            
            return [{
                'ticket': pos.ticket,
                'symbol': pos.symbol,
                'type': 'BUY' if pos.type == mt5.ORDER_TYPE_BUY else 'SELL',
                'volume': pos.volume,
                'price_open': pos.price_open,
                'price_current': pos.price_current,
                'sl': pos.sl,
                'tp': pos.tp,
                'profit': pos.profit,
                'magic': pos.magic,
                'comment': pos.comment,
                'time': datetime.fromtimestamp(pos.time)
            } for pos in positions if pos.magic == self.magic_number]
            
        except Exception as e:
            logger.error(f"Error getting positions: {e}")
            return []
    
    def get_symbol_info(self):
        """Get detailed symbol information"""
        try:
            info = mt5.symbol_info(self.symbol)
            if info is None:
                return None
            
            return {
                'symbol': info.name,
                'bid': info.bid,
                'ask': info.ask,
                'last': info.last,
                'spread': info.spread,
                'digits': info.digits,
                'point': info.point,
                'trade_contract_size': info.trade_contract_size,
                'volume_min': info.volume_min,
                'volume_max': info.volume_max,
                'volume_step': info.volume_step,
                'trade_tick_size': info.trade_tick_size,
                'trade_tick_value': info.trade_tick_value,
                'swap_long': info.swap_long,
                'swap_short': info.swap_short
            }
        except Exception as e:
            logger.error(f"Error getting symbol info: {e}")
            return None
    
    def calculate_pip_value(self, lots=1.0):
        """Calculate pip value for position"""
        symbol_info = self.get_symbol_info()
        if symbol_info:
            # For forex: 1 pip = (contract_size * lots * 0.0001)
            digits = symbol_info['digits']
            if digits == 5 or digits == 3:  # Forex
                pip_value = lots * symbol_info['trade_contract_size'] * (0.01 if digits == 3 else 0.0001)
            else:  # Gold/Other
                pip_value = lots * symbol_info['trade_contract_size'] * 0.01
            return pip_value
        return None
