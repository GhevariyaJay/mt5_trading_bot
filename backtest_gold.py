# backtest_gold.py - Backtest Gold HFT Strategy on Historical Data
import json
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import logging
import MetaTrader5 as mt5

from gold_hft_strategy import GoldHFTStrategy

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class GoldBacktester:
    def __init__(self, config_path='config_mt5.json'):
        with open(config_path, 'r') as f:
            self.config = json.load(f)
        
        self.symbol = self.config['trading']['symbol']
        self.initial_capital = self.config['trading']['capital']
        
        # Backtest results
        self.trades = []
        self.equity_curve = []
        self.balance = self.initial_capital
        self.equity = self.initial_capital
        self.peak_equity = self.initial_capital
        
        logger.info("✅ Backtester initialized")
    
    def fetch_historical_data(self, days=7):
        """Fetch historical tick data from MT5"""
        logger.info(f"📥 Fetching {days} days of tick data...")
        
        # Initialize MT5
        if not mt5.initialize():
            logger.error("MT5 initialization failed")
            return None
        
        # Enable symbol
        if not mt5.symbol_select(self.symbol, True):
            logger.error(f"Failed to select {self.symbol}")
            mt5.shutdown()
            return None
        
        # Calculate date range
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        # Fetch ticks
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
        df['spread_points'] = df['spread'] * 10000
        
        logger.info(f"✅ Fetched {len(df)} ticks")
        logger.info(f"   Period: {df['time'].min()} to {df['time'].max()}")
        
        return df
    
    def run_backtest(self, tick_data):
        """Run backtest on historical tick data"""
        logger.info("🔄 Running backtest...")
        
        strategy = GoldHFTStrategy(self.config)
        
        open_positions = []
        
        for idx, row in tick_data.iterrows():
            # Convert row to tick dict
            tick = {
                'time': row['time'],
                'bid': row['bid'],
                'ask': row['ask'],
                'last': row.get('last', row['bid']),
                'volume': row.get('volume', 0),
                'spread': row['spread'],
                'spread_points': row['spread_points']
            }
            
            # Update strategy
            strategy.update_tick(tick)
            
            # Check existing positions for exit
            for pos in open_positions[:]:
                if pos['side'] == 'BUY':
                    # Check TP/SL for BUY
                    current_price = tick['bid']
                    if current_price >= pos['tp']:
                        # Take profit hit
                        profit = (pos['tp'] - pos['entry_price']) * pos['volume'] * 100
                        self.close_position(pos, pos['tp'], profit, tick['time'])
                        open_positions.remove(pos)
                    elif current_price <= pos['sl']:
                        # Stop loss hit
                        profit = (pos['sl'] - pos['entry_price']) * pos['volume'] * 100
                        self.close_position(pos, pos['sl'], profit, tick['time'])
                        open_positions.remove(pos)
                
                elif pos['side'] == 'SELL':
                    # Check TP/SL for SELL
                    current_price = tick['ask']
                    if current_price <= pos['tp']:
                        # Take profit hit
                        profit = (pos['entry_price'] - pos['tp']) * pos['volume'] * 100
                        self.close_position(pos, pos['tp'], profit, tick['time'])
                        open_positions.remove(pos)
                    elif current_price >= pos['sl']:
                        # Stop loss hit
                        profit = (pos['entry_price'] - pos['sl']) * pos['volume'] * 100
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
            
            # Record equity
            if idx % 1000 == 0:
                unrealized_pnl = self.calculate_unrealized_pnl(open_positions, tick)
                self.equity = self.balance + unrealized_pnl
                self.equity_curve.append({
                    'time': tick['time'],
                    'equity': self.equity,
                    'balance': self.balance,
                    'open_positions': len(open_positions)
                })
        
        # Close all remaining positions at last price
        last_tick = tick_data.iloc[-1]
        for pos in open_positions:
            close_price = last_tick['bid'] if pos['side'] == 'BUY' else last_tick['ask']
            if pos['side'] == 'BUY':
                profit = (close_price - pos['entry_price']) * pos['volume'] * 100
            else:
                profit = (pos['entry_price'] - close_price) * pos['volume'] * 100
            self.close_position(pos, close_price, profit, last_tick['time'])
        
        logger.info("✅ Backtest complete")
        
        return self.generate_report()
    
    def calculate_unrealized_pnl(self, positions, tick):
        """Calculate unrealized P&L for open positions"""
        unrealized = 0
        for pos in positions:
            if pos['side'] == 'BUY':
                unrealized += (tick['bid'] - pos['entry_price']) * pos['volume'] * 100
            else:
                unrealized += (pos['entry_price'] - tick['ask']) * pos['volume'] * 100
        return unrealized
    
    def close_position(self, position, exit_price, profit, exit_time):
        """Close position and record trade"""
        self.balance += profit
        
        if self.balance > self.peak_equity:
            self.peak_equity = self.balance
        
        self.trades.append({
            'entry_time': position['entry_time'],
            'exit_time': exit_time,
            'side': position['side'],
            'entry_price': position['entry_price'],
            'exit_price': exit_price,
            'volume': position['volume'],
            'profit': profit,
            'duration': (exit_time - position['entry_time']).total_seconds()
        })
    
    def generate_report(self):
        """Generate backtest performance report"""
        if len(self.trades) == 0:
            logger.warning("No trades executed during backtest")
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
        equity_df['peak'] = equity_df['equity'].cummax()
        equity_df['drawdown'] = equity_df['equity'] - equity_df['peak']
        max_drawdown = equity_df['drawdown'].min()
        max_drawdown_pct = (max_drawdown / self.initial_capital * 100) if self.initial_capital > 0 else 0
        
        # ROI
        roi = ((self.balance - self.initial_capital) / self.initial_capital * 100)
        
        report = {
            'total_trades': total_trades,
            'winning_trades': winning_trades,
            'losing_trades': losing_trades,
            'win_rate': win_rate,
            'total_profit': total_profit,
            'avg_profit': avg_profit,
            'best_trade': best_trade,
            'worst_trade': worst_trade,
            'gross_profit': gross_profit,
            'gross_loss': gross_loss,
            'profit_factor': profit_factor,
            'initial_capital': self.initial_capital,
            'final_balance': self.balance,
            'roi': roi,
            'max_drawdown': max_drawdown,
            'max_drawdown_pct': max_drawdown_pct,
            'avg_duration': df_trades['duration'].mean()
        }
        
        # Print report
        logger.info("=" * 60)
        logger.info("📊 BACKTEST RESULTS")
        logger.info("=" * 60)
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
        logger.info(f"Avg Duration:    {report['avg_duration']:.1f} seconds")
        logger.info("=" * 60)
        
        # Save to CSV
        df_trades.to_csv('logs/backtest_trades.csv', index=False)
        equity_df.to_csv('logs/backtest_equity.csv', index=False)
        
        logger.info("✅ Results saved to logs/backtest_trades.csv and logs/backtest_equity.csv")
        
        return report


def main():
    print("""
    ╔════════════════════════════════════════════════════════════╗
    ║                                                            ║
    ║           🥇 GOLD HFT STRATEGY BACKTESTER 🥇              ║
    ║                                                            ║
    ╚════════════════════════════════════════════════════════════╝
    """)
    
    backtester = GoldBacktester()
    
    # Fetch historical data
    days = int(input("Enter number of days to backtest (1-30): ") or "7")
    tick_data = backtester.fetch_historical_data(days=days)
    
    if tick_data is None:
        logger.error("Failed to fetch data")
        return
    
    # Run backtest
    report = backtester.run_backtest(tick_data)


if __name__ == "__main__":
    main()
