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
import statistics

class ExpenseAnomalyDetectorInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")
    time_period: str = Field(default="month", description="Time period to analyze (week, month, quarter)")

class ExpenseAnomalyDetector:
    def __init__(self):
        self.name = "expense_anomaly_detector"
        self.description = "Detect unusual spending patterns and flag potential issues"
        self.db_path = "moneymate.db"

    def _validate_user_exists(self, user_id: str) -> bool:
        """Check if user exists in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        return result is not None

    def _get_expenses_for_period(self, user_id: str, time_period: str) -> List[Dict[str, Any]]:
        """Get expenses for the specified time period"""
        end_date = datetime.now()
        
        if time_period == "week":
            start_date = end_date - timedelta(days=7)
        elif time_period == "month":
            start_date = end_date - timedelta(days=30)
        elif time_period == "quarter":
            start_date = end_date - timedelta(days=90)
        else:
            start_date = end_date - timedelta(days=30)  # Default to month
        
        start_date_str = start_date.strftime("%Y-%m-%d")
        end_date_str = end_date.strftime("%Y-%m-%d")
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT amount, category, description, date, payment_method
            FROM expenses 
            WHERE user_id = ? AND date >= ? AND date <= ?
            ORDER BY date DESC
        ''', (user_id, start_date_str, end_date_str))
        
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

    def _detect_amount_anomalies(self, expenses: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Detect expenses with unusually high amounts"""
        if len(expenses) < 3:
            return []
        
        amounts = [exp["amount"] for exp in expenses]
        mean_amount = statistics.mean(amounts)
        std_amount = statistics.stdev(amounts) if len(amounts) > 1 else 0
        
        anomalies = []
        threshold = mean_amount + (2 * std_amount)  # 2 standard deviations
        
        for expense in expenses:
            if expense["amount"] > threshold:
                anomaly_score = (expense["amount"] - mean_amount) / std_amount if std_amount > 0 else 0
                anomalies.append({
                    "type": "high_amount",
                    "expense": expense,
                    "anomaly_score": round(anomaly_score, 2),
                    "threshold": threshold,
                    "mean_amount": mean_amount,
                    "severity": "high" if anomaly_score > 3 else "medium" if anomaly_score > 2 else "low"
                })
        
        return anomalies

    def _detect_category_anomalies(self, expenses: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Detect unusual spending patterns in specific categories"""
        if len(expenses) < 5:
            return []
        
        # Group expenses by category
        category_expenses = {}
        for expense in expenses:
            category = expense["category"].lower()
            if category not in category_expenses:
                category_expenses[category] = []
            category_expenses[category].append(expense)
        
        anomalies = []
        
        for category, cat_expenses in category_expenses.items():
            if len(cat_expenses) < 2:
                continue
            
            amounts = [exp["amount"] for exp in cat_expenses]
            mean_amount = statistics.mean(amounts)
            std_amount = statistics.stdev(amounts) if len(amounts) > 1 else 0
            
            # Check for unusual frequency
            if len(cat_expenses) > 10:  # High frequency
                anomalies.append({
                    "type": "high_frequency",
                    "category": category,
                    "count": len(cat_expenses),
                    "mean_amount": mean_amount,
                    "total_amount": sum(amounts),
                    "severity": "medium"
                })
            
            # Check for unusual amounts in category
            threshold = mean_amount + (1.5 * std_amount) if std_amount > 0 else mean_amount * 2
            for expense in cat_expenses:
                if expense["amount"] > threshold:
                    anomaly_score = (expense["amount"] - mean_amount) / std_amount if std_amount > 0 else 0
                    anomalies.append({
                        "type": "category_amount_anomaly",
                        "expense": expense,
                        "category": category,
                        "anomaly_score": round(anomaly_score, 2),
                        "category_mean": mean_amount,
                        "severity": "high" if anomaly_score > 2 else "medium"
                    })
        
        return anomalies

    def _detect_timing_anomalies(self, expenses: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Detect unusual timing patterns in expenses"""
        if len(expenses) < 3:
            return []
        
        # Group expenses by day
        daily_expenses = {}
        for expense in expenses:
            date = expense["date"]
            if date not in daily_expenses:
                daily_expenses[date] = []
            daily_expenses[date].append(expense)
        
        anomalies = []
        
        # Check for days with unusually high spending
        daily_totals = {date: sum(exp["amount"] for exp in exps) for date, exps in daily_expenses.items()}
        if daily_totals:
            mean_daily = statistics.mean(daily_totals.values())
            std_daily = statistics.stdev(daily_totals.values()) if len(daily_totals) > 1 else 0
            
            for date, total in daily_totals.items():
                if std_daily > 0 and total > mean_daily + (2 * std_daily):
                    anomaly_score = (total - mean_daily) / std_daily
                    anomalies.append({
                        "type": "high_daily_spending",
                        "date": date,
                        "total_amount": total,
                        "anomaly_score": round(anomaly_score, 2),
                        "daily_mean": mean_daily,
                        "severity": "high" if anomaly_score > 3 else "medium"
                    })
        
        # Check for unusual payment method patterns
        payment_methods = {}
        for expense in expenses:
            method = expense["payment_method"]
            if method not in payment_methods:
                payment_methods[method] = []
            payment_methods[method].append(expense)
        
        for method, method_expenses in payment_methods.items():
            if len(method_expenses) > len(expenses) * 0.8:  # More than 80% of expenses
                anomalies.append({
                    "type": "payment_method_concentration",
                    "payment_method": method,
                    "count": len(method_expenses),
                    "percentage": round(len(method_expenses) / len(expenses) * 100, 1),
                    "severity": "low"
                })
        
        return anomalies

    def _generate_anomaly_insights(self, anomalies: List[Dict[str, Any]], expenses: List[Dict[str, Any]]) -> List[str]:
        """Generate insights about detected anomalies"""
        insights = []
        
        if not anomalies:
            insights.append("No unusual spending patterns detected. Your spending looks normal!")
            return insights
        
        # High amount anomalies
        high_amount_anomalies = [a for a in anomalies if a["type"] == "high_amount"]
        if high_amount_anomalies:
            count = len(high_amount_anomalies)
            insights.append(f"Found {count} expense(s) with unusually high amounts")
        
        # Category anomalies
        category_anomalies = [a for a in anomalies if a["type"] == "category_amount_anomaly"]
        if category_anomalies:
            categories = set(a["category"] for a in category_anomalies)
            insights.append(f"Unusual spending detected in categories: {', '.join(categories)}")
        
        # Timing anomalies
        timing_anomalies = [a for a in anomalies if a["type"] == "high_daily_spending"]
        if timing_anomalies:
            insights.append(f"Found {len(timing_anomalies)} day(s) with unusually high spending")
        
        # Overall assessment
        high_severity = len([a for a in anomalies if a["severity"] == "high"])
        if high_severity > 0:
            insights.append(f"⚠️ {high_severity} high-severity anomaly(ies) detected - review these expenses")
        
        return insights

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
            validated = ExpenseAnomalyDetectorInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Validate user exists
            if not self._validate_user_exists(validated.user_id):
                return {
                    "success": False,
                    "message": "Invalid user ID. Please login again.",
                    "anomalies": None
                }

            # Get expenses for the period
            expenses = self._get_expenses_for_period(validated.user_id, validated.time_period)
            
            if not expenses:
                return {
                    "success": True,
                    "message": "No expenses found for the specified period.",
                    "time_period": validated.time_period,
                    "anomalies": [],
                    "insights": ["No expenses to analyze for anomalies"],
                    "summary": {
                        "total_expenses": 0,
                        "total_amount": 0,
                        "anomalies_found": 0
                    }
                }
            
            # Detect different types of anomalies
            amount_anomalies = self._detect_amount_anomalies(expenses)
            category_anomalies = self._detect_category_anomalies(expenses)
            timing_anomalies = self._detect_timing_anomalies(expenses)
            
            # Combine all anomalies
            all_anomalies = amount_anomalies + category_anomalies + timing_anomalies
            
            # Generate insights
            insights = self._generate_anomaly_insights(all_anomalies, expenses)
            
            # Calculate summary statistics
            total_amount = sum(exp["amount"] for exp in expenses)
            avg_amount = total_amount / len(expenses) if expenses else 0
            
            return {
                "success": True,
                "message": "Expense anomaly analysis completed!",
                "time_period": validated.time_period,
                "analysis_summary": {
                    "total_expenses": len(expenses),
                    "total_amount": total_amount,
                    "formatted_total": self._format_currency(total_amount),
                    "average_amount": avg_amount,
                    "formatted_average": self._format_currency(avg_amount),
                    "anomalies_found": len(all_anomalies)
                },
                "anomalies": all_anomalies,
                "anomaly_breakdown": {
                    "amount_anomalies": len(amount_anomalies),
                    "category_anomalies": len(category_anomalies),
                    "timing_anomalies": len(timing_anomalies)
                },
                "insights": insights,
                "expenses_analyzed": expenses[:10],  # Show first 10 expenses
                "analysis_date": datetime.now().isoformat()
            }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Anomaly detection failed: {str(e)}"))
