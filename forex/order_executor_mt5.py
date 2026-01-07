# order_executor_mt5.py - Execute orders on MT5 (FULLY FIXED - FINAL VERSION)
import MetaTrader5 as mt5
from datetime import datetime
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class OrderExecutor:
    def __init__(self, config, mt5_connector, csv_logger):
        self.config = config
        self.mt5 = mt5_connector
        self.csv_logger = csv_logger
        self.symbol = config['trading']['symbol']
        self.magic_number = config['execution']['magic_number']
        self.mode = config['trading']['mode']
        
        # Paper trading tracking
        self.paper_ticket_counter = 0
        self.paper_positions = {}
        
        logger.info(f"✅ Order Executor initialized (Mode: {self.mode.upper()})")
    
    def place_market_order(self, signal):
        """Place market order based on signal"""
        try:
            if signal['action'] not in ['BUY', 'SELL']:
                return None
            
            side = signal['side']
            entry_price = signal['entry_price']
            lot_size = signal['lot_size']
            sl = signal['stop_loss']
            tp = signal['take_profit']
            
            # Validate
            if entry_price <= 0 or lot_size <= 0:
                logger.error("Invalid order parameters")
                return None
            
            # Paper trading mode
            if self.mode == 'paper':
                return self._execute_paper_order(signal)
            
            # Live trading mode
            logger.info(f"📤 Sending {side} order: {lot_size} lots @ {entry_price}")
            
            # Determine order type
            order_type = mt5.ORDER_TYPE_BUY if side == 'BUY' else mt5.ORDER_TYPE_SELL
            
            # Auto-detect broker's supported fill type
            symbol_info = mt5.symbol_info(self.symbol)
            if symbol_info is None:
                logger.error(f"Failed to get symbol info for {self.symbol}")
                return None
            
            # Get supported filling modes
            filling_mode = symbol_info.filling_mode
            
            # Choose best available fill type
            if filling_mode & 1:  # FOK supported (bit 0)
                fill_type = mt5.ORDER_FILLING_FOK
                fill_name = "FOK"
            elif filling_mode & 2:  # IOC supported (bit 1)
                fill_type = mt5.ORDER_FILLING_IOC
                fill_name = "IOC"
            else:  # RETURN as fallback
                fill_type = mt5.ORDER_FILLING_RETURN
                fill_name = "RETURN"
            
            logger.info(f"📋 Auto-detected fill type: {fill_name}")
            
            # Prepare order request
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": self.symbol,
                "volume": lot_size,
                "type": order_type,
                "price": entry_price,
                "sl": sl,
                "tp": tp,
                "deviation": self.config['execution']['deviation'],
                "magic": self.magic_number,
                "comment": self.config['execution']['comment'],
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": fill_type,
            }
            
            # Send order
            result = mt5.order_send(request)
            
            if result is None:
                logger.error("❌ Order send failed: No result")
                return None
            
            if result.retcode != mt5.TRADE_RETCODE_DONE:
                logger.error(f"❌ Order failed: {result.retcode} - {result.comment}")
                return None
            
            # Success
            order_info = {
                'ticket': result.order,
                'side': side,
                'symbol': self.symbol,
                'volume': lot_size,
                'entry_price': result.price,
                'sl': sl,
                'tp': tp,
                'time': datetime.now(),
                'type': side
            }
            
            logger.info(f"✅ Order placed: Ticket {result.order} @ {result.price}")
            
            # Log to CSV with correct signature
            self.csv_logger.log_trade(
                symbol=order_info['symbol'],
                side=order_info['side'],
                volume=order_info['volume'],
                entry_price=order_info['entry_price'],
                sl=order_info['sl'],
                tp=order_info['tp'],
                ticket=order_info['ticket']
            )
            
            return order_info
            
        except Exception as e:
            logger.error(f"❌ Order execution error: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def _execute_paper_order(self, signal):
        """Execute paper (simulated) order"""
        self.paper_ticket_counter += 1
        ticket = self.paper_ticket_counter
        
        order_info = {
            'ticket': ticket,
            'side': signal['side'],
            'symbol': self.symbol,
            'volume': signal['lot_size'],
            'entry_price': signal['entry_price'],
            'sl': signal['stop_loss'],
            'tp': signal['take_profit'],
            'time': datetime.now(),
            'type': signal['side']
        }
        
        # Store paper position
        self.paper_positions[ticket] = order_info
        
        logger.info(f"🎮 PAPER order executed: Ticket {ticket} @ {signal['entry_price']}")
        
        # Log to CSV with correct signature
        self.csv_logger.log_trade(
            symbol=order_info['symbol'],
            side=order_info['side'],
            volume=order_info['volume'],
            entry_price=order_info['entry_price'],
            sl=order_info['sl'],
            tp=order_info['tp'],
            ticket=order_info['ticket']
        )
        
        return order_info
    
    def close_position(self, ticket):
        """Close position by ticket"""
        try:
            if self.mode == 'paper':
                if ticket in self.paper_positions:
                    pos = self.paper_positions[ticket]
                    logger.info(f"🎮 PAPER position closed: Ticket {ticket}")
                    del self.paper_positions[ticket]
                    return True
                return False
            
            # Live mode - close position
            positions = mt5.positions_get(ticket=ticket)
            if not positions or len(positions) == 0:
                logger.warning(f"Position {ticket} not found")
                return False
            
            position = positions[0]
            
            # Determine close order type
            close_type = mt5.ORDER_TYPE_SELL if position.type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_BUY
            
            # Get current price
            tick = mt5.symbol_info_tick(self.symbol)
            close_price = tick.bid if close_type == mt5.ORDER_TYPE_SELL else tick.ask
            
            # Auto-detect fill type
            symbol_info = mt5.symbol_info(self.symbol)
            filling_mode = symbol_info.filling_mode
            
            if filling_mode & 1:
                fill_type = mt5.ORDER_FILLING_FOK
            elif filling_mode & 2:
                fill_type = mt5.ORDER_FILLING_IOC
            else:
                fill_type = mt5.ORDER_FILLING_RETURN
            
            # Close request
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": self.symbol,
                "volume": position.volume,
                "type": close_type,
                "position": ticket,
                "price": close_price,
                "deviation": self.config['execution']['deviation'],
                "magic": self.magic_number,
                "comment": "Close by bot",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": fill_type,
            }
            
            result = mt5.order_send(request)
            
            if result.retcode != mt5.TRADE_RETCODE_DONE:
                logger.error(f"❌ Close failed: {result.retcode}")
                return False
            
            logger.info(f"✅ Position closed: Ticket {ticket}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Close position error: {e}")
            return False
    
    def close_all_positions(self):
        """Close all open positions"""
        try:
            if self.mode == 'paper':
                count = len(self.paper_positions)
                self.paper_positions.clear()
                logger.info(f"🎮 Closed {count} paper positions")
                return
            
            positions = mt5.positions_get(symbol=self.symbol)
            if not positions:
                logger.info("No positions to close")
                return
            
            closed = 0
            for position in positions:
                if position.magic == self.magic_number:
                    if self.close_position(position.ticket):
                        closed += 1
            
            logger.info(f"✅ Closed {closed} positions")
            
        except Exception as e:
            logger.error(f"❌ Close all positions error: {e}")
    
    def update_trailing_stop(self, position, current_price):
        """Update trailing stop for position"""
        try:
            # Skip in paper mode
            if self.mode == 'paper':
                return
            
            # Get trailing stop config
            trailing_pips = self.config['risk'].get('trailing_stop_pips', 0)
            if trailing_pips <= 0:
                return
            
            # Calculate new stop loss
            symbol_info = mt5.symbol_info(self.symbol)
            if symbol_info is None:
                return
                
            digits = symbol_info.digits
            pip_size = 0.01 if digits == 3 else 0.0001
            trailing_distance = trailing_pips * pip_size
            
            # Get position type
            pos_type = position.get('type', position.get('side', 'BUY'))
            current_sl = position.get('sl', 0)
            current_tp = position.get('tp', 0)
            ticket = position.get('ticket', 0)
            
            if pos_type == 'BUY' or pos_type == mt5.ORDER_TYPE_BUY:
                new_sl = current_price - trailing_distance
                if new_sl > current_sl:
                    self._modify_position(ticket, new_sl, current_tp)
            else:  # SELL
                new_sl = current_price + trailing_distance
                if new_sl < current_sl or current_sl == 0:
                    self._modify_position(ticket, new_sl, current_tp)
                    
        except Exception as e:
            logger.error(f"Trailing stop error: {e}")
    
    def _modify_position(self, ticket, new_sl, tp):
        """Modify position SL/TP"""
        try:
            # Auto-detect fill type
            symbol_info = mt5.symbol_info(self.symbol)
            if symbol_info is None:
                return False
                
            filling_mode = symbol_info.filling_mode
            
            if filling_mode & 1:
                fill_type = mt5.ORDER_FILLING_FOK
            elif filling_mode & 2:
                fill_type = mt5.ORDER_FILLING_IOC
            else:
                fill_type = mt5.ORDER_FILLING_RETURN
            
            request = {
                "action": mt5.TRADE_ACTION_SLTP,
                "position": ticket,
                "sl": new_sl,
                "tp": tp,
                "magic": self.magic_number,
                "type_filling": fill_type,
            }
            
            result = mt5.order_send(request)
            if result and result.retcode == mt5.TRADE_RETCODE_DONE:
                logger.info(f"✅ Trailing stop updated: Ticket {ticket}, New SL: {new_sl}")
                return True
            return False
            
        except Exception as e:
            logger.error(f"Modify position error: {e}")
            return False
    
    def get_open_positions(self):
        """Get all open positions"""
        try:
            if self.mode == 'paper':
                return list(self.paper_positions.values())
            
            positions = mt5.positions_get(symbol=self.symbol)
            if not positions:
                return []
            
            result = []
            for pos in positions:
                if pos.magic == self.magic_number:
                    result.append({
                        'ticket': pos.ticket,
                        'symbol': pos.symbol,
                        'type': 'BUY' if pos.type == mt5.ORDER_TYPE_BUY else 'SELL',
                        'volume': pos.volume,
                        'entry_price': pos.price_open,
                        'current_price': pos.price_current,
                        'sl': pos.sl,
                        'tp': pos.tp,
                        'profit': pos.profit,
                        'time': datetime.fromtimestamp(pos.time)
                    })
            
            return result
            
        except Exception as e:
            logger.error(f"Get positions error: {e}")
            return []
