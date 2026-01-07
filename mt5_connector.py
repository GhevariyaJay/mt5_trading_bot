# mt5_connector.py - MetaTrader 5 API Integration
import MetaTrader5 as mt5
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import logging
import time

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class MT5Connector:
    def __init__(self, config):
        self.config = config
        self.connected = False
        self.symbol = config['trading']['symbol']
        self.magic_number = config['execution']['magic_number']
        
    def connect(self):
        """Initialize connection to MT5"""
        try:
            # Initialize MT5
            if not mt5.initialize(
                path=self.config['mt5'].get('path'),
                login=self.config['mt5']['login'],
                password=self.config['mt5']['password'],
                server=self.config['mt5']['server'],
                timeout=self.config['mt5']['timeout']
            ):
                logger.error(f"MT5 initialization failed: {mt5.last_error()}")
                return False
            
            # Check connection
            account_info = mt5.account_info()
            if account_info is None:
                logger.error("Failed to get account info")
                return False
            
            logger.info(f"✅ Connected to MT5")
            logger.info(f"Account: {account_info.login}")
            logger.info(f"Balance: ${account_info.balance:.2f}")
            logger.info(f"Equity: ${account_info.equity:.2f}")
            logger.info(f"Server: {account_info.server}")
            
            # Check symbol availability
            symbol_info = mt5.symbol_info(self.symbol)
            if symbol_info is None:
                logger.error(f"Symbol {self.symbol} not found")
                return False
            
            # Enable symbol
            if not symbol_info.visible:
                if not mt5.symbol_select(self.symbol, True):
                    logger.error(f"Failed to select {self.symbol}")
                    return False
            
            logger.info(f"✅ Symbol {self.symbol} ready")
            logger.info(f"   Bid: {symbol_info.bid:.5f}")
            logger.info(f"   Ask: {symbol_info.ask:.5f}")
            logger.info(f"   Spread: {symbol_info.spread} points")
            logger.info(f"   Contract size: {symbol_info.trade_contract_size}")
            
            self.connected = True
            return True
            
        except Exception as e:
            logger.error(f"MT5 connection error: {e}")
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
                'spread_points': (tick.ask - tick.bid) * 10000  # For gold (4 decimal places)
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
        """Calculate pip value for position size"""
        symbol_info = self.get_symbol_info()
        if symbol_info:
            # For XAUUSD: 1 pip = 0.01, contract size = 100 oz
            pip_value = lots * symbol_info['trade_contract_size'] * 0.01
            return pip_value
        return None
