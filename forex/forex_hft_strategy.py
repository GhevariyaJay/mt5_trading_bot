# forex_hft_strategy.py - Forex HFT Scalping Strategy (WITH FORCE TRADE MODE)
import numpy as np
from collections import deque
from datetime import datetime
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ForexHFTStrategy:
    def __init__(self, config):
        self.config = config
        self.symbol = config['trading']['symbol']
        
        # Strategy parameters (in pips)
        self.target_spread_pips = config['strategy']['target_spread_pips']
        self.min_spread_pips = config['strategy']['min_spread_pips']
        self.tick_lookback = config['strategy']['tick_lookback']
        self.volatility_window = config['strategy']['volatility_window']
        self.spread_multiplier = config['strategy']['spread_multiplier']
        self.momentum_threshold = config['strategy']['momentum_threshold']
        self.volatility_high = config['strategy']['volatility_high']
        self.volatility_low = config['strategy']['volatility_low']
        
        # State tracking
        self.tick_history = deque(maxlen=self.tick_lookback)
        self.bid_history = deque(maxlen=self.volatility_window)
        self.ask_history = deque(maxlen=self.volatility_window)
        self.spread_history = deque(maxlen=self.volatility_window)
        
        # Position tracking
        self.position = 0
        self.last_signal = None
        self.last_signal_time = None
        
        logger.info(f"✅ Forex HFT Strategy initialized for {self.symbol}")
    
    def update_tick(self, tick):
        """Update strategy with new tick"""
        self.tick_history.append(tick)
        self.bid_history.append(tick['bid'])
        self.ask_history.append(tick['ask'])
        self.spread_history.append(tick['spread'])
    
    def calculate_volatility(self):
        """Calculate price volatility"""
        if len(self.bid_history) < 2:
            return 0
        
        try:
            bids = np.array(self.bid_history)
            changes = np.diff(bids)
            
            if len(changes) == 0 or np.all(changes == 0):
                return 0
            
            volatility = np.std(changes)
            
            if not np.isfinite(volatility):
                return 0
            
            return volatility
            
        except Exception as e:
            logger.error(f"Error calculating volatility: {e}")
            return 0
    
    def calculate_average_spread(self):
        """Calculate average spread in pips"""
        if len(self.spread_history) == 0:
            return 0
        
        try:
            # Get digits from last tick
            if len(self.tick_history) > 0:
                digits = self.tick_history[-1].get('digits', 5)
                pip_multiplier = 10 ** (digits - 1) if digits in [3, 5] else 10 ** digits
                avg_spread = np.mean(self.spread_history) * pip_multiplier
            else:
                avg_spread = np.mean(self.spread_history) * 10000
            
            return avg_spread if np.isfinite(avg_spread) else 0
        except:
            return 0
    
    def calculate_momentum(self, window=20):
        """Calculate price momentum"""
        if len(self.tick_history) < window:
            return 0
        
        try:
            recent_ticks = list(self.tick_history)[-window:]
            prices = [t['last'] for t in recent_ticks]
            
            if len(prices) < 2 or prices[0] == 0:
                return 0
            
            momentum = (prices[-1] - prices[0]) / prices[0]
            
            if not np.isfinite(momentum):
                return 0
            
            return momentum
            
        except Exception as e:
            logger.error(f"Error calculating momentum: {e}")
            return 0
    
    def generate_signal(self, current_tick):
        """Generate trading signal for forex"""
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
        spread_pips = current_tick['spread_pips']
        digits = current_tick['digits']
        
        # Validate prices
        if bid <= 0 or ask <= 0 or ask <= bid:
            signal['reason'] = 'Invalid prices'
            return signal
        
        # Calculate indicators
        volatility = self.calculate_volatility()
        avg_spread = self.calculate_average_spread()
        momentum = self.calculate_momentum()
        
        # Dynamic spread adjustment
        target_spread = max(
            self.target_spread_pips + (volatility * self.spread_multiplier * 10000),
            self.min_spread_pips
        )
        
        # Convert pips to price
        pip_size = 0.01 if digits == 3 else 0.0001
        target_spread_price = target_spread * pip_size
        
        # Calculate our quotes
        mid_price = (bid + ask) / 2
        our_bid = mid_price - (target_spread_price / 2)
        our_ask = mid_price + (target_spread_price / 2)
        
        # Position sizing based on volatility
        if volatility < self.volatility_low:
            lot_size = 0.1
            confidence = 0.8
        elif volatility < self.volatility_high:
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
        
        # Get SL/TP in pips, convert to price
        stop_loss_pips = self.config['risk']['stop_loss_pips']
        take_profit_pips = self.config['risk']['take_profit_pips']
        stop_loss_price = stop_loss_pips * pip_size
        take_profit_price = take_profit_pips * pip_size
        
        # BUY SIGNAL
        if ask <= our_bid or (momentum > self.momentum_threshold and spread_pips < avg_spread * 1.2):
            signal['action'] = 'BUY'
            signal['side'] = 'BUY'
            signal['entry_price'] = ask
            signal['stop_loss'] = ask - stop_loss_price
            signal['take_profit'] = ask + take_profit_price
            signal['lot_size'] = lot_size
            signal['confidence'] = confidence
            signal['reason'] = f'BUY: Ask {ask:.{digits}f} <= Our bid {our_bid:.{digits}f} | Mom: {momentum:.4%}'
        
        # SELL SIGNAL
        elif bid >= our_ask or (momentum < -self.momentum_threshold and spread_pips < avg_spread * 1.2):
            signal['action'] = 'SELL'
            signal['side'] = 'SELL'
            signal['entry_price'] = bid
            signal['stop_loss'] = bid + stop_loss_price
            signal['take_profit'] = bid - take_profit_price
            signal['lot_size'] = lot_size
            signal['confidence'] = confidence
            signal['reason'] = f'SELL: Bid {bid:.{digits}f} >= Our ask {our_ask:.{digits}f} | Mom: {momentum:.4%}'
        
        else:
            signal['reason'] = f'No opportunity | Spread: {spread_pips:.1f} pips | Vol: {volatility:.5f}'
        
        # Spread filter
        if avg_spread > 0 and spread_pips > avg_spread * 2:
            signal['action'] = 'HOLD'
            signal['reason'] = f'Spread too wide: {spread_pips:.1f} pips (avg: {avg_spread:.1f})'
        
        # ========================================
        # 🔥 FORCE TRADE MODE - REMOVE AFTER TESTING
        # ========================================
        if len(self.tick_history) >= 20:
            import random
            
            # 5% chance per tick = ~1 trade every 20 ticks (~2 seconds)
            if random.random() < 0.05:
                test_side = 'BUY' if random.random() > 0.5 else 'SELL'
                pip_size = 0.01 if digits == 3 else 0.0001
                
                signal['action'] = test_side
                signal['side'] = test_side
                
                if test_side == 'BUY':
                    signal['entry_price'] = ask
                    signal['stop_loss'] = ask - (8.0 * pip_size)
                    signal['take_profit'] = ask + (12.0 * pip_size)
                else:
                    signal['entry_price'] = bid
                    signal['stop_loss'] = bid + (8.0 * pip_size)
                    signal['take_profit'] = bid - (12.0 * pip_size)
                
                signal['lot_size'] = 0.01
                signal['confidence'] = 0.5
                signal['reason'] = '🔥 FORCED TRADE MODE - Testing execution'
                
                logger.info(f"🔥 FORCING {test_side} TRADE @ {signal['entry_price']:.{digits}f}")
        # ========================================
        # END FORCE TRADE MODE
        # ========================================
        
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
