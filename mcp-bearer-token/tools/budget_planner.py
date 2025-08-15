from mcp import ErrorData, McpError
try:
    from mcp.types import INVALID_PARAMS, INTERNAL_ERROR  # type: ignore  # noqa
except Exception:
    INVALID_PARAMS = -32602  # type: ignore
    INTERNAL_ERROR = -32603  # type: ignore
from pydantic import BaseModel, Field
from typing import Dict, Any, List
import sqlite3
from datetime import datetime, timedelta

class BudgetPlannerInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")
    category: str = Field(description="Budget category (or 'total' for overall budget)")
    amount: float = Field(gt=0, description="Budget amount in INR")
    period: str = Field(default="monthly", description="Budget period (monthly, weekly, yearly)")

class BudgetPlanner:
    def __init__(self):
        self.name = "budget_planner"
        self.description = "Set or update budgets per category or total monthly budget"
        self.db_path = "moneymate.db"

    def _init_database(self):
        """Initialize SQLite database with budgets table"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS budgets (
                budget_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL,
                period TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id),
                UNIQUE(user_id, category, period)
            )
        ''')
        conn.commit()
        conn.close()

    def _validate_user_exists(self, user_id: str) -> bool:
        """Check if user exists in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        return result is not None

    def _get_existing_budget(self, user_id: str, category: str, period: str) -> Dict[str, Any]:
        """Get existing budget for a category and period"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT budget_id, amount, created_at, updated_at
            FROM budgets 
            WHERE user_id = ? AND category = ? AND period = ?
        ''', (user_id, category, period))
        result = cursor.fetchone()
        conn.close()
        
        if result:
            return {
                "budget_id": result[0],
                "amount": result[1],
                "created_at": result[2],
                "updated_at": result[3]
            }
        return None

    def _update_budget(self, budget_id: str, new_amount: float) -> bool:
        """Update existing budget amount"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE budgets 
                SET amount = ?, updated_at = CURRENT_TIMESTAMP
                WHERE budget_id = ?
            ''', (new_amount, budget_id))
            conn.commit()
            conn.close()
            return True
        except Exception:
            return False

    def _create_budget(self, user_id: str, category: str, amount: float, period: str) -> str:
        """Create new budget and return budget ID"""
        import uuid
        budget_id = str(uuid.uuid4())
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO budgets (budget_id, user_id, category, amount, period)
            VALUES (?, ?, ?, ?, ?)
        ''', (budget_id, user_id, category, amount, period))
        conn.commit()
        conn.close()
        
        return budget_id

    def _get_budget_utilization(self, user_id: str, category: str, period: str) -> Dict[str, Any]:
        """Get current budget utilization for the period"""
        try:
            # For now, we'll get monthly utilization
            # In a real implementation, you'd calculate based on the period
            current_month = datetime.now().strftime("%Y-%m")
            current_year = datetime.now().year
            
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Get start and end dates for current period
            if period == "monthly":
                start_date = f"{current_year}-{current_month.split('-')[1]}-01"
                if int(current_month.split('-')[1]) == 12:
                    end_date = f"{current_year + 1}-01-01"
                else:
                    end_date = f"{current_year}-{int(current_month.split('-')[1]) + 1:02d}-01"
            elif period == "weekly":
                # Calculate week start and end
                today = datetime.now()
                week_start = today - timedelta(days=today.weekday())
                week_end = week_start + timedelta(days=7)
                start_date = week_start.strftime("%Y-%m-%d")
                end_date = week_end.strftime("%Y-%m-%d")
            else:  # yearly
                start_date = f"{current_year}-01-01"
                end_date = f"{current_year + 1}-01-01"
            
            # Get expenses for the period
            if category.lower() == "total":
                cursor.execute('''
                    SELECT SUM(amount) FROM expenses 
                    WHERE user_id = ? AND date >= ? AND date < ?
                ''', (user_id, start_date, end_date))
            else:
                cursor.execute('''
                    SELECT SUM(amount) FROM expenses 
                    WHERE user_id = ? AND category = ? AND date >= ? AND date < ?
                ''', (user_id, category, start_date, end_date))
            
            result = cursor.fetchone()
            spent_amount = result[0] if result[0] else 0
            conn.close()
            
            return {
                "period_start": start_date,
                "period_end": end_date,
                "spent_amount": spent_amount
            }
            
        except Exception:
            return {"period_start": "N/A", "period_end": "N/A", "spent_amount": 0}

    def _format_currency(self, amount: float) -> str:
        """Format amount in INR style with lakhs/crores"""
        if amount >= 10000000:  # 1 crore
            return f"₹{amount/10000000:.2f} crore"
        elif amount >= 100000:  # 1 lakh
            return f"₹{amount/100000:.2f} lakh"
        else:
            return f"₹{amount:,.2f}"

    async def run(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        try:
            validated = BudgetPlannerInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Initialize database
            self._init_database()

            # Validate user exists
            if not self._validate_user_exists(validated.user_id):
                return {
                    "success": False,
                    "message": "Invalid user ID. Please login again.",
                    "budget_id": None
                }

            # Check if budget already exists
            existing_budget = self._get_existing_budget(validated.user_id, validated.category, validated.period)
            
            if existing_budget:
                # Update existing budget
                if self._update_budget(existing_budget["budget_id"], validated.amount):
                    budget_id = existing_budget["budget_id"]
                    action = "updated"
                    old_amount = existing_budget["amount"]
                else:
                    return {
                        "success": False,
                        "message": "Failed to update budget.",
                        "budget_id": None
                    }
            else:
                # Create new budget
                budget_id = self._create_budget(validated.user_id, validated.category, validated.amount, validated.period)
                action = "created"
                old_amount = None

            # Get budget utilization
            utilization = self._get_budget_utilization(validated.user_id, validated.category, validated.period)
            
            # Calculate remaining budget
            remaining_budget = validated.amount - utilization["spent_amount"]
            utilization_percentage = (utilization["spent_amount"] / validated.amount * 100) if validated.amount > 0 else 0

            return {
                "success": True,
                "message": f"Budget {action} successfully!",
                "budget_id": budget_id,
                "action": action,
                "category": validated.category,
                "amount": validated.amount,
                "formatted_amount": self._format_currency(validated.amount),
                "period": validated.period,
                "old_amount": old_amount,
                "formatted_old_amount": self._format_currency(old_amount) if old_amount else None,
                "utilization": {
                    "spent": utilization["spent_amount"],
                    "formatted_spent": self._format_currency(utilization["spent_amount"]),
                    "remaining": remaining_budget,
                    "formatted_remaining": self._format_currency(remaining_budget),
                    "percentage_used": utilization_percentage,
                    "status": "over_budget" if remaining_budget < 0 else "under_budget" if remaining_budget > 0 else "at_budget"
                },
                "period_info": {
                    "start": utilization["period_start"],
                    "end": utilization["period_end"]
                },
                "updated_at": datetime.now().isoformat()
            }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Budget planning failed: {str(e)}"))
