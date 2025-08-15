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

class InvestmentSummaryInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")

class InvestmentSummary:
    def __init__(self):
        self.name = "investment_summary"
        self.description = "Combine portfolio data with other assets for comprehensive net worth"
        self.db_path = "moneymate.db"

    def _validate_user_exists(self, user_id: str) -> bool:
        """Check if user exists in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        return result is not None

    def _init_assets_table(self):
        """Initialize assets table for storing other financial assets"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS financial_assets (
                asset_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                asset_type TEXT NOT NULL,
                asset_name TEXT NOT NULL,
                current_value REAL NOT NULL,
                description TEXT,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )
        ''')
        conn.commit()
        conn.close()

    def _get_portfolio_value(self, user_id: str) -> Dict[str, Any]:
        """Get current portfolio value from portfolio holdings"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT SUM(current_value), SUM(average_price * quantity), COUNT(*)
            FROM portfolio_holdings 
            WHERE user_id = ?
        ''', (user_id,))
        result = cursor.fetchone()
        conn.close()
        
        if result and result[0]:
            current_value = result[0]
            invested_amount = result[1]
            num_holdings = result[2]
            pnl = current_value - invested_amount
            pnl_percentage = (pnl / invested_amount * 100) if invested_amount > 0 else 0
            
            return {
                "current_value": current_value,
                "invested_amount": invested_amount,
                "pnl": pnl,
                "pnl_percentage": pnl_percentage,
                "num_holdings": num_holdings
            }
        return {
            "current_value": 0,
            "invested_amount": 0,
            "pnl": 0,
            "pnl_percentage": 0,
            "num_holdings": 0
        }

    def _get_other_assets(self, user_id: str) -> List[Dict[str, Any]]:
        """Get other financial assets (FDs, mutual funds, etc.)"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT asset_type, asset_name, current_value, description, last_updated
            FROM financial_assets 
            WHERE user_id = ?
            ORDER BY current_value DESC
        ''', (user_id,))
        
        assets = []
        for row in cursor.fetchall():
            assets.append({
                "asset_type": row[0],
                "asset_name": row[1],
                "current_value": row[2],
                "description": row[3],
                "last_updated": row[4]
            })
        conn.close()
        return assets

    def _get_savings_goals(self, user_id: str) -> Dict[str, Any]:
        """Get savings goals progress"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT SUM(target_amount), SUM(current_amount), COUNT(*)
            FROM savings_goals 
            WHERE user_id = ?
        ''', (user_id,))
        result = cursor.fetchone()
        conn.close()
        
        if result and result[0]:
            target_amount = result[0]
            current_amount = result[1]
            num_goals = result[2]
            progress_percentage = (current_amount / target_amount * 100) if target_amount > 0 else 0
            
            return {
                "target_amount": target_amount,
                "current_amount": current_amount,
                "progress_percentage": progress_percentage,
                "num_goals": num_goals
            }
        return {
            "target_amount": 0,
            "current_amount": 0,
            "progress_percentage": 0,
            "num_goals": 0
        }

    def _get_monthly_expenses(self, user_id: str) -> float:
        """Get current month expenses for net worth calculation"""
        current_month = datetime.now().strftime("%Y-%m")
        current_year = datetime.now().year
        month_num = int(current_month.split('-')[1])
        
        start_date = f"{current_year}-{month_num:02d}-01"
        if month_num == 12:
            end_date = f"{current_year + 1}-01-01"
        else:
            end_date = f"{current_year}-{month_num + 1:02d}-01"
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT SUM(amount) FROM expenses 
            WHERE user_id = ? AND date >= ? AND date < ?
        ''', (user_id, start_date, end_date))
        
        result = cursor.fetchone()
        monthly_expenses = result[0] if result[0] else 0
        conn.close()
        
        return monthly_expenses

    def _format_currency(self, amount: float) -> str:
        """Format amount in INR style with lakhs/crores"""
        if amount >= 10000000:  # 1 crore
            return f"₹{amount/10000000:.2f} crore"
        elif amount >= 100000:  # 1 lakh
            return f"₹{amount/100000:.2f} lakh"
        else:
            return f"₹{amount:,.2f}"

    def _generate_net_worth_insights(self, portfolio_data: Dict[str, Any], 
                                   other_assets: List[Dict[str, Any]], 
                                   savings_data: Dict[str, Any], 
                                   total_assets: float) -> List[str]:
        """Generate insights about net worth and financial health"""
        insights = []
        
        # Portfolio insights
        if portfolio_data["num_holdings"] > 0:
            if portfolio_data["pnl"] > 0:
                insights.append(f"Portfolio is performing well with {portfolio_data['pnl_percentage']:.2f}% returns")
            else:
                insights.append(f"Portfolio needs attention with {abs(portfolio_data['pnl_percentage']):.2f}% decline")
        
        # Asset diversification
        if other_assets:
            asset_types = set(asset["asset_type"] for asset in other_assets)
            if len(asset_types) >= 3:
                insights.append("Good asset diversification across multiple types")
            else:
                insights.append("Consider diversifying into more asset types")
        
        # Savings progress
        if savings_data["num_goals"] > 0:
            if savings_data["progress_percentage"] >= 80:
                insights.append("Excellent progress on savings goals!")
            elif savings_data["progress_percentage"] >= 50:
                insights.append("Good progress on savings goals - keep it up!")
            else:
                insights.append("Focus on increasing savings to meet your goals")
        
        # Net worth perspective
        if total_assets > 1000000:  # 10 lakhs
            insights.append("Strong net worth foundation - consider long-term investment strategies")
        elif total_assets > 100000:  # 1 lakh
            insights.append("Building net worth - focus on consistent saving and investing")
        else:
            insights.append("Starting your wealth journey - every rupee saved counts!")
        
        return insights

    async def run(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        try:
            validated = InvestmentSummaryInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Validate user exists
            if not self._validate_user_exists(validated.user_id):
                return {
                    "success": False,
                    "message": "Invalid user ID. Please login again.",
                    "net_worth": None
                }

            # Initialize assets table
            self._init_assets_table()
            
            # Get portfolio value
            portfolio_data = self._get_portfolio_value(validated.user_id)
            
            # Get other assets
            other_assets = self._get_other_assets(validated.user_id)
            other_assets_total = sum(asset["current_value"] for asset in other_assets)
            
            # Get savings goals
            savings_data = self._get_savings_goals(validated.user_id)
            
            # Get monthly expenses
            monthly_expenses = self._get_monthly_expenses(validated.user_id)
            
            # Calculate total net worth
            total_assets = portfolio_data["current_value"] + other_assets_total + savings_data["current_amount"]
            
            # Generate insights
            insights = self._generate_net_worth_insights(
                portfolio_data, other_assets, savings_data, total_assets
            )
            
            return {
                "success": True,
                "message": "Investment summary generated successfully!",
                "net_worth_summary": {
                    "total_net_worth": total_assets,
                    "formatted_net_worth": self._format_currency(total_assets),
                    "breakdown": {
                        "portfolio": portfolio_data["current_value"],
                        "formatted_portfolio": self._format_currency(portfolio_data["current_value"]),
                        "other_assets": other_assets_total,
                        "formatted_other_assets": self._format_currency(other_assets_total),
                        "savings": savings_data["current_amount"],
                        "formatted_savings": self._format_currency(savings_data["current_amount"])
                    }
                },
                "portfolio_details": portfolio_data,
                "other_assets": other_assets,
                "savings_progress": savings_data,
                "monthly_expenses": monthly_expenses,
                "formatted_monthly_expenses": self._format_currency(monthly_expenses),
                "insights": insights,
                "generated_at": datetime.now().isoformat()
            }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Investment summary generation failed: {str(e)}"))
