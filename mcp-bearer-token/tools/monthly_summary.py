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
import calendar

class MonthlySummaryInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")
    month: str = Field(description="Month to analyze (YYYY-MM format)")
    year: int = Field(description="Year to analyze")

class MonthlySummary:
    def __init__(self):
        self.name = "monthly_summary"
        self.description = "Return categorized expense breakdown and spending trends"
        self.db_path = "moneymate.db"

    def _get_monthly_expenses(self, user_id: str, month: str, year: int) -> List[Dict[str, Any]]:
        """Fetch all expenses for a specific month"""
        try:
            # Parse month and year
            month_num = int(month.split('-')[1])
            
            # Get start and end dates for the month
            start_date = f"{year}-{month_num:02d}-01"
            if month_num == 12:
                end_date = f"{year + 1}-01-01"
            else:
                end_date = f"{year}-{month_num + 1:02d}-01"
            
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                SELECT amount, category, description, date, payment_method
                FROM expenses 
                WHERE user_id = ? AND date >= ? AND date < ?
                ORDER BY date DESC
            ''', (user_id, start_date, end_date))
            
            expenses = []
            for row in cursor.fetchall():
                expenses.append({
                    "amount": row[0],
                    "category": row[1],
                    "description": row[2],
                    "date": row[3],
                    "payment_method": row[4]
                })
            
            conn.close()
            return expenses
            
        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Failed to fetch expenses: {str(e)}"))

    def _calculate_category_totals(self, expenses: List[Dict[str, Any]]) -> Dict[str, float]:
        """Calculate total spending per category"""
        category_totals = {}
        for expense in expenses:
            category = expense["category"].lower()
            amount = expense["amount"]
            category_totals[category] = category_totals.get(category, 0) + amount
        return category_totals

    def _get_previous_month_comparison(self, user_id: str, month: str, year: int) -> Dict[str, Any]:
        """Compare with previous month's spending"""
        try:
            month_num = int(month.split('-')[1])
            
            # Calculate previous month
            if month_num == 1:
                prev_month = 12
                prev_year = year - 1
            else:
                prev_month = month_num - 1
                prev_year = year
            
            prev_month_str = f"{prev_year}-{prev_month:02d}"
            
            # Get previous month expenses
            prev_expenses = self._get_monthly_expenses(user_id, prev_month_str, prev_year)
            prev_total = sum(exp["amount"] for exp in prev_expenses)
            
            return {
                "previous_month": f"{prev_year}-{prev_month:02d}",
                "previous_total": prev_total
            }
            
        except Exception:
            return {"previous_month": "N/A", "previous_total": 0}

    def _format_currency(self, amount: float) -> str:
        """Format amount in INR style with lakhs/crores"""
        if amount >= 10000000:  # 1 crore
            return f"₹{amount/10000000:.2f} crore"
        elif amount >= 100000:  # 1 lakh
            return f"₹{amount/100000:.2f} lakh"
        else:
            return f"₹{amount:,.2f}"

    def _generate_insights(self, expenses: List[Dict[str, Any]], category_totals: Dict[str, float], total: float) -> List[str]:
        """Generate spending insights and recommendations"""
        insights = []
        
        if not expenses:
            insights.append("No expenses recorded this month. Great job on saving!")
            return insights
        
        # Top spending category
        if category_totals:
            top_category = max(category_totals, key=category_totals.get)
            top_amount = category_totals[top_category]
            top_percentage = (top_amount / total) * 100
            insights.append(f"Your biggest expense category is {top_category.title()} at {self._format_currency(top_amount)} ({top_percentage:.1f}% of total)")
        
        # Daily average
        if expenses:
            unique_days = len(set(exp["date"] for exp in expenses))
            if unique_days > 0:
                daily_avg = total / unique_days
                insights.append(f"Daily average spending: {self._format_currency(daily_avg)} across {unique_days} active days")
        
        # Payment method analysis
        payment_methods = {}
        for exp in expenses:
            method = exp["payment_method"]
            payment_methods[method] = payment_methods.get(method, 0) + exp["amount"]
        
        if payment_methods:
            preferred_method = max(payment_methods, key=payment_methods.get)
            insights.append(f"Most used payment method: {preferred_method} ({self._format_currency(payment_methods[preferred_method])})")
        
        return insights

    async def run(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        try:
            validated = MonthlySummaryInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Get monthly expenses
            expenses = self._get_monthly_expenses(validated.user_id, validated.month, validated.year)
            
            # Calculate totals
            total_spending = sum(exp["amount"] for exp in expenses)
            category_totals = self._calculate_category_totals(expenses)
            
            # Get previous month comparison
            prev_month_data = self._get_previous_month_comparison(validated.user_id, validated.month, validated.year)
            
            # Generate insights
            insights = self._generate_insights(expenses, category_totals, total_spending)
            
            # Calculate month-over-month change
            month_change = 0
            month_change_percentage = 0
            if prev_month_data["previous_total"] > 0:
                month_change = total_spending - prev_month_data["previous_total"]
                month_change_percentage = (month_change / prev_month_data["previous_total"]) * 100
            
            return {
                "success": True,
                "month": validated.month,
                "year": validated.year,
                "total_spending": total_spending,
                "formatted_total": self._format_currency(total_spending),
                "expense_count": len(expenses),
                "category_breakdown": {
                    category: {
                        "amount": amount,
                        "formatted_amount": self._format_currency(amount),
                        "percentage": (amount / total_spending * 100) if total_spending > 0 else 0
                    }
                    for category, amount in category_totals.items()
                },
                "previous_month_comparison": {
                    "month": prev_month_data["previous_month"],
                    "amount": prev_month_data["previous_total"],
                    "formatted_amount": self._format_currency(prev_month_data["previous_total"]),
                    "change": month_change,
                    "formatted_change": self._format_currency(abs(month_change)),
                    "change_percentage": month_change_percentage,
                    "trend": "increase" if month_change > 0 else "decrease" if month_change < 0 else "same"
                },
                "insights": insights,
                "expenses": expenses[:10],  # Show last 10 expenses
                "generated_at": datetime.now().isoformat()
            }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Monthly summary generation failed: {str(e)}"))
