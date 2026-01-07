# mt5_auto_connector.py - Automatic MT5 Connection (No Credentials Needed)
import MetaTrader5 as mt5
import pandas as pd
import numpy as np
from datetime import datetime
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class MT5AutoConnector:
    """
    Connects to MT5 without credentials - Uses already logged-in terminal
    
    REQUIREMENTS:
    1. MT5 terminal must be running
    2. You must be logged into your account in MT5
    3. Python will connect to the active session
    """
    
    def __init__(self, config):
        self.config = config
        self.connected = False
        self.symbol = config['trading']['symbol']
        self.magic_number = config['execution']['magic_number']
        
    def connect(self):
        """
        Connect to already-running MT5 terminal
        NO login/password needed!
        """
        try:
            logger.info("🔌 Connecting to MT5 terminal...")
            
            # Method 1: Simple initialize (connects to active MT5)
            if not mt5.initialize():
                logger.error(f"❌ MT5 initialization failed: {mt5.last_error()}")
                return False
            
            # Check if we're connected
            account_info = mt5.account_info()
            if account_info is None:
                logger.error("❌ Not logged into any MT5 account")
                logger.error("👉 Please login to MT5 manually first!")
                mt5.shutdown()
                return False
            
            # Success!
            logger.info("=" * 60)
            logger.info("✅ CONNECTED TO MT5!")
            logger.info("=" * 60)
            logger.info(f"📊 Account: {account_info.login}")
            logger.info(f"💰 Balance: ${account_info.balance:.2f}")
            logger.info(f"💵 Equity: ${account_info.equity:.2f}")
            logger.info(f"🏦 Server: {account_info.server}")
            logger.info(f"🏢 Broker: {account_info.company}")
            logger.info(f"💱 Currency: {account_info.currency}")
            logger.info(f"📈 Leverage: 1:{account_info.leverage}")
            logger.info("=" * 60)
            
            # Check symbol availability
            symbol_info = mt5.symbol_info(self.symbol)
            if symbol_info is None:
                logger.error(f"❌ Symbol {self.symbol} not found")
                return False
            
            # Enable symbol
            if not symbol_info.visible:
                if not mt5.symbol_select(self.symbol, True):
                    logger.error(f"❌ Failed to select {self.symbol}")
                    return False
            
            logger.info(f"✅ Symbol {self.symbol} ready")
            logger.info(f"   📊 Bid: {symbol_info.bid:.5f}")
            logger.info(f"   📊 Ask: {symbol_info.ask:.5f}")
            logger.info(f"   📏 Spread: {symbol_info.spread} points ({(symbol_info.ask - symbol_info.bid) * 10000:.2f} pips)")
            logger.info(f"   📦 Contract Size: {symbol_info.trade_contract_size}")
            logger.info("=" * 60)
            
            self.connected = True
            return True
            
        except Exception as e:
            logger.error(f"❌ Connection error: {e}")
            return False
    
    def connect_with_path(self, terminal_path=None):
        """
        Connect to specific MT5 terminal path
        Still no login needed if MT5 is logged in
        """
        try:
            logger.info("🔌 Connecting to MT5 terminal...")
            
            # Use custom path if provided
            if terminal_path:
                if not mt5.initialize(path=terminal_path):
                    logger.error(f"❌ Failed to initialize MT5 at: {terminal_path}")
                    return False
            else:
                # Auto-detect MT5
                if not mt5.initialize():
                    logger.error(f"❌ MT5 initialization failed: {mt5.last_error()}")
                    return False
            
            # Verify connection
            account_info = mt5.account_info()
            if account_info is None:
                logger.error("❌ Not logged into any MT5 account")
                logger.error("👉 Please login to MT5 manually first!")
                mt5.shutdown()
                return False
            
            logger.info(f"✅ Connected to account: {account_info.login}")
            self.connected = True
            return True
            
        except Exception as e:
            logger.error(f"❌ Connection error: {e}")
            return False
    
    def disconnect(self):
        """Disconnect from MT5"""
        mt5.shutdown()
        self.connected = False
        logger.info("✅ MT5 disconnected")
    
    def get_tick(self):
        """Get latest tick data for symbol"""
        try:
            tick = mt5.symbol_info_tick(self.symbol)
            if tick is None:
                return None
            
            return {
                'time': datetime.fromtimestamp(tick.time),
                'bid': tick.bid,
                'ask': tick.ask,
                'last': tick.last,
                'volume': tick.volume,
                'spread': tick.ask - tick.bid,
                'spread_points': (tick.ask - tick.bid) * 10000
            }
        except Exception as e:
            logger.error(f"Error getting tick: {e}")
            return None
    
    def get_ticks(self, count=1000):
        """Get historical tick data"""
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
        """Get OHLC bar data"""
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
                'currency': info.currency,
                'server': info.server,
                'company': info.company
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
        """Calculate pip value for position size"""
        symbol_info = self.get_symbol_info()
        if symbol_info:
            pip_value = lots * symbol_info['trade_contract_size'] * 0.01
            return pip_value
        return None


# Quick test function
def test_connection():
    """Test MT5 auto-connection"""
    print("🔌 Testing MT5 Auto-Connection...")
    print("⚠️ Make sure MT5 is running and you're logged in!")
    print()
    
    config = {
        'trading': {'symbol': 'XAUUSD'},
        'execution': {'magic_number': 888888}
    }
    
    connector = MT5AutoConnector(config)
    
    if connector.connect():
        print("✅ SUCCESS! Bot can now trade automatically!")
        
        # Get some data
        tick = connector.get_tick()
        if tick:
            print(f"\n📊 Current XAUUSD Price:")
            print(f"   Bid: {tick['bid']:.5f}")
            print(f"   Ask: {tick['ask']:.5f}")
            print(f"   Spread: {tick['spread_points']:.2f} pips")
        
        connector.disconnect()
    else:
        print("❌ FAILED! Please login to MT5 manually first!")


if __name__ == "__main__":
    test_connection()
