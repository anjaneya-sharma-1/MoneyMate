from mcp import ErrorData, McpError
try:
    from mcp.types import INVALID_PARAMS, INTERNAL_ERROR  # type: ignore  # noqa
except Exception:
    INVALID_PARAMS = -32602  # type: ignore
    INTERNAL_ERROR = -32603  # type: ignore
from pydantic import BaseModel, Field
from typing import Dict, Any
import sqlite3
import uuid
from datetime import datetime

class ExpenseLoggerInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")
    amount: float = Field(gt=0, description="Expense amount in INR")
    category: str = Field(description="Expense category (e.g., food, transport, entertainment)")
    description: str = Field(description="Brief description of the expense")
    date: str = Field(description="Date of expense (YYYY-MM-DD format)")
    payment_method: str = Field(default="cash", description="Payment method used")

class ExpenseLogger:
    def __init__(self):
        self.name = "expense_logger"
        self.description = "Log expenses into database with user_id context"
        self.db_path = "moneymate.db"

    def _init_database(self):
        """Initialize SQLite database with expenses table"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS expenses (
                expense_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                amount REAL NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                date TEXT NOT NULL,
                payment_method TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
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
            validated = ExpenseLoggerInput(**inputs)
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
                    "expense_id": None
                }

            # Generate unique expense ID
            expense_id = str(uuid.uuid4())
            
            # Store expense in database
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO expenses (expense_id, user_id, amount, category, description, date, payment_method)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                expense_id, 
                validated.user_id, 
                validated.amount, 
                validated.category, 
                validated.description, 
                validated.date, 
                validated.payment_method
            ))
            conn.commit()
            conn.close()

            return {
                "success": True,
                "message": f"Expense logged successfully: {validated.description}",
                "expense_id": expense_id,
                "amount": validated.amount,
                "formatted_amount": self._format_currency(validated.amount),
                "category": validated.category,
                "description": validated.description,
                "date": validated.date,
                "payment_method": validated.payment_method,
                "logged_at": datetime.now().isoformat()
            }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Expense logging failed: {str(e)}"))
