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
import uuid

class RecurringExpenseManagerInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")
    action: str = Field(description="Action to perform (add, list, update, delete)")
    expense_name: str = Field(default="", description="Name of recurring expense")
    amount: float = Field(gt=0, description="Amount in INR", default=0)
    frequency: str = Field(default="monthly", description="Frequency (monthly, weekly, yearly)")
    next_due: str = Field(default="", description="Next due date (YYYY-MM-DD)")

class RecurringExpenseManager:
    def __init__(self):
        self.name = "recurring_expense_manager"
        self.description = "Track and remind about recurring payments and subscriptions"
        self.db_path = "moneymate.db"

    def _validate_user_exists(self, user_id: str) -> bool:
        """Check if user exists in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        return result is not None

    def _init_recurring_expenses_table(self):
        """Initialize recurring expenses table"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS recurring_expenses (
                expense_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                expense_name TEXT NOT NULL,
                amount REAL NOT NULL,
                frequency TEXT NOT NULL,
                next_due TEXT NOT NULL,
                category TEXT DEFAULT 'subscription',
                description TEXT,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )
        ''')
        conn.commit()
        conn.close()

    def _add_recurring_expense(self, user_id: str, expense_name: str, amount: float, 
                              frequency: str, next_due: str, category: str = "subscription", 
                              description: str = "") -> str:
        """Add a new recurring expense"""
        expense_id = str(uuid.uuid4())
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO recurring_expenses 
            (expense_id, user_id, expense_name, amount, frequency, next_due, category, description)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (expense_id, user_id, expense_name, amount, frequency, next_due, category, description))
        conn.commit()
        conn.close()
        
        return expense_id

    def _get_all_recurring_expenses(self, user_id: str) -> List[Dict[str, Any]]:
        """Get all recurring expenses for a user"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT expense_id, expense_name, amount, frequency, next_due, category, description, 
                   is_active, created_at, last_updated
            FROM recurring_expenses 
            WHERE user_id = ? AND is_active = 1
            ORDER BY next_due ASC
        ''', (user_id,))
        
        expenses = []
        for row in cursor.fetchall():
            expense = {
                "expense_id": row[0],
                "expense_name": row[1],
                "amount": row[2],
                "frequency": row[3],
                "next_due": row[4],
                "category": row[5],
                "description": row[6],
                "is_active": row[7],
                "created_at": row[8],
                "last_updated": row[9]
            }
            
            # Calculate days until due
            try:
                due_date = datetime.strptime(expense["next_due"], "%Y-%m-%d")
                days_until_due = (due_date - datetime.now()).days
                expense["days_until_due"] = days_until_due
                expense["status"] = self._get_due_status(days_until_due)
            except:
                expense["days_until_due"] = None
                expense["status"] = "unknown"
            
            expenses.append(expense)
        
        conn.close()
        return expenses

    def _get_due_status(self, days_until_due: int) -> str:
        """Determine the status of a recurring expense based on due date"""
        if days_until_due < 0:
            return "overdue"
        elif days_until_due == 0:
            return "due_today"
        elif days_until_due <= 3:
            return "due_soon"
        elif days_until_due <= 7:
            return "due_this_week"
        else:
            return "upcoming"

    def _update_recurring_expense(self, expense_id: str, updates: Dict[str, Any]) -> bool:
        """Update a recurring expense"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Build update query dynamically
            update_fields = []
            values = []
            for field, value in updates.items():
                if field in ["expense_name", "amount", "frequency", "next_due", "category", "description"]:
                    update_fields.append(f"{field} = ?")
                    values.append(value)
            
            if update_fields:
                update_fields.append("last_updated = CURRENT_TIMESTAMP")
                query = f"UPDATE recurring_expenses SET {', '.join(update_fields)} WHERE expense_id = ?"
                values.append(expense_id)
                
                cursor.execute(query, values)
                conn.commit()
                conn.close()
                return True
            
            conn.close()
            return False
            
        except Exception:
            return False

    def _delete_recurring_expense(self, expense_id: str) -> bool:
        """Soft delete a recurring expense by setting is_active to 0"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE recurring_expenses 
                SET is_active = 0, last_updated = CURRENT_TIMESTAMP
                WHERE expense_id = ?
            ''', (expense_id,))
            conn.commit()
            conn.close()
            return True
        except Exception:
            return False

    def _calculate_next_due_date(self, current_due: str, frequency: str) -> str:
        """Calculate the next due date based on frequency"""
        try:
            current_date = datetime.strptime(current_due, "%Y-%m-%d")
            
            if frequency == "weekly":
                next_date = current_date + timedelta(weeks=1)
            elif frequency == "monthly":
                # Add one month (approximate)
                if current_date.month == 12:
                    next_date = current_date.replace(year=current_date.year + 1, month=1)
                else:
                    next_date = current_date.replace(month=current_date.month + 1)
            elif frequency == "yearly":
                next_date = current_date.replace(year=current_date.year + 1)
            else:
                next_date = current_date + timedelta(days=30)  # Default to monthly
            
            return next_date.strftime("%Y-%m-%d")
        except:
            return current_due

    def _get_upcoming_expenses(self, expenses: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Get expenses that are due soon or overdue"""
        upcoming = []
        for expense in expenses:
            if expense["status"] in ["overdue", "due_today", "due_soon", "due_this_week"]:
                upcoming.append(expense)
        return sorted(upcoming, key=lambda x: x.get("days_until_due", 999))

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
            validated = RecurringExpenseManagerInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Validate user exists
            if not self._validate_user_exists(validated.user_id):
                return {
                    "success": False,
                    "message": "Invalid user ID. Please login again.",
                    "expenses": None
                }

            # Initialize recurring expenses table
            self._init_recurring_expenses_table()
            
            action = validated.action.lower()
            
            if action == "add":
                # Add new recurring expense
                if not all([validated.expense_name, validated.amount, validated.frequency, validated.next_due]):
                    return {
                        "success": False,
                        "message": "Expense name, amount, frequency, and next due date are required.",
                        "expense_id": None
                    }
                
                expense_id = self._add_recurring_expense(
                    validated.user_id, validated.expense_name, validated.amount,
                    validated.frequency, validated.next_due
                )
                
                return {
                    "success": True,
                    "message": f"Recurring expense '{validated.expense_name}' added successfully!",
                    "action": "add",
                    "expense_id": expense_id,
                    "expense_details": {
                        "expense_name": validated.expense_name,
                        "amount": validated.amount,
                        "formatted_amount": self._format_currency(validated.amount),
                        "frequency": validated.frequency,
                        "next_due": validated.next_due
                    }
                }
            
            elif action == "list":
                # List all recurring expenses
                expenses = self._get_all_recurring_expenses(validated.user_id)
                upcoming_expenses = self._get_upcoming_expenses(expenses)
                
                total_monthly = sum(exp["amount"] for exp in expenses if exp["frequency"] == "monthly")
                total_yearly = sum(exp["amount"] for exp in expenses if exp["frequency"] == "yearly")
                
                return {
                    "success": True,
                    "message": "Recurring expenses retrieved successfully!",
                    "action": "list",
                    "expenses": expenses,
                    "summary": {
                        "total_expenses": len(expenses),
                        "total_monthly": total_monthly,
                        "formatted_monthly": self._format_currency(total_monthly),
                        "total_yearly": total_yearly,
                        "formatted_yearly": self._format_currency(total_yearly),
                        "upcoming_count": len(upcoming_expenses)
                    },
                    "upcoming_expenses": upcoming_expenses
                }
            
            elif action == "update":
                # Update existing recurring expense
                if not validated.expense_name:
                    return {
                        "success": False,
                        "message": "Expense name is required for updates.",
                        "updated": False
                    }
                
                # Find expense by name
                expenses = self._get_all_recurring_expenses(validated.user_id)
                target_expense = None
                for expense in expenses:
                    if expense["expense_name"].lower() == validated.expense_name.lower():
                        target_expense = expense
                        break
                
                if not target_expense:
                    return {
                        "success": False,
                        "message": f"Recurring expense '{validated.expense_name}' not found.",
                        "updated": False
                    }
                
                # Prepare updates
                updates = {}
                if validated.amount > 0:
                    updates["amount"] = validated.amount
                if validated.frequency:
                    updates["frequency"] = validated.frequency
                if validated.next_due:
                    updates["next_due"] = validated.next_due
                
                if updates and self._update_recurring_expense(target_expense["expense_id"], updates):
                    return {
                        "success": True,
                        "message": f"Recurring expense '{validated.expense_name}' updated successfully!",
                        "action": "update",
                        "expense_id": target_expense["expense_id"],
                        "updates": updates
                    }
                else:
                    return {
                        "success": False,
                        "message": "No valid updates provided or update failed.",
                        "updated": False
                    }
            
            elif action == "delete":
                # Delete recurring expense
                if not validated.expense_name:
                    return {
                        "success": False,
                        "message": "Expense name is required for deletion.",
                        "deleted": False
                    }
                
                # Find expense by name
                expenses = self._get_all_recurring_expenses(validated.user_id)
                target_expense = None
                for expense in expenses:
                    if expense["expense_name"].lower() == validated.expense_name.lower():
                        target_expense = expense
                        break
                
                if not target_expense:
                    return {
                        "success": False,
                        "message": f"Recurring expense '{validated.expense_name}' not found.",
                        "deleted": False
                    }
                
                if self._delete_recurring_expense(target_expense["expense_id"]):
                    return {
                        "success": True,
                        "message": f"Recurring expense '{validated.expense_name}' deleted successfully!",
                        "action": "delete",
                        "expense_id": target_expense["expense_id"]
                    }
                else:
                    return {
                        "success": False,
                        "message": "Failed to delete recurring expense.",
                        "deleted": False
                    }
            
            else:
                return {
                    "success": False,
                    "message": f"Invalid action '{validated.action}'. Use 'add', 'list', 'update', or 'delete'.",
                    "expenses": None
                }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Recurring expense management failed: {str(e)}"))
