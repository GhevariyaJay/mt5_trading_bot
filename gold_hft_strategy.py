# gold_hft_strategy.py - Gold Scalping HFT Strategy (FIXED FOR GOLD)
import numpy as np
import pandas as pd
from collections import deque
from datetime import datetime
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class GoldHFTStrategy:
    def __init__(self, config):
        self.config = config
        self.symbol = config['trading']['symbol']
        
        # Strategy parameters (now in dollars for gold)
        self.target_spread_dollars = config['strategy']['target_spread_pips']
        self.min_spread_dollars = config['strategy']['min_spread_pips']
        self.tick_lookback = config['strategy']['tick_lookback']
        self.volatility_window = config['strategy']['volatility_window']
        self.spread_multiplier = config['strategy']['spread_multiplier']
        
        # State tracking
        self.tick_history = deque(maxlen=self.tick_lookback)
        self.bid_history = deque(maxlen=self.volatility_window)
        self.ask_history = deque(maxlen=self.volatility_window)
        self.spread_history = deque(maxlen=self.volatility_window)
        
        # Position tracking
        self.position = 0
        self.last_signal = None
        self.last_signal_time = None
        
        logger.info(f"✅ Gold HFT Strategy initialized for {self.symbol}")
    
    def update_tick(self, tick):
        """Update strategy with new tick data"""
        self.tick_history.append(tick)
        self.bid_history.append(tick['bid'])
        self.ask_history.append(tick['ask'])
        self.spread_history.append(tick['spread'])
    
    def calculate_volatility(self):
        """Calculate recent price volatility in dollars"""
        if len(self.bid_history) < 2:
            return 0
        
        try:
            bids = np.array(self.bid_history)
            changes = np.diff(bids)
            
            if len(changes) == 0 or np.all(changes == 0):
                return 0
            
            # Volatility in dollars
            volatility = np.std(changes)
            
            if not np.isfinite(volatility):
                return 0
            
            return volatility
            
        except Exception as e:
            logger.error(f"Error calculating volatility: {e}")
            return 0
    
    def calculate_average_spread(self):
        """Calculate average spread in dollars"""
        if len(self.spread_history) == 0:
            return 0
        
        try:
            avg_spread = np.mean(self.spread_history)
            return avg_spread if np.isfinite(avg_spread) else 0
        except:
            return 0
    
    def calculate_momentum(self, window=20):
        """Calculate short-term momentum"""
        if len(self.tick_history) < window:
            return 0
        
        try:
            recent_ticks = list(self.tick_history)[-window:]
            prices = [t['last'] for t in recent_ticks]
            
            if len(prices) < 2 or prices[0] == 0:
                return 0
            
            price_change = prices[-1] - prices[0]
            momentum = (price_change / prices[0]) * 100
            
            if not np.isfinite(momentum):
                return 0
            
            return momentum
            
        except Exception as e:
            logger.error(f"Error calculating momentum: {e}")
            return 0
    
    def generate_signal(self, current_tick):
        """Generate trading signal based on HFT logic (FIXED FOR GOLD)"""
        signal = {
            'action': 'HOLD',
            'side': None,
            'entry_price': None,
            'stop_loss': None,
            'take_profit': None,
            'lot_size': 0.01,
            'confidence': 0,
            'reason': 'Initializing'
        }
        
        # Need minimum history
        if len(self.tick_history) < self.volatility_window:
            signal['reason'] = f'Collecting data: {len(self.tick_history)}/{self.volatility_window}'
            return signal
        
        # Current market conditions
        bid = current_tick['bid']
        ask = current_tick['ask']
        spread_dollars = current_tick['spread']  # Already in dollars
        
        # Validate prices
        if bid <= 0 or ask <= 0 or ask <= bid:
            signal['reason'] = 'Invalid prices'
            return signal
        
        # Calculate indicators
        volatility = self.calculate_volatility()
        avg_spread = self.calculate_average_spread()
        momentum = self.calculate_momentum()
        
        # Dynamic spread adjustment (in dollars)
        target_spread = max(
            self.target_spread_dollars + (volatility * self.spread_multiplier),
            self.min_spread_dollars
        )
        
        # Calculate our quotes
        mid_price = (bid + ask) / 2
        our_bid = mid_price - (target_spread / 2)
        our_ask = mid_price + (target_spread / 2)
        
        # Position sizing based on volatility
        if volatility < 1.0:
            lot_size = 0.1
            confidence = 0.8
        elif volatility < 2.0:
            lot_size = 0.05
            confidence = 0.6
        else:
            lot_size = 0.01
            confidence = 0.4
        
        # Check max position
        max_position = self.config['trading']['max_position']
        if abs(self.position) >= max_position:
            signal['reason'] = f'Max position reached ({max_position} lots)'
            return signal
        
        # Get SL/TP in dollars
        stop_loss_dollars = self.config['risk']['stop_loss_pips']
        take_profit_dollars = self.config['risk']['take_profit_pips']
        
        # BUY SIGNAL
        if ask <= our_bid or (momentum > 0.02 and spread_dollars < avg_spread * 1.2):
            signal['action'] = 'BUY'
            signal['side'] = 'BUY'
            signal['entry_price'] = ask
            signal['stop_loss'] = ask - stop_loss_dollars
            signal['take_profit'] = ask + take_profit_dollars
            signal['lot_size'] = lot_size
            signal['confidence'] = confidence
            signal['reason'] = f'BUY: Ask ${ask:.2f} <= Our bid ${our_bid:.2f}'
        
        # SELL SIGNAL
        elif bid >= our_ask or (momentum < -0.02 and spread_dollars < avg_spread * 1.2):
            signal['action'] = 'SELL'
            signal['side'] = 'SELL'
            signal['entry_price'] = bid
            signal['stop_loss'] = bid + stop_loss_dollars
            signal['take_profit'] = bid - take_profit_dollars
            signal['lot_size'] = lot_size
            signal['confidence'] = confidence
            signal['reason'] = f'SELL: Bid ${bid:.2f} >= Our ask ${our_ask:.2f}'
        
        else:
            signal['reason'] = f'No opportunity | Spread: ${spread_dollars:.2f} | Vol: ${volatility:.2f}'
        
        # Spread filter
        if avg_spread > 0 and spread_dollars > avg_spread * 2:
            signal['action'] = 'HOLD'
            signal['reason'] = f'Spread too wide: ${spread_dollars:.2f}'
        
        self.last_signal = signal
        self.last_signal_time = datetime.now()
        
        return signal
    
    def update_position(self, lots, side):
        """Update position tracking"""
        if side == 'BUY':
            self.position += lots
        elif side == 'SELL':
            self.position -= lots
        
        logger.info(f"📊 Position updated: {self.position:.2f} lots")
    
    def get_stats(self):
        """Get strategy statistics"""
        return {
            'tick_count': len(self.tick_history),
            'volatility': self.calculate_volatility(),
            'avg_spread': self.calculate_average_spread(),
            'momentum': self.calculate_momentum(),
            'current_position': self.position,
            'last_signal': self.last_signal,
            'last_signal_time': self.last_signal_time
        }
