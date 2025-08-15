from mcp import ErrorData, McpError
try:
    from mcp.types import INVALID_PARAMS, INTERNAL_ERROR  # type: ignore  # noqa
except Exception:
    INVALID_PARAMS = -32602  # type: ignore
    INTERNAL_ERROR = -32603  # type: ignore
from pydantic import BaseModel, Field
from typing import Dict, Any
import sqlite3
from datetime import datetime, timedelta

class AffordabilityCheckerInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")
    purchase_amount: float = Field(gt=0, description="Amount of planned purchase in INR")
    category: str = Field(description="Purchase category")
    urgency: str = Field(default="medium", description="Purchase urgency (low, medium, high)")

class AffordabilityChecker:
    def __init__(self):
        self.name = "affordability_checker"
        self.description = "Check if a planned purchase fits within budget and financial goals"
        self.db_path = "moneymate.db"

    def _validate_user_exists(self, user_id: str) -> bool:
        """Check if user exists in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        return result is not None

    def _get_current_budgets(self, user_id: str) -> Dict[str, Any]:
        """Get current budgets for the user"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT category, amount, period FROM budgets 
            WHERE user_id = ? AND period = 'monthly'
        ''', (user_id,))
        
        budgets = {}
        for row in cursor.fetchall():
            category, amount, period = row
            budgets[category.lower()] = {"amount": amount, "period": period}
        
        conn.close()
        return budgets

    def _get_current_month_expenses(self, user_id: str, category: str = None) -> Dict[str, Any]:
        """Get current month expenses for a category or total"""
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
        
        if category and category.lower() != "total":
            cursor.execute('''
                SELECT SUM(amount) FROM expenses 
                WHERE user_id = ? AND category = ? AND date >= ? AND date < ?
            ''', (user_id, category, start_date, end_date))
        else:
            cursor.execute('''
                SELECT SUM(amount) FROM expenses 
                WHERE user_id = ? AND date >= ? AND date < ?
            ''', (user_id, start_date, end_date))
        
        result = cursor.fetchone()
        spent_amount = result[0] if result[0] else 0
        conn.close()
        
        return {
            "period_start": start_date,
            "period_end": end_date,
            "spent_amount": spent_amount
        }

    def _get_savings_goals(self, user_id: str) -> Dict[str, Any]:
        """Get user's savings goals to consider in affordability"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS savings_goals (
                goal_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                goal_name TEXT NOT NULL,
                target_amount REAL NOT NULL,
                current_amount REAL DEFAULT 0,
                target_date TEXT,
                priority TEXT DEFAULT 'medium',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )
        ''')
        conn.commit()
        
        cursor.execute('''
            SELECT goal_name, target_amount, current_amount, target_date, priority
            FROM savings_goals 
            WHERE user_id = ?
        ''', (user_id,))
        
        goals = []
        for row in cursor.fetchall():
            goals.append({
                "goal_name": row[0],
                "target_amount": row[1],
                "current_amount": row[2],
                "target_date": row[3],
                "priority": row[4]
            })
        
        conn.close()
        return goals

    def _calculate_affordability_score(self, purchase_amount: float, budget_amount: float, 
                                     spent_amount: float, urgency: str) -> Dict[str, Any]:
        """Calculate affordability score and recommendations"""
        remaining_budget = budget_amount - spent_amount
        available_for_purchase = remaining_budget - purchase_amount
        
        # Base affordability score (0-100)
        if available_for_purchase >= 0:
            base_score = 100
        elif available_for_purchase >= -purchase_amount * 0.1:  # Within 10% of budget
            base_score = 80
        elif available_for_purchase >= -purchase_amount * 0.25:  # Within 25% of budget
            base_score = 60
        elif available_for_purchase >= -purchase_amount * 0.5:  # Within 50% of budget
            base_score = 40
        else:
            base_score = 20
        
        # Adjust score based on urgency
        urgency_multiplier = {"low": 1.2, "medium": 1.0, "high": 0.8}
        adjusted_score = min(100, base_score * urgency_multiplier.get(urgency, 1.0))
        
        # Determine recommendation
        if adjusted_score >= 80:
            recommendation = "Highly affordable"
            action = "Proceed with purchase"
            risk_level = "Low"
        elif adjusted_score >= 60:
            recommendation = "Moderately affordable"
            action = "Consider waiting or reducing amount"
            risk_level = "Medium"
        elif adjusted_score >= 40:
            recommendation = "Barely affordable"
            action = "Wait for next month or reduce amount"
            risk_level = "High"
        else:
            recommendation = "Not affordable"
            action = "Postpone purchase or save more"
            risk_level = "Very High"
        
        return {
            "affordability_score": round(adjusted_score, 1),
            "recommendation": recommendation,
            "action": action,
            "risk_level": risk_level,
            "remaining_budget": remaining_budget,
            "available_after_purchase": available_for_purchase
        }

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
            validated = AffordabilityCheckerInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Validate user exists
            if not self._validate_user_exists(validated.user_id):
                return {
                    "success": False,
                    "message": "Invalid user ID. Please login again.",
                    "affordability_score": None
                }

            # Get current budgets
            budgets = self._get_current_budgets(validated.user_id)
            
            # Get current month expenses
            category_expenses = self._get_current_month_expenses(validated.user_id, validated.category)
            total_expenses = self._get_current_month_expenses(validated.user_id, "total")
            
            # Get savings goals
            savings_goals = self._get_savings_goals(validated.user_id)
            
            # Check category-specific affordability
            category_affordability = None
            if validated.category.lower() in budgets:
                category_budget = budgets[validated.category.lower()]
                category_affordability = self._calculate_affordability_score(
                    validated.purchase_amount,
                    category_budget["amount"],
                    category_expenses["spent_amount"],
                    validated.urgency
                )
            
            # Check total budget affordability
            total_budget = budgets.get("total", {"amount": 0})
            total_affordability = self._calculate_affordability_score(
                validated.purchase_amount,
                total_budget["amount"],
                total_expenses["spent_amount"],
                validated.urgency
            )
            
            # Calculate impact on savings goals
            total_savings_needed = sum(goal["target_amount"] - goal["current_amount"] for goal in savings_goals)
            savings_impact = "minimal" if validated.purchase_amount < total_savings_needed * 0.1 else "moderate"
            
            # Generate recommendations
            recommendations = []
            if category_affordability and category_affordability["affordability_score"] < 60:
                recommendations.append(f"Consider reducing the purchase amount to stay within your {validated.category} budget")
            
            if total_affordability["affordability_score"] < 60:
                recommendations.append("This purchase may impact your overall monthly budget significantly")
            
            if savings_impact == "moderate":
                recommendations.append("Consider how this purchase affects your savings goals")
            
            if validated.urgency == "low":
                recommendations.append("Since this is not urgent, consider waiting until next month")
            
            return {
                "success": True,
                "purchase_details": {
                    "amount": validated.purchase_amount,
                    "formatted_amount": self._format_currency(validated.purchase_amount),
                    "category": validated.category,
                    "urgency": validated.urgency
                },
                "category_affordability": category_affordability,
                "total_affordability": total_affordability,
                "budget_status": {
                    "category_budget": budgets.get(validated.category.lower(), {"amount": 0}),
                    "total_budget": total_budget,
                    "category_spent": category_expenses["spent_amount"],
                    "total_spent": total_expenses["spent_amount"]
                },
                "savings_impact": {
                    "impact_level": savings_impact,
                    "total_savings_needed": total_savings_needed,
                    "formatted_savings_needed": self._format_currency(total_savings_needed),
                    "active_goals": len(savings_goals)
                },
                "recommendations": recommendations,
                "analysis_date": datetime.now().isoformat()
            }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Affordability check failed: {str(e)}"))
