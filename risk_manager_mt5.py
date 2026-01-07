# risk_manager_mt5.py - Gold Trading Risk Management
import logging
from datetime import datetime
from collections import defaultdict
import threading

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class RiskManagerMT5:
    def __init__(self, config, mt5_connector, database):
        self.config = config
        self.mt5 = mt5_connector
        self.db = database
        
        # Risk limits
        self.max_daily_loss = config['risk']['max_daily_loss']
        self.max_drawdown_pct = config['risk']['max_drawdown_pct']
        self.max_daily_trades = config['risk']['max_daily_trades']
        self.position_limit_lots = config['risk']['position_limit_lots']
        self.kill_switch_loss = config['risk']['kill_switch_loss']
        
        # Tracking
        self.daily_pnl = 0
        self.daily_trades = 0
        self.peak_equity = 0
        self.current_equity = 0
        self.start_balance = 0
        
        # Kill switch
        self.kill_switch_active = False
        self.kill_switch_reason = None
        
        # Lock
        self.lock = threading.Lock()
        self.running = False
        
        logger.info("✅ Risk Manager initialized")
    
    def initialize(self):
        """Initialize risk manager with current account state"""
        account = self.mt5.get_account_info()
        if account:
            self.start_balance = account['balance']
            self.current_equity = account['equity']
            self.peak_equity = account['equity']
            
            logger.info(f"📊 Initial Balance: ${self.start_balance:.2f}")
            logger.info(f"📊 Initial Equity: ${self.current_equity:.2f}")
    
    def check_pre_trade_risk(self, signal):
        """Check if trade passes risk limits"""
        with self.lock:
            # Kill switch check
            if self.kill_switch_active:
                return False, f"Kill switch active: {self.kill_switch_reason}"
            
            # Daily trade limit
            if self.daily_trades >= self.max_daily_trades:
                return False, f"Daily trade limit reached ({self.max_daily_trades})"
            
            # Position limit check
            positions = self.mt5.get_positions()
            total_lots = sum(abs(p['volume']) for p in positions)
            
            if total_lots + signal['lot_size'] > self.position_limit_lots:
                return False, f"Position limit exceeded (limit: {self.position_limit_lots} lots)"
            
            # Capital check
            account = self.mt5.get_account_info()
            if account:
                # Check if we have enough free margin
                required_margin = self.calculate_required_margin(signal['lot_size'])
                
                if account['free_margin'] < required_margin * 1.5:  # 1.5x safety buffer
                    return False, f"Insufficient free margin (need: ${required_margin:.2f})"
            
            return True, "All checks passed"
    
    def calculate_required_margin(self, lots):
        """Calculate required margin for position"""
        account = self.mt5.get_account_info()
        symbol_info = self.mt5.get_symbol_info()
        
        if account and symbol_info:
            # Simplified margin calculation for gold
            leverage = account['leverage']
            contract_size = symbol_info['trade_contract_size']
            price = symbol_info['bid']
            
            margin = (lots * contract_size * price) / leverage
            return margin
        
        return 0
    
    def update_from_account(self):
        """Update metrics from MT5 account"""
        try:
            account = self.mt5.get_account_info()
            if account is None:
                return
            
            with self.lock:
                self.current_equity = account['equity']
                self.daily_pnl = account['profit']
                
                # Update peak equity
                if self.current_equity > self.peak_equity:
                    self.peak_equity = self.current_equity
                
                # Check daily loss limit
                if self.daily_pnl < -self.max_daily_loss:
                    self.activate_kill_switch(
                        f"Daily loss limit breached: ${abs(self.daily_pnl):.2f} / ${self.max_daily_loss:.2f}"
                    )
                
                # Check kill switch loss
                if self.daily_pnl < -self.kill_switch_loss:
                    self.activate_kill_switch(
                        f"Kill switch loss breached: ${abs(self.daily_pnl):.2f}"
                    )
                
                # Check drawdown
                if self.peak_equity > 0:
                    drawdown_pct = ((self.peak_equity - self.current_equity) / self.peak_equity) * 100
                    
                    if drawdown_pct > self.max_drawdown_pct:
                        self.activate_kill_switch(
                            f"Max drawdown breached: {drawdown_pct:.2f}% / {self.max_drawdown_pct}%"
                        )
        
        except Exception as e:
            logger.error(f"Error updating from account: {e}")
    
    def register_trade(self):
        """Register a new trade"""
        with self.lock:
            self.daily_trades += 1
            logger.info(f"📊 Trade count: {self.daily_trades}/{self.max_daily_trades}")
    
    def activate_kill_switch(self, reason):
        """Activate emergency kill switch"""
        if not self.kill_switch_active:
            with self.lock:
                self.kill_switch_active = True
                self.kill_switch_reason = reason
            
            logger.error("🚨🚨🚨 KILL SWITCH ACTIVATED 🚨🚨🚨")
            logger.error(f"Reason: {reason}")
            
            # Log to database
            self.db.log_event('KILL_SWITCH', reason)
            
            # Send alert
            self.send_alert(f"KILL SWITCH: {reason}")
    
    def deactivate_kill_switch(self):
        """Deactivate kill switch (use carefully!)"""
        with self.lock:
            self.kill_switch_active = False
            self.kill_switch_reason = None
        
        logger.warning("⚠️ Kill switch deactivated")
        self.db.log_event('KILL_SWITCH_RESET', 'Manual reset')
    
    def reset_daily(self):
        """Reset daily counters"""
        with self.lock:
            self.daily_pnl = 0
            self.daily_trades = 0
            
            account = self.mt5.get_account_info()
            if account:
                self.start_balance = account['balance']
        
        logger.info("🔄 Daily risk metrics reset")
    
    def send_alert(self, message):
        """Send risk alert"""
        logger.warning(f"📢 ALERT: {message}")
        # TODO: Implement email/Telegram alerts
    
    def get_risk_status(self):
        """Get current risk status"""
        account = self.mt5.get_account_info()
        positions = self.mt5.get_positions()
        
        with self.lock:
            drawdown = 0
            if self.peak_equity > 0:
                drawdown = ((self.peak_equity - self.current_equity) / self.peak_equity) * 100
            
            return {
                'kill_switch_active': self.kill_switch_active,
                'kill_switch_reason': self.kill_switch_reason,
                'daily_pnl': self.daily_pnl,
                'daily_trades': self.daily_trades,
                'current_equity': self.current_equity,
                'peak_equity': self.peak_equity,
                'drawdown_pct': drawdown,
                'balance': account['balance'] if account else 0,
                'free_margin': account['free_margin'] if account else 0,
                'margin_level': account['margin_level'] if account else 0,
                'open_positions': len(positions),
                'total_lots': sum(abs(p['volume']) for p in positions),
                'limits': {
                    'daily_trades_used': self.daily_trades,
                    'daily_trades_limit': self.max_daily_trades,
                    'daily_loss_limit': self.max_daily_loss,
                    'kill_switch_loss': self.kill_switch_loss
                }
            }
    
    def monitor_risk(self, order_executor):
        """Continuously monitor risk"""
        logger.info("👀 Risk monitoring started")
        self.running = True
        
        while self.running:
            try:
                # Update from account
                self.update_from_account()
                
                # Check trailing stops
                positions = self.mt5.get_positions()
                trailing_pips = self.config['risk']['trailing_stop_pips']
                
                for pos in positions:
                    order_executor.update_trailing_stop(pos['ticket'], trailing_pips)
                
                # Log status
                status = self.get_risk_status()
                logger.info(
                    f"📊 Risk: P&L=${status['daily_pnl']:.2f} | "
                    f"Equity=${status['current_equity']:.2f} | "
                    f"Trades={status['daily_trades']}/{status['limits']['daily_trades_limit']} | "
                    f"DD={status['drawdown_pct']:.2f}%"
                )
                
                # Emergency close if kill switch
                if self.kill_switch_active:
                    logger.error("🚨 Kill switch active - closing all positions")
                    order_executor.close_all_positions()
                    break
                
                import time
                time.sleep(5)  # Check every 5 seconds
                
            except Exception as e:
                logger.error(f"Error in risk monitoring: {e}")
                import time
                time.sleep(5)
    
    def stop(self):
        """Stop risk monitoring"""
        self.running = False
        logger.info("✅ Risk manager stopped")
