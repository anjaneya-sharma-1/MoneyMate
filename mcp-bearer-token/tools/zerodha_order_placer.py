from mcp import ErrorData, McpError
try:
    from mcp.types import INVALID_PARAMS, INTERNAL_ERROR  # type: ignore  # noqa
except Exception:
    INVALID_PARAMS = -32602  # type: ignore
    INTERNAL_ERROR = -32603  # type: ignore
from pydantic import BaseModel, Field
from typing import Dict, Any
import sqlite3
from datetime import datetime
import uuid

class ZerodhaOrderPlacerInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")
    symbol: str = Field(description="Stock symbol (e.g., RELIANCE, TCS)")
    quantity: int = Field(gt=0, description="Number of shares to trade")
    order_type: str = Field(description="Order type (BUY, SELL)")
    price: float = Field(gt=0, description="Order price in INR", default=0)
    order_variety: str = Field(default="MARKET", description="Order variety (MARKET, LIMIT)")

class ZerodhaOrderPlacer:
    def __init__(self, api_key: str, secret: str, user_id: str, password: str, pin: str):
        self.api_key = api_key
        self.secret = secret
        self.user_id = user_id
        self.password = password
        self.pin = pin
        self.name = "zerodha_order_placer"
        self.description = "Place buy/sell orders via Zerodha API"
        self.db_path = "moneymate.db"

    def _validate_user_exists(self, user_id: str) -> bool:
        """Check if user exists in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        return result is not None

    def _init_orders_table(self):
        """Initialize orders table for storing trade orders"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS trade_orders (
                order_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                order_type TEXT NOT NULL,
                price REAL,
                order_variety TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                placed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                executed_at TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )
        ''')
        conn.commit()
        conn.close()

    def _simulate_zerodha_order(self, symbol: str, quantity: int, order_type: str, price: float, order_variety: str) -> Dict[str, Any]:
        """Simulate Zerodha order placement"""
        # In a real implementation, you would use the actual Zerodha API
        # This is a simulation for demonstration purposes
        
        import random
        import time
        
        # Simulate order processing time
        time.sleep(0.1)
        
        # Simulate order success/failure (90% success rate)
        success = random.random() > 0.1
        
        if success:
            # Simulate execution price variation
            if order_variety == "MARKET":
                execution_price = price * random.uniform(0.98, 1.02)  # ±2% variation
            else:
                execution_price = price
            
            order_status = "executed"
            execution_time = datetime.now().isoformat()
        else:
            execution_price = 0
            order_status = "rejected"
            execution_time = None
        
        return {
            "success": success,
            "order_status": order_status,
            "execution_price": execution_price,
            "execution_time": execution_time,
            "order_id": f"ZERODHA_{int(time.time())}_{random.randint(1000, 9999)}"
        }

    def _store_order(self, user_id: str, symbol: str, quantity: int, order_type: str, 
                     price: float, order_variety: str, order_id: str, status: str):
        """Store order details in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO trade_orders 
            (order_id, user_id, symbol, quantity, order_type, price, order_variety, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (order_id, user_id, symbol, quantity, order_type, price, order_variety, status))
        
        conn.commit()
        conn.close()

    def _format_currency(self, amount: float) -> str:
        """Format amount in INR style with lakhs/crores"""
        if amount >= 10000000:  # 1 crore
            return f"₹{amount/10000000:.2f} crore"
        elif amount >= 100000:  # 1 lakh
            return f"₹{amount/100000:.2f} lakh"
        else:
            return f"₹{amount:,.2f}"

    def _validate_order(self, symbol: str, quantity: int, order_type: str, price: float, order_variety: str) -> Dict[str, Any]:
        """Validate order parameters"""
        errors = []
        warnings = []
        
        # Symbol validation
        if not symbol or len(symbol) < 2:
            errors.append("Invalid stock symbol")
        
        # Quantity validation
        if quantity <= 0:
            errors.append("Quantity must be positive")
        elif quantity % 1 != 0:
            errors.append("Quantity must be a whole number")
        
        # Order type validation
        if order_type.upper() not in ["BUY", "SELL"]:
            errors.append("Order type must be BUY or SELL")
        
        # Price validation
        if order_variety == "LIMIT" and price <= 0:
            errors.append("Limit orders must have a valid price")
        
        # Order variety validation
        if order_variety.upper() not in ["MARKET", "LIMIT"]:
            errors.append("Order variety must be MARKET or LIMIT")
        
        # Warnings
        if quantity > 10000:
            warnings.append("Large order quantity - consider breaking into smaller orders")
        
        if order_type.upper() == "SELL":
            warnings.append("Ensure you have sufficient shares to sell")
        
        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings
        }

    async def run(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        try:
            validated = ZerodhaOrderPlacerInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Validate user exists
            if not self._validate_user_exists(validated.user_id):
                return {
                    "success": False,
                    "message": "Invalid user ID. Please login again.",
                    "order_id": None
                }

            # Initialize orders table
            self._init_orders_table()
            
            # Validate order parameters
            validation = self._validate_order(
                validated.symbol, validated.quantity, validated.order_type, 
                validated.price, validated.order_variety
            )
            
            if not validation["valid"]:
                return {
                    "success": False,
                    "message": "Order validation failed",
                    "errors": validation["errors"],
                    "order_id": None
                }
            
            # Place order with Zerodha API (simulated)
            order_result = self._simulate_zerodha_order(
                validated.symbol, validated.quantity, validated.order_type,
                validated.price, validated.order_variety
            )
            
            if order_result["success"]:
                # Store order in database
                self._store_order(
                    validated.user_id, validated.symbol, validated.quantity,
                    validated.order_type, validated.price, validated.order_variety,
                    order_result["order_id"], order_result["order_status"]
                )
                
                # Calculate order value
                order_value = validated.quantity * (order_result["execution_price"] or validated.price)
                
                return {
                    "success": True,
                    "message": f"{validated.order_type} order placed successfully!",
                    "order_details": {
                        "order_id": order_result["order_id"],
                        "symbol": validated.symbol,
                        "quantity": validated.quantity,
                        "order_type": validated.order_type,
                        "price": validated.price,
                        "formatted_price": self._format_currency(validated.price),
                        "order_variety": validated.order_variety,
                        "order_value": order_value,
                        "formatted_order_value": self._format_currency(order_value)
                    },
                    "execution_details": {
                        "status": order_result["order_status"],
                        "execution_price": order_result["execution_price"],
                        "formatted_execution_price": self._format_currency(order_result["execution_price"]) if order_result["execution_price"] else "N/A",
                        "execution_time": order_result["execution_time"]
                    },
                    "warnings": validation["warnings"],
                    "placed_at": datetime.now().isoformat(),
                    "note": "Order simulation successful. Connect real Zerodha API for actual trading."
                }
            else:
                return {
                    "success": False,
                    "message": "Order placement failed",
                    "order_id": None,
                    "errors": ["Order was rejected by Zerodha API"],
                    "warnings": validation["warnings"]
                }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Order placement failed: {str(e)}"))
