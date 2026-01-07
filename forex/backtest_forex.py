# backtest_forex.py - Backtest Forex HFT Strategy
import json
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import logging
import MetaTrader5 as mt5

from forex_hft_strategy import ForexHFTStrategy

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ForexBacktester:
    def __init__(self, config_path='config_forex.json'):
        with open(config_path, 'r') as f:
            self.config = json.load(f)
        
        self.symbol = self.config['trading']['symbol']
        self.initial_capital = self.config['trading']['capital']
        
        # Results
        self.trades = []
        self.equity_curve = []
        self.balance = self.initial_capital
        self.equity = self.initial_capital
        self.peak_equity = self.initial_capital
        
        logger.info("✅ Forex Backtester initialized")
    
    def fetch_historical_data(self, days=7):
        """Fetch historical tick data"""
        logger.info(f"📥 Fetching {days} days of tick data for {self.symbol}...")
        
        if not mt5.initialize():
            logger.error("MT5 initialization failed")
            return None
        
        if not mt5.symbol_select(self.symbol, True):
            logger.error(f"Failed to select {self.symbol}")
            mt5.shutdown()
            return None
        
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        ticks = mt5.copy_ticks_range(
            self.symbol,
            start_date,
            end_date,
            mt5.COPY_TICKS_ALL
        )
        
        mt5.shutdown()
        
        if ticks is None or len(ticks) == 0:
            logger.error("No tick data received")
            return None
        
        # Convert to DataFrame
        df = pd.DataFrame(ticks)
        df['time'] = pd.to_datetime(df['time'], unit='s')
        df['spread'] = df['ask'] - df['bid']
        
        # Get digits
        symbol_info = mt5.symbol_info(self.symbol)
        digits = symbol_info.digits if symbol_info else 5
        pip_multiplier = 10 ** (digits - 1) if digits in [3, 5] else 10 ** digits
        df['spread_pips'] = df['spread'] * pip_multiplier
        df['digits'] = digits
        
        logger.info(f"✅ Fetched {len(df)} ticks")
        logger.info(f"   Period: {df['time'].min()} to {df['time'].max()}")
        
        return df
    
    def run_backtest(self, tick_data):
        """Run backtest on historical data"""
        logger.info("🔄 Running backtest...")
        
        strategy = ForexHFTStrategy(self.config)
        open_positions = []
        
        for idx, row in tick_data.iterrows():
            tick = {
                'time': row['time'],
                'bid': row['bid'],
                'ask': row['ask'],
                'last': row.get('last', row['bid']),
                'volume': row.get('volume', 0),
                'spread': row['spread'],
                'spread_pips': row['spread_pips'],
                'digits': row['digits']
            }
            
            # Update strategy
            strategy.update_tick(tick)
            
            # Check existing positions for exit
            for pos in open_positions[:]:
                if pos['side'] == 'BUY':
                    current_price = tick['bid']
                    if current_price >= pos['tp']:
                        profit = (pos['tp'] - pos['entry_price']) * pos['volume'] * 100000
                        self.close_position(pos, pos['tp'], profit, tick['time'])
                        open_positions.remove(pos)
                    elif current_price <= pos['sl']:
                        profit = (pos['sl'] - pos['entry_price']) * pos['volume'] * 100000
                        self.close_position(pos, pos['sl'], profit, tick['time'])
                        open_positions.remove(pos)
                
                elif pos['side'] == 'SELL':
                    current_price = tick['ask']
                    if current_price <= pos['tp']:
                        profit = (pos['entry_price'] - pos['tp']) * pos['volume'] * 100000
                        self.close_position(pos, pos['tp'], profit, tick['time'])
                        open_positions.remove(pos)
                    elif current_price >= pos['sl']:
                        profit = (pos['entry_price'] - pos['sl']) * pos['volume'] * 100000
                        self.close_position(pos, pos['sl'], profit, tick['time'])
                        open_positions.remove(pos)
            
            # Generate signal
            signal = strategy.generate_signal(tick)
            
            # Execute signal
            if signal['action'] in ['BUY', 'SELL'] and len(open_positions) < 5:
                position = {
                    'entry_time': tick['time'],
                    'side': signal['side'],
                    'entry_price': signal['entry_price'],
                    'sl': signal['stop_loss'],
                    'tp': signal['take_profit'],
                    'volume': signal['lot_size']
                }
                open_positions.append(position)
            
            # Record equity every 1000 ticks
            if idx % 1000 == 0:
                unrealized_pnl = self.calculate_unrealized_pnl(open_positions, tick)
                self.equity = self.balance + unrealized_pnl
                self.equity_curve.append({
                    'time': tick['time'],
                    'equity': self.equity,
                    'balance': self.balance,
                    'open_positions': len(open_positions)
                })
        
        # Close remaining positions
        last_tick = tick_data.iloc[-1]
        for pos in open_positions:
            close_price = last_tick['bid'] if pos['side'] == 'BUY' else last_tick['ask']
            if pos['side'] == 'BUY':
                profit = (close_price - pos['entry_price']) * pos['volume'] * 100000
            else:
                profit = (pos['entry_price'] - close_price) * pos['volume'] * 100000
            self.close_position(pos, close_price, profit, last_tick['time'])
        
        logger.info("✅ Backtest complete")
        
        return self.generate_report()
    
    def calculate_unrealized_pnl(self, positions, tick):
        """Calculate unrealized P&L"""
        unrealized = 0
        for pos in positions:
            if pos['side'] == 'BUY':
                unrealized += (tick['bid'] - pos['entry_price']) * pos['volume'] * 100000
            else:
                unrealized += (pos['entry_price'] - tick['ask']) * pos['volume'] * 100000
        return unrealized
    
    def close_position(self, position, exit_price, profit, exit_time):
        """Close position and record trade"""
        self.balance += profit
        
        if self.balance > self.peak_equity:
            self.peak_equity = self.balance
        
        # Calculate pips
        pips = abs(exit_price - position['entry_price']) * 10000
        if position['side'] == 'SELL':
            pips *= -1 if profit < 0 else 1
        
        self.trades.append({
            'entry_time': position['entry_time'],
            'exit_time': exit_time,
            'side': position['side'],
            'entry_price': position['entry_price'],
            'exit_price': exit_price,
            'volume': position['volume'],
            'profit': profit,
            'pips': pips,
            'duration': (exit_time - position['entry_time']).total_seconds()
        })
    
    def generate_report(self):
        """Generate performance report"""
        if len(self.trades) == 0:
            logger.warning("No trades executed")
            return None
        
        df_trades = pd.DataFrame(self.trades)
        
        # Calculate metrics
        total_trades = len(df_trades)
        winning_trades = len(df_trades[df_trades['profit'] > 0])
        losing_trades = len(df_trades[df_trades['profit'] < 0])
        
        total_profit = df_trades['profit'].sum()
        avg_profit = df_trades['profit'].mean()
        best_trade = df_trades['profit'].max()
        worst_trade = df_trades['profit'].min()
        
        gross_profit = df_trades[df_trades['profit'] > 0]['profit'].sum()
        gross_loss = abs(df_trades[df_trades['profit'] < 0]['profit'].sum())
        
        win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0
        profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else 0
        
        # Drawdown
        equity_df = pd.DataFrame(self.equity_curve)
        if len(equity_df) > 0:
            equity_df['peak'] = equity_df['equity'].cummax()
            equity_df['drawdown'] = equity_df['equity'] - equity_df['peak']
            max_drawdown = equity_df['drawdown'].min()
            max_drawdown_pct = (max_drawdown / self.initial_capital * 100)
        else:
            max_drawdown = 0
            max_drawdown_pct = 0
        
        # ROI
        roi = ((self.balance - self.initial_capital) / self.initial_capital * 100)
        
        # Print report
        logger.info("=" * 60)
        logger.info("📊 FOREX BACKTEST RESULTS")
        logger.info("=" * 60)
        logger.info(f"Symbol: {self.symbol}")
        logger.info(f"Initial Capital: ${self.initial_capital:.2f}")
        logger.info(f"Final Balance:   ${self.balance:.2f}")
        logger.info(f"Total Profit:    ${total_profit:.2f}")
        logger.info(f"ROI:             {roi:.2f}%")
        logger.info("-" * 60)
        logger.info(f"Total Trades:    {total_trades}")
        logger.info(f"Winning Trades:  {winning_trades}")
        logger.info(f"Losing Trades:   {losing_trades}")
        logger.info(f"Win Rate:        {win_rate:.2f}%")
        logger.info("-" * 60)
        logger.info(f"Gross Profit:    ${gross_profit:.2f}")
        logger.info(f"Gross Loss:      ${gross_loss:.2f}")
        logger.info(f"Profit Factor:   {profit_factor:.2f}")
        logger.info(f"Avg Profit:      ${avg_profit:.2f}")
        logger.info(f"Best Trade:      ${best_trade:.2f}")
        logger.info(f"Worst Trade:     ${worst_trade:.2f}")
        logger.info("-" * 60)
        logger.info(f"Max Drawdown:    ${max_drawdown:.2f} ({max_drawdown_pct:.2f}%)")
        logger.info(f"Avg Duration:    {df_trades['duration'].mean():.1f} seconds")
        logger.info("=" * 60)
        
        # Save to CSV
        df_trades.to_csv('logs_forex/backtest_trades.csv', index=False)
        if len(equity_df) > 0:
            equity_df.to_csv('logs_forex/backtest_equity.csv', index=False)
        
        logger.info("✅ Results saved to logs_forex/")
        
        return {
            'total_trades': total_trades,
            'win_rate': win_rate,
            'profit_factor': profit_factor,
            'roi': roi,
            'max_drawdown_pct': max_drawdown_pct
        }


def main():
    print("""
    ╔════════════════════════════════════════════════════════════╗
    ║                                                            ║
    ║           💱 FOREX HFT BACKTESTER 💱                      ║
    ║                                                            ║
    ╚════════════════════════════════════════════════════════════╝
    """)
    
    backtester = ForexBacktester()
    
    days = int(input("Enter number of days to backtest (1-30): ") or "7")
    tick_data = backtester.fetch_historical_data(days=days)
    
    if tick_data is None:
        logger.error("Failed to fetch data")
        return
    
    backtester.run_backtest(tick_data)


if __name__ == "__main__":
    main()
