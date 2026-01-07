# csv_logger.py - CSV-based Trade and Performance Logging (FULLY FIXED)
import csv
import os
import logging
from datetime import datetime
import json

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class CSVLogger:
    def __init__(self, config):
        self.base_path = config['database'].get('path', 'logs')
        self.log_ticks = config['database'].get('log_ticks', False)
        
        # Create logs directory
        os.makedirs(self.base_path, exist_ok=True)
        
        # CSV file paths
        self.trades_file = os.path.join(self.base_path, 'trades.csv')
        self.ticks_file = os.path.join(self.base_path, 'ticks.csv')
        self.signals_file = os.path.join(self.base_path, 'signals.csv')
        self.events_file = os.path.join(self.base_path, 'events.csv')
        self.performance_file = os.path.join(self.base_path, 'performance.csv')
        
        # Initialize CSV files
        self.init_csv_files()
        
        logger.info(f"✅ CSV Logger initialized at: {self.base_path}")
    
    def init_csv_files(self):
        """Initialize CSV files with headers"""
        
        # Trades CSV
        if not os.path.exists(self.trades_file):
            with open(self.trades_file, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    'Ticket', 'Timestamp', 'Symbol', 'Side', 'Volume', 
                    'Entry_Price', 'Exit_Price', 'SL', 'TP', 
                    'Profit', 'Commission', 'Swap', 'Status', 'Close_Time',
                    'Duration_Seconds', 'Pips'
                ])
        
        # Ticks CSV (if enabled)
        if self.log_ticks and not os.path.exists(self.ticks_file):
            with open(self.ticks_file, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    'Timestamp', 'Symbol', 'Bid', 'Ask', 'Last', 
                    'Volume', 'Spread', 'Spread_Pips'
                ])
        
        # Signals CSV
        if not os.path.exists(self.signals_file):
            with open(self.signals_file, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    'Timestamp', 'Action', 'Side', 'Entry_Price', 
                    'Lot_Size', 'SL', 'TP', 'Confidence', 'Reason', 'Executed'
                ])
        
        # Events CSV
        if not os.path.exists(self.events_file):
            with open(self.events_file, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    'Timestamp', 'Event_Type', 'Description', 'Data'
                ])
        
        # Performance CSV
        if not os.path.exists(self.performance_file):
            with open(self.performance_file, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    'Date', 'Total_Trades', 'Winning_Trades', 'Losing_Trades',
                    'Daily_PnL', 'Equity', 'Balance', 'Max_Drawdown',
                    'Win_Rate', 'Profit_Factor', 'Avg_Profit', 'Best_Trade', 'Worst_Trade'
                ])
    
    def log_trade(self, symbol, side, volume, entry_price, sl=0, tp=0, ticket=None):
        """Log new trade to CSV"""
        try:
            with open(self.trades_file, 'a', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    ticket if ticket else '',
                    datetime.now().isoformat(),
                    symbol,
                    side,
                    volume,
                    f"{entry_price:.5f}",
                    '',  # Exit price (empty for open trade)
                    f"{sl:.5f}" if sl else 0,
                    f"{tp:.5f}" if tp else 0,
                    '',  # Profit (empty for open trade)
                    0,   # Commission
                    0,   # Swap
                    'OPEN',
                    '',  # Close time
                    '',  # Duration
                    ''   # Pips
                ])
            
            logger.info(f"📝 Trade logged: {symbol} {side} {volume} @ {entry_price:.5f}")
        
        except Exception as e:
            logger.error(f"Error logging trade: {e}")
    
    def update_trade_close(self, ticket, exit_price, profit, commission=0, swap=0):
        """Update trade when closed (read, modify, write)"""
        try:
            # Read all trades
            trades = []
            with open(self.trades_file, 'r', newline='') as f:
                reader = csv.reader(f)
                header = next(reader)
                trades = [header] + list(reader)
            
            # Find and update the trade
            updated = False
            for i, row in enumerate(trades[1:], start=1):
                if row[0] == str(ticket) and row[12] == 'OPEN':  # Match ticket and status
                    entry_time = datetime.fromisoformat(row[1])
                    close_time = datetime.now()
                    duration = (close_time - entry_time).total_seconds()
                    
                    # Calculate pips
                    entry_price = float(row[5])
                    side = row[3]
                    if side == 'BUY':
                        pips = (exit_price - entry_price) * 10000
                    else:
                        pips = (entry_price - exit_price) * 10000
                    
                    # Update row
                    trades[i][6] = f"{exit_price:.5f}"  # Exit price
                    trades[i][9] = f"{profit:.2f}"       # Profit
                    trades[i][10] = f"{commission:.2f}"  # Commission
                    trades[i][11] = f"{swap:.2f}"        # Swap
                    trades[i][12] = 'CLOSED'             # Status
                    trades[i][13] = close_time.isoformat()  # Close time
                    trades[i][14] = f"{duration:.1f}"    # Duration
                    trades[i][15] = f"{pips:.1f}"        # Pips
                    
                    updated = True
                    break
            
            if updated:
                # Write back to file
                with open(self.trades_file, 'w', newline='') as f:
                    writer = csv.writer(f)
                    writer.writerows(trades)
                
                logger.info(f"📝 Trade closed: Ticket {ticket} | P&L: ${profit:.2f}")
            else:
                logger.warning(f"Trade {ticket} not found for update")
        
        except Exception as e:
            logger.error(f"Error updating trade close: {e}")
    
    def log_tick(self, tick_data):
        """Log tick data to CSV"""
        if not self.log_ticks:
            return
        
        try:
            with open(self.ticks_file, 'a', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    datetime.now().isoformat(),
                    tick_data.get('symbol', 'XAUUSD'),
                    f"{tick_data['bid']:.5f}",
                    f"{tick_data['ask']:.5f}",
                    f"{tick_data.get('last', 0):.5f}",
                    tick_data.get('volume', 0),
                    f"{tick_data['spread']:.5f}",
                    f"{tick_data.get('spread_points', 0):.2f}"
                ])
        
        except Exception as e:
            logger.error(f"Error logging tick: {e}")
    
    def log_signal(self, signal):
        """Log trading signal to CSV (NULL-SAFE - FIXED)"""
        try:
            # Extract values with None handling
            entry_price = signal.get('entry_price')
            stop_loss = signal.get('stop_loss')
            take_profit = signal.get('take_profit')
            lot_size = signal.get('lot_size', 0)
            confidence = signal.get('confidence', 0)
            action = signal.get('action', 'UNKNOWN')
            side = signal.get('side', '')
            reason = signal.get('reason', '')
            
            # Format prices safely (handle None)
            entry_str = f"{entry_price:.5f}" if entry_price is not None else "0.00000"
            sl_str = f"{stop_loss:.5f}" if stop_loss is not None else "0.00000"
            tp_str = f"{take_profit:.5f}" if take_profit is not None else "0.00000"
            
            # Format other values safely
            lot_str = f"{lot_size:.2f}" if lot_size is not None else "0.00"
            conf_str = f"{confidence:.2f}" if confidence is not None else "0.00"
            
            with open(self.signals_file, 'a', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    datetime.now().isoformat(),
                    action,
                    side if side else '',
                    entry_str,
                    lot_str,
                    sl_str,
                    tp_str,
                    conf_str,
                    reason if reason else '',
                    1 if action in ['BUY', 'SELL'] else 0
                ])
        
        except Exception as e:
            # Silent fail to prevent spam
            pass
    
    def log_event(self, event_type, description, data=None):
        """Log system event to CSV"""
        try:
            with open(self.events_file, 'a', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    datetime.now().isoformat(),
                    event_type,
                    description,
                    json.dumps(data) if data else ''
                ])
            
            logger.info(f"📋 Event logged: {event_type} - {description}")
        
        except Exception as e:
            logger.error(f"Error logging event: {e}")
    
    def update_daily_performance(self, metrics):
        """Update daily performance metrics"""
        try:
            today = datetime.now().strftime('%Y-%m-%d')
            
            # Read existing data
            performance_data = []
            if os.path.exists(self.performance_file):
                with open(self.performance_file, 'r', newline='') as f:
                    reader = csv.reader(f)
                    header = next(reader)
                    performance_data = [header] + list(reader)
            else:
                performance_data = [[
                    'Date', 'Total_Trades', 'Winning_Trades', 'Losing_Trades',
                    'Daily_PnL', 'Equity', 'Balance', 'Max_Drawdown',
                    'Win_Rate', 'Profit_Factor', 'Avg_Profit', 'Best_Trade', 'Worst_Trade'
                ]]
            
            # Check if today's entry exists
            today_exists = False
            for i, row in enumerate(performance_data[1:], start=1):
                if row[0] == today:
                    # Update existing row
                    performance_data[i] = [
                        today,
                        metrics.get('total_trades', 0),
                        metrics.get('winning_trades', 0),
                        metrics.get('losing_trades', 0),
                        f"{metrics.get('daily_pnl', 0):.2f}",
                        f"{metrics.get('equity', 0):.2f}",
                        f"{metrics.get('balance', 0):.2f}",
                        f"{metrics.get('max_drawdown', 0):.2f}",
                        f"{metrics.get('win_rate', 0):.2f}",
                        f"{metrics.get('profit_factor', 0):.2f}",
                        f"{metrics.get('avg_profit', 0):.2f}",
                        f"{metrics.get('best_trade', 0):.2f}",
                        f"{metrics.get('worst_trade', 0):.2f}"
                    ]
                    today_exists = True
                    break
            
            # Add new row if doesn't exist
            if not today_exists:
                performance_data.append([
                    today,
                    metrics.get('total_trades', 0),
                    metrics.get('winning_trades', 0),
                    metrics.get('losing_trades', 0),
                    f"{metrics.get('daily_pnl', 0):.2f}",
                    f"{metrics.get('equity', 0):.2f}",
                    f"{metrics.get('balance', 0):.2f}",
                    f"{metrics.get('max_drawdown', 0):.2f}",
                    f"{metrics.get('win_rate', 0):.2f}",
                    f"{metrics.get('profit_factor', 0):.2f}",
                    f"{metrics.get('avg_profit', 0):.2f}",
                    f"{metrics.get('best_trade', 0):.2f}",
                    f"{metrics.get('worst_trade', 0):.2f}"
                ])
            
            # Write back
            with open(self.performance_file, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerows(performance_data)
        
        except Exception as e:
            logger.error(f"Error updating performance: {e}")
    
    def get_today_trades(self):
        """Get all trades for today"""
        try:
            if not os.path.exists(self.trades_file):
                return []
            
            today = datetime.now().strftime('%Y-%m-%d')
            trades = []
            
            with open(self.trades_file, 'r', newline='') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    trade_date = row['Timestamp'].split('T')[0]
                    if trade_date == today:
                        trades.append(row)
            
            return trades
        
        except Exception as e:
            logger.error(f"Error getting today's trades: {e}")
            return []
    
    def get_all_trades(self, limit=1000):
        """Get recent trades"""
        try:
            if not os.path.exists(self.trades_file):
                return []
            
            trades = []
            
            with open(self.trades_file, 'r', newline='') as f:
                reader = csv.DictReader(f)
                trades = list(reader)
            
            # Return last N trades
            return trades[-limit:] if len(trades) > limit else trades
        
        except Exception as e:
            logger.error(f"Error getting all trades: {e}")
            return []
    
    def get_performance_stats(self, days=30):
        """Get performance statistics from trades CSV"""
        try:
            if not os.path.exists(self.trades_file):
                return self._empty_stats()
            
            import pandas as pd
            
            # Read trades
            df = pd.read_csv(self.trades_file)
            
            if len(df) == 0:
                return self._empty_stats()
            
            # Filter closed trades from last N days
            df['Timestamp'] = pd.to_datetime(df['Timestamp'])
            cutoff_date = datetime.now() - pd.Timedelta(days=days)
            df = df[(df['Status'] == 'CLOSED') & (df['Timestamp'] >= cutoff_date)]
            
            if len(df) == 0:
                return self._empty_stats()
            
            # Calculate statistics
            total_trades = len(df)
            winning_trades = len(df[df['Profit'].astype(float) > 0])
            losing_trades = len(df[df['Profit'].astype(float) < 0])
            total_profit = df['Profit'].astype(float).sum()
            avg_profit = df['Profit'].astype(float).mean()
            best_trade = df['Profit'].astype(float).max()
            worst_trade = df['Profit'].astype(float).min()
            
            gross_profit = df[df['Profit'].astype(float) > 0]['Profit'].astype(float).sum()
            gross_loss = abs(df[df['Profit'].astype(float) < 0]['Profit'].astype(float).sum())
            
            win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0
            profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else 0
            
            return {
                'total_trades': total_trades,
                'winning_trades': winning_trades,
                'losing_trades': losing_trades,
                'total_profit': total_profit,
                'avg_profit': avg_profit,
                'best_trade': best_trade,
                'worst_trade': worst_trade,
                'gross_profit': gross_profit,
                'gross_loss': gross_loss,
                'win_rate': win_rate,
                'profit_factor': profit_factor
            }
        
        except Exception as e:
            logger.error(f"Error getting performance stats: {e}")
            return self._empty_stats()
    
    def _empty_stats(self):
        """Return empty statistics"""
        return {
            'total_trades': 0,
            'winning_trades': 0,
            'losing_trades': 0,
            'total_profit': 0,
            'avg_profit': 0,
            'best_trade': 0,
            'worst_trade': 0,
            'gross_profit': 0,
            'gross_loss': 0,
            'win_rate': 0,
            'profit_factor': 0
        }
    
    def export_summary_report(self):
        """Export summary report to CSV"""
        try:
            stats = self.get_performance_stats(days=9999)  # All time
            
            report_file = os.path.join(self.base_path, f'summary_report_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv')
            
            with open(report_file, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(['Metric', 'Value'])
                
                for key, value in stats.items():
                    if isinstance(value, float):
                        writer.writerow([key.replace('_', ' ').title(), f"{value:.2f}"])
                    else:
                        writer.writerow([key.replace('_', ' ').title(), value])
            
            logger.info(f"📊 Summary report exported: {report_file}")
            return report_file
        
        except Exception as e:
            logger.error(f"Error exporting summary: {e}")
            return None
