from mcp import ErrorData, McpError
try:
    from mcp.types import INVALID_PARAMS, INTERNAL_ERROR  # type: ignore  # noqa
except Exception:
    INVALID_PARAMS = -32602  # type: ignore
    INTERNAL_ERROR = -32603  # type: ignore
from pydantic import BaseModel, Field
from typing import Dict, Any, List
import sqlite3
from datetime import datetime
import json

class ZerodhaPortfolioFetcherInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")

class ZerodhaPortfolioFetcher:
    def __init__(self, api_key: str, secret: str, user_id: str, password: str, pin: str):
        self.api_key = api_key
        self.secret = secret
        self.user_id = user_id
        self.password = password
        self.pin = pin
        self.name = "zerodha_portfolio_fetcher"
        self.description = "Fetch live holdings and P&L from Zerodha API"
        self.db_path = "moneymate.db"

    def _validate_user_exists(self, user_id: str) -> bool:
        """Check if user exists in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        return result is not None

    def _init_portfolio_table(self):
        """Initialize portfolio table for storing holdings"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS portfolio_holdings (
                holding_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                average_price REAL NOT NULL,
                current_price REAL,
                pnl REAL,
                pnl_percentage REAL,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )
        ''')
        conn.commit()
        conn.close()

    def _simulate_zerodha_api_call(self) -> Dict[str, Any]:
        """Simulate Zerodha API call for portfolio data"""
        # In a real implementation, you would use the actual Zerodha API
        # This is a simulation for demonstration purposes
        
        import random
        
        # Simulate some common Indian stocks
        stocks = [
            {"symbol": "RELIANCE", "name": "Reliance Industries Ltd", "quantity": 100, "avg_price": 2450.50, "current_price": 2520.75},
            {"symbol": "TCS", "name": "Tata Consultancy Services Ltd", "quantity": 50, "avg_price": 3850.25, "current_price": 3920.50},
            {"symbol": "HDFCBANK", "name": "HDFC Bank Ltd", "quantity": 200, "avg_price": 1650.75, "current_price": 1680.25},
            {"symbol": "INFY", "name": "Infosys Ltd", "quantity": 75, "avg_price": 1450.00, "current_price": 1480.50},
            {"symbol": "ICICIBANK", "name": "ICICI Bank Ltd", "quantity": 150, "avg_price": 920.50, "current_price": 945.75}
        ]
        
        portfolio_data = {
            "holdings": [],
            "total_investment": 0,
            "current_value": 0,
            "total_pnl": 0,
            "total_pnl_percentage": 0
        }
        
        for stock in stocks:
            # Add some random variation to current prices
            variation = random.uniform(-0.05, 0.05)  # ±5% variation
            stock["current_price"] = stock["avg_price"] * (1 + variation)
            
            # Calculate P&L
            investment = stock["quantity"] * stock["avg_price"]
            current_value = stock["quantity"] * stock["current_price"]
            pnl = current_value - investment
            pnl_percentage = (pnl / investment) * 100 if investment > 0 else 0
            
            holding = {
                "symbol": stock["symbol"],
                "name": stock["name"],
                "quantity": stock["quantity"],
                "average_price": stock["avg_price"],
                "current_price": stock["current_price"],
                "investment": investment,
                "current_value": current_value,
                "pnl": pnl,
                "pnl_percentage": pnl_percentage
            }
            
            portfolio_data["holdings"].append(holding)
            portfolio_data["total_investment"] += investment
            portfolio_data["current_value"] += current_value
            portfolio_data["total_pnl"] += pnl
        
        if portfolio_data["total_investment"] > 0:
            portfolio_data["total_pnl_percentage"] = (portfolio_data["total_pnl"] / portfolio_data["total_investment"]) * 100
        
        return portfolio_data

    def _store_portfolio_data(self, user_id: str, portfolio_data: Dict[str, Any]):
        """Store portfolio data in database"""
        import uuid
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Clear existing holdings for this user
        cursor.execute("DELETE FROM portfolio_holdings WHERE user_id = ?", (user_id,))
        
        # Insert new holdings
        for holding in portfolio_data["holdings"]:
            holding_id = str(uuid.uuid4())
            cursor.execute('''
                INSERT INTO portfolio_holdings 
                (holding_id, user_id, symbol, quantity, average_price, current_price, pnl, pnl_percentage)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                holding_id, user_id, holding["symbol"], holding["quantity"],
                holding["average_price"], holding["current_price"], holding["pnl"], holding["pnl_percentage"]
            ))
        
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

    def _generate_portfolio_insights(self, portfolio_data: Dict[str, Any]) -> List[str]:
        """Generate insights about the portfolio"""
        insights = []
        
        if not portfolio_data["holdings"]:
            insights.append("No holdings found in portfolio")
            return insights
        
        # Top performer
        top_performer = max(portfolio_data["holdings"], key=lambda x: x["pnl_percentage"])
        insights.append(f"Top performer: {top_performer['symbol']} with {top_performer['pnl_percentage']:.2f}% gain")
        
        # Worst performer
        worst_performer = min(portfolio_data["holdings"], key=lambda x: x["pnl_percentage"])
        insights.append(f"Needs attention: {worst_performer['symbol']} with {worst_performer['pnl_percentage']:.2f}% return")
        
        # Overall portfolio performance
        if portfolio_data["total_pnl"] > 0:
            insights.append(f"Portfolio is in profit: {self._format_currency(portfolio_data['total_pnl'])} ({portfolio_data['total_pnl_percentage']:.2f}%)")
        else:
            insights.append(f"Portfolio is at loss: {self._format_currency(abs(portfolio_data['total_pnl']))} ({abs(portfolio_data['total_pnl_percentage']):.2f}%)")
        
        # Diversification
        num_holdings = len(portfolio_data["holdings"])
        if num_holdings >= 10:
            insights.append("Good diversification with 10+ stocks")
        elif num_holdings >= 5:
            insights.append("Moderate diversification - consider adding more stocks")
        else:
            insights.append("Low diversification - consider expanding portfolio")
        
        return insights

    async def run(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        try:
            validated = ZerodhaPortfolioFetcherInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Validate user exists
            if not self._validate_user_exists(validated.user_id):
                return {
                    "success": False,
                    "message": "Invalid user ID. Please login again.",
                    "portfolio_data": None
                }

            # Initialize portfolio table
            self._init_portfolio_table()
            
            # Fetch portfolio data from Zerodha API (simulated)
            portfolio_data = self._simulate_zerodha_api_call()
            
            # Store data in database
            self._store_portfolio_data(validated.user_id, portfolio_data)
            
            # Generate insights
            insights = self._generate_portfolio_insights(portfolio_data)
            
            return {
                "success": True,
                "message": "Portfolio data fetched successfully!",
                "portfolio_summary": {
                    "total_holdings": len(portfolio_data["holdings"]),
                    "total_investment": portfolio_data["total_investment"],
                    "formatted_investment": self._format_currency(portfolio_data["total_investment"]),
                    "current_value": portfolio_data["current_value"],
                    "formatted_current_value": self._format_currency(portfolio_data["current_value"]),
                    "total_pnl": portfolio_data["total_pnl"],
                    "formatted_pnl": self._format_currency(portfolio_data["total_pnl"]),
                    "total_pnl_percentage": portfolio_data["total_pnl_percentage"],
                    "status": "profit" if portfolio_data["total_pnl"] > 0 else "loss" if portfolio_data["total_pnl"] < 0 else "breakeven"
                },
                "holdings": portfolio_data["holdings"],
                "insights": insights,
                "last_updated": datetime.now().isoformat(),
                "note": "Data is simulated for demonstration. Connect real Zerodha API for live data."
            }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Portfolio fetching failed: {str(e)}"))
