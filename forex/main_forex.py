# main_forex.py - Forex HFT Trading Bot Master Controller
import json
import logging
import time
import signal
import sys
import threading
from datetime import datetime

from mt5_connector_universal import MT5ConnectorUniversal
from forex_hft_strategy import ForexHFTStrategy
from order_executor_mt5 import OrderExecutor
from risk_manager_mt5 import RiskManagerMT5
from csv_logger import CSVLogger

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class ForexHFTBot:
    def __init__(self, config_path='config_forex.json'):
        # Load configuration
        with open(config_path, 'r') as f:
            self.config = json.load(f)
        
        logger.info("=" * 60)
        logger.info("💱 FOREX HFT TRADING BOT STARTING 💱")
        logger.info("=" * 60)
        
        # Initialize components
        self.csv_logger = CSVLogger(self.config)
        self.mt5 = MT5ConnectorUniversal(self.config)
        self.strategy = ForexHFTStrategy(self.config)
        self.executor = OrderExecutor(self.config, self.mt5, self.csv_logger)
        self.risk_manager = RiskManagerMT5(self.config, self.mt5, self.csv_logger)
        
        # State
        self.running = False
        self.paused = False
        
        # Setup signal handlers
        signal.signal(signal.SIGINT, self.signal_handler)
        signal.signal(signal.SIGTERM, self.signal_handler)
        
        logger.info("✅ All components initialized")
    
    def signal_handler(self, sig, frame):
        """Handle shutdown signals"""
        logger.warning("\n🛑 Shutdown signal received")
        self.stop()
        sys.exit(0)
    
    def start(self):
        """Start the forex HFT bot"""
        try:
            # Connect to MT5
            if not self.mt5.connect():
                logger.error("❌ Failed to connect to MT5")
                return False
            
            # Initialize risk manager
            self.risk_manager.initialize()
            
            # Log startup
            self.csv_logger.log_event('BOT_START', 'Forex HFT Bot started successfully')
            
            self.running = True
            
            # Start risk monitoring thread
            risk_thread = threading.Thread(
                target=self.risk_manager.monitor_risk,
                args=(self.executor,),
                daemon=True
            )
            risk_thread.start()
            
            logger.info("=" * 60)
            logger.info("🚀 FOREX TRADING BOT IS NOW RUNNING")
            logger.info("=" * 60)
            logger.info(f"Symbol: {self.config['trading']['symbol']}")
            logger.info(f"Mode: {self.config['trading']['mode'].upper()}")
            logger.info(f"Max Daily Trades: {self.config['risk']['max_daily_trades']}")
            logger.info(f"Max Daily Loss: ${self.config['risk']['max_daily_loss']}")
            logger.info("=" * 60)
            
            # Main trading loop
            self.trading_loop()
            
            return True
            
        except Exception as e:
            logger.error(f"❌ Error starting bot: {e}")
            self.csv_logger.log_event('BOT_ERROR', f'Startup error: {e}')
            return False
    
    def trading_loop(self):
        """Main trading loop"""
        tick_count = 0
        last_status_time = time.time()
        
        while self.running:
            try:
                # Check if paused
                if self.paused:
                    time.sleep(1)
                    continue
                
                # Check kill switch
                if self.risk_manager.kill_switch_active:
                    logger.error("🚨 Kill switch active - stopping bot")
                    break
                
                # Get latest tick
                tick = self.mt5.get_tick()
                if tick is None:
                    logger.warning("⚠️ No tick data received")
                    time.sleep(0.1)
                    continue
                
                # Update strategy
                self.strategy.update_tick(tick)
                tick_count += 1
                
                # Generate signal
                signal = self.strategy.generate_signal(tick)
                
                # Log signal
                self.csv_logger.log_signal(signal)
                
                # Execute trade if signal is actionable
                if signal['action'] in ['BUY', 'SELL']:
                    # Pre-trade risk check
                    can_trade, reason = self.risk_manager.check_pre_trade_risk(signal)
                    
                    if can_trade:
                        digits = tick['digits']
                        logger.info(f"📊 SIGNAL: {signal['action']} @ {signal['entry_price']:.{digits}f}")
                        logger.info(f"   Reason: {signal['reason']}")
                        logger.info(f"   Confidence: {signal['confidence']:.2%}")
                        logger.info(f"   SL: {signal['stop_loss']:.{digits}f} | TP: {signal['take_profit']:.{digits}f}")
                        
                        # Execute order
                        order = self.executor.place_market_order(signal)
                        
                        if order:
                            # Register trade
                            self.risk_manager.register_trade()
                            
                            # Update position
                            self.strategy.update_position(
                                signal['lot_size'],
                                signal['side']
                            )
                            
                            logger.info(f"✅ Order executed: Ticket {order['ticket']}")
                        else:
                            logger.error("❌ Order execution failed")
                    else:
                        logger.warning(f"⚠️ Trade blocked: {reason}")
                
                # Print status every 10 seconds
                if time.time() - last_status_time > 10:
                    self.print_status(tick, tick_count)
                    last_status_time = time.time()
                    tick_count = 0
                
                # Small sleep to prevent CPU overload
                time.sleep(0.01)
                
            except KeyboardInterrupt:
                logger.warning("⚠️ KeyboardInterrupt - stopping bot")
                break
            
            except Exception as e:
                logger.error(f"❌ Error in trading loop: {e}")
                self.csv_logger.log_event('TRADING_ERROR', str(e))
                time.sleep(1)
        
        # Shutdown
        self.shutdown()
    
    def print_status(self, tick, tick_count):
        """Print current status"""
        account = self.mt5.get_account_info()
        positions = self.mt5.get_positions()
        risk_status = self.risk_manager.get_risk_status()
        strategy_stats = self.strategy.get_stats()
        
        symbol = self.config['trading']['symbol']
        digits = tick['digits']
        spread_pips = tick['spread_pips']
        
        logger.info("=" * 60)
        logger.info(f"📊 STATUS UPDATE - {datetime.now().strftime('%H:%M:%S')}")
        logger.info("=" * 60)
        
        # Market data
        logger.info(f"💱 {symbol}: Bid={tick['bid']:.{digits}f} | Ask={tick['ask']:.{digits}f} | Spread={spread_pips:.1f} pips")
        logger.info(f"📈 Volatility: {strategy_stats['volatility']:.5f} | Momentum: {strategy_stats['momentum']:.4%}")
        
        # Account info
        if account:
            logger.info(f"💵 Balance: ${account['balance']:.2f} | Equity: ${account['equity']:.2f} | P&L: ${account['profit']:.2f}")
            logger.info(f"📊 Free Margin: ${account['free_margin']:.2f} | Margin Level: {account['margin_level']:.2f}%")
        
        # Positions
        logger.info(f"📍 Open Positions: {len(positions)} | Total Lots: {risk_status['total_lots']:.2f}")
        
        # Risk metrics
        logger.info(f"⚠️ Daily Trades: {risk_status['daily_trades']}/{risk_status['limits']['daily_trades_limit']}")
        logger.info(f"📉 Drawdown: {risk_status['drawdown_pct']:.2f}% | Daily P&L: ${risk_status['daily_pnl']:.2f}")
        
        # Performance
        logger.info(f"⚡ Ticks/10s: {tick_count}")
        
        logger.info("=" * 60)
    
    def pause(self):
        """Pause trading"""
        self.paused = True
        logger.warning("⏸️ Trading paused")
        self.csv_logger.log_event('BOT_PAUSE', 'Trading paused')
    
    def resume(self):
        """Resume trading"""
        self.paused = False
        logger.info("▶️ Trading resumed")
        self.csv_logger.log_event('BOT_RESUME', 'Trading resumed')
    
    def shutdown(self):
        """Shutdown bot gracefully"""
        logger.warning("🛑 Shutting down bot...")
        
        self.running = False
        self.risk_manager.stop()
        
        # Close positions if in live mode
        if self.config['trading']['mode'] == 'live':
            confirm = input("Close all positions before shutdown? (yes/no): ")
            if confirm.lower() == 'yes':
                self.executor.close_all_positions()
        
        # Update performance
        stats = self.csv_logger.get_performance_stats()
        account = self.mt5.get_account_info()
        
        if account:
            self.csv_logger.update_daily_performance({
                'total_trades': stats.get('total_trades', 0),
                'winning_trades': stats.get('winning_trades', 0),
                'losing_trades': stats.get('losing_trades', 0),
                'daily_pnl': account['profit'],
                'equity': account['equity'],
                'balance': account['balance'],
                'max_drawdown': self.risk_manager.get_risk_status()['drawdown_pct'],
                'win_rate': stats.get('win_rate', 0),
                'profit_factor': stats.get('profit_factor', 0),
                'avg_profit': stats.get('avg_profit', 0),
                'best_trade': stats.get('best_trade', 0),
                'worst_trade': stats.get('worst_trade', 0)
            })
        
        # Export summary
        self.csv_logger.export_summary_report()
        
        # Disconnect
        self.mt5.disconnect()
        
        # Log shutdown
        self.csv_logger.log_event('BOT_STOP', 'Forex HFT Bot stopped')
        
        logger.info("=" * 60)
        logger.info("✅ BOT SHUTDOWN COMPLETE")
        logger.info("=" * 60)
    
    def stop(self):
        """Stop the bot"""
        self.running = False


def main():
    """Main entry point"""
    print("""
    ╔════════════════════════════════════════════════════════════╗
    ║                                                            ║
    ║           💱 FOREX HFT TRADING BOT 💱                     ║
    ║                                                            ║
    ║           High-Frequency Forex Scalper                     ║
    ║                                                            ║
    ╚════════════════════════════════════════════════════════════╝
    """)
    
    # Check if config exists
    import os
    if not os.path.exists('config_forex.json'):
        logger.error("❌ config_forex.json not found!")
        logger.error("Please create config_forex.json")
        return
    
    # Create and start bot
    bot = ForexHFTBot('config_forex.json')
    
    try:
        bot.start()
    except KeyboardInterrupt:
        logger.warning("\n⚠️ Interrupted by user")
        bot.stop()
    except Exception as e:
        logger.error(f"❌ Fatal error: {e}")
        bot.stop()


if __name__ == "__main__":
    main()
