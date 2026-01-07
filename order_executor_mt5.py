# order_executor_mt5.py - MT5 Order Execution Engine
import MetaTrader5 as mt5
from datetime import datetime
import logging
import time
import threading

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class OrderExecutor:
    def __init__(self, config, mt5_connector, database):
        self.config = config
        self.mt5 = mt5_connector
        self.db = database
        
        self.symbol = config['trading']['symbol']
        self.magic_number = config['execution']['magic_number']
        self.deviation = config['execution']['deviation']
        self.comment = config['execution']['comment']
        
        # Order tracking
        self.pending_orders = {}
        self.filled_orders = {}
        self.order_lock = threading.Lock()
        
        logger.info("✅ Order Executor initialized")
    
    def place_market_order(self, signal):
        """Place market order based on signal"""
        try:
            symbol_info = self.mt5.get_symbol_info()
            if symbol_info is None:
                logger.error("Cannot get symbol info")
                return None
            
            # Prepare order parameters
            lot_size = signal['lot_size']
            side = signal['side']
            
            # Determine order type
            if side == 'BUY':
                order_type = mt5.ORDER_TYPE_BUY
                price = symbol_info['ask']
                sl = signal.get('stop_loss', 0)
                tp = signal.get('take_profit', 0)
            elif side == 'SELL':
                order_type = mt5.ORDER_TYPE_SELL
                price = symbol_info['bid']
                sl = signal.get('stop_loss', 0)
                tp = signal.get('take_profit', 0)
            else:
                logger.error(f"Invalid side: {side}")
                return None
            
            # Build request
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": self.symbol,
                "volume": lot_size,
                "type": order_type,
                "price": price,
                "sl": sl,
                "tp": tp,
                "deviation": self.deviation,
                "magic": self.magic_number,
                "comment": self.comment,
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC,
            }
            
            # Send order
            logger.info(f"📤 Sending {side} order: {lot_size} lots @ {price:.5f}")
            
            if self.config['trading']['mode'] == 'paper':
                # Paper trading mode
                return self.simulate_order_execution(request, signal)
            else:
                # Live trading mode
                result = mt5.order_send(request)
                
                if result is None:
                    logger.error(f"❌ Order failed: {mt5.last_error()}")
                    return None
                
                if result.retcode != mt5.TRADE_RETCODE_DONE:
                    logger.error(f"❌ Order failed: {result.retcode} - {result.comment}")
                    return None
                
                # Order successful
                order_data = {
                    'ticket': result.order,
                    'symbol': self.symbol,
                    'type': side,
                    'volume': lot_size,
                    'price': result.price,
                    'sl': sl,
                    'tp': tp,
                    'time': datetime.now(),
                    'comment': self.comment,
                    'profit': 0
                }
                
                with self.order_lock:
                    self.filled_orders[result.order] = order_data
                
                logger.info(f"✅ Order executed: Ticket {result.order} @ {result.price:.5f}")
                
                # Log to database
                self.db.log_trade(
                    symbol=self.symbol,
                    side=side,
                    volume=lot_size,
                    entry_price=result.price,
                    sl=sl,
                    tp=tp,
                    ticket=result.order
                )
                
                return order_data
                
        except Exception as e:
            logger.error(f"❌ Order execution error: {e}")
            return None
    
    def simulate_order_execution(self, request, signal):
        """Simulate order execution for paper trading"""
        ticket = int(time.time() * 1000) % 1000000
        
        order_data = {
            'ticket': ticket,
            'symbol': request['symbol'],
            'type': signal['side'],
            'volume': request['volume'],
            'price': request['price'],
            'sl': request['sl'],
            'tp': request['tp'],
            'time': datetime.now(),
            'comment': f"PAPER_{request['comment']}",
            'profit': 0
        }
        
        with self.order_lock:
            self.filled_orders[ticket] = order_data
        
        logger.info(f"🎮 PAPER order executed: Ticket {ticket} @ {request['price']:.5f}")
        
        # Log to database
        self.db.log_trade(
            symbol=self.symbol,
            side=signal['side'],
            volume=request['volume'],
            entry_price=request['price'],
            sl=request['sl'],
            tp=request['tp'],
            ticket=ticket
        )
        
        return order_data
    
    def close_position(self, ticket):
        """Close specific position by ticket"""
        try:
            # Get position
            position = mt5.positions_get(ticket=ticket)
            
            if position is None or len(position) == 0:
                logger.error(f"Position {ticket} not found")
                return False
            
            position = position[0]
            
            # Determine closing order type
            if position.type == mt5.ORDER_TYPE_BUY:
                order_type = mt5.ORDER_TYPE_SELL
                price = mt5.symbol_info_tick(self.symbol).bid
            else:
                order_type = mt5.ORDER_TYPE_BUY
                price = mt5.symbol_info_tick(self.symbol).ask
            
            # Build close request
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": self.symbol,
                "volume": position.volume,
                "type": order_type,
                "position": ticket,
                "price": price,
                "deviation": self.deviation,
                "magic": self.magic_number,
                "comment": f"Close_{self.comment}",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC,
            }
            
            if self.config['trading']['mode'] == 'paper':
                logger.info(f"🎮 PAPER position closed: Ticket {ticket}")
                return True
            
            # Send close order
            result = mt5.order_send(request)
            
            if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
                logger.error(f"❌ Close order failed: {result.comment if result else 'Unknown'}")
                return False
            
            logger.info(f"✅ Position closed: Ticket {ticket} | P&L: ${position.profit:.2f}")
            
            # Update database
            self.db.update_trade_close(
                ticket=ticket,
                exit_price=price,
                profit=position.profit
            )
            
            return True
            
        except Exception as e:
            logger.error(f"❌ Error closing position: {e}")
            return False
    
    def close_all_positions(self):
        """Close all open positions"""
        logger.warning("⚠️ Closing all positions...")
        
        positions = self.mt5.get_positions()
        
        for pos in positions:
            self.close_position(pos['ticket'])
        
        logger.info(f"✅ Closed {len(positions)} positions")
    
    def modify_position(self, ticket, sl=None, tp=None):
        """Modify SL/TP of existing position"""
        try:
            position = mt5.positions_get(ticket=ticket)
            
            if position is None or len(position) == 0:
                logger.error(f"Position {ticket} not found")
                return False
            
            position = position[0]
            
            request = {
                "action": mt5.TRADE_ACTION_SLTP,
                "symbol": self.symbol,
                "position": ticket,
                "sl": sl if sl is not None else position.sl,
                "tp": tp if tp is not None else position.tp,
            }
            
            if self.config['trading']['mode'] == 'paper':
                logger.info(f"🎮 PAPER position modified: Ticket {ticket}")
                return True
            
            result = mt5.order_send(request)
            
            if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
                logger.error(f"❌ Modify failed: {result.comment if result else 'Unknown'}")
                return False
            
            logger.info(f"✅ Position modified: Ticket {ticket} | SL: {sl} | TP: {tp}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Error modifying position: {e}")
            return False
    
    def update_trailing_stop(self, ticket, trailing_pips):
        """Update trailing stop for position"""
        try:
            position = mt5.positions_get(ticket=ticket)
            
            if position is None or len(position) == 0:
                return False
            
            position = position[0]
            current_price = position.price_current
            open_price = position.price_open
            
            trailing_distance = trailing_pips / 10000
            
            if position.type == mt5.ORDER_TYPE_BUY:
                # For BUY: SL follows price up
                new_sl = current_price - trailing_distance
                if new_sl > position.sl:
                    return self.modify_position(ticket, sl=new_sl)
            else:
                # For SELL: SL follows price down
                new_sl = current_price + trailing_distance
                if new_sl < position.sl or position.sl == 0:
                    return self.modify_position(ticket, sl=new_sl)
            
            return False
            
        except Exception as e:
            logger.error(f"Error updating trailing stop: {e}")
            return False
    
    def get_order_stats(self):
        """Get order statistics"""
        with self.order_lock:
            return {
                'pending': len(self.pending_orders),
                'filled': len(self.filled_orders),
                'total': len(self.filled_orders)
            }
