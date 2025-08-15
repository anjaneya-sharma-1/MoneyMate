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
from groq import Groq

class BudgetQuestionAnswererInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")
    question: str = Field(min_length=1, description="Natural language question about finances")

class BudgetQuestionAnswerer:
    def __init__(self, api_key: str, model: str = "llama3-70b-8192"):
        self.client = Groq(api_key=api_key)
        self.model = model
        self.name = "budget_question_answerer"
        self.description = "Answer natural language budget and expense questions using AI"
        self.db_path = "moneymate.db"

    def _validate_user_exists(self, user_id: str) -> bool:
        """Check if user exists in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        return result is not None

    def _get_user_financial_context(self, user_id: str) -> Dict[str, Any]:
        """Get user's financial context for AI analysis"""
        context = {
            "expenses": [],
            "budgets": [],
            "savings_goals": [],
            "portfolio": {},
            "recurring_expenses": []
        }
        
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Get recent expenses
            cursor.execute('''
                SELECT amount, category, description, date, payment_method
                FROM expenses 
                WHERE user_id = ? 
                ORDER BY date DESC 
                LIMIT 20
            ''', (user_id,))
            
            for row in cursor.fetchall():
                context["expenses"].append({
                    "amount": row[0],
                    "category": row[1],
                    "description": row[2],
                    "date": row[3],
                    "payment_method": row[4]
                })
            
            # Get budgets
            cursor.execute('''
                SELECT category, amount, period
                FROM budgets 
                WHERE user_id = ?
            ''', (user_id,))
            
            for row in cursor.fetchall():
                context["budgets"].append({
                    "category": row[0],
                    "amount": row[1],
                    "period": row[2]
                })
            
            # Get savings goals
            cursor.execute('''
                SELECT goal_name, target_amount, current_amount, progress_percentage
                FROM savings_goals 
                WHERE user_id = ?
            ''', (user_id,))
            
            for row in cursor.fetchall():
                context["savings_goals"].append({
                    "goal_name": row[0],
                    "target_amount": row[1],
                    "current_amount": row[2],
                    "progress_percentage": row[3]
                })
            
            # Get portfolio summary
            cursor.execute('''
                SELECT SUM(current_value), SUM(average_price * quantity), COUNT(*)
                FROM portfolio_holdings 
                WHERE user_id = ?
            ''', (user_id,))
            
            portfolio_result = cursor.fetchone()
            if portfolio_result and portfolio_result[0]:
                context["portfolio"] = {
                    "current_value": portfolio_result[0],
                    "invested_amount": portfolio_result[1],
                    "num_holdings": portfolio_result[2]
                }
            
            # Get recurring expenses
            cursor.execute('''
                SELECT expense_name, amount, frequency, next_due
                FROM recurring_expenses 
                WHERE user_id = ? AND is_active = 1
            ''', (user_id,))
            
            for row in cursor.fetchall():
                context["recurring_expenses"].append({
                    "expense_name": row[0],
                    "amount": row[1],
                    "frequency": row[2],
                    "next_due": row[3]
                })
            
            conn.close()
            
        except Exception:
            pass  # Continue with empty context if database errors occur
        
        return context

    def _format_currency(self, amount: float) -> str:
        """Format amount in INR style with lakhs/crores"""
        if amount >= 10000000:  # 1 crore
            return f"₹{amount/10000000:.2f} crore"
        elif amount >= 100000:  # 1 lakh
            return f"₹{amount/100000:.2f} lakh"
        else:
            return f"₹{amount:,.2f}"

    def _generate_ai_response(self, question: str, financial_context: Dict[str, Any]) -> str:
        """Generate AI response based on user question and financial context"""
        
        # Format financial context for AI
        context_summary = []
        
        if financial_context["expenses"]:
            total_expenses = sum(exp["amount"] for exp in financial_context["expenses"])
            context_summary.append(f"Recent expenses: {self._format_currency(total_expenses)} across {len(financial_context['expenses'])} transactions")
        
        if financial_context["budgets"]:
            total_budget = sum(budget["amount"] for budget in financial_context["budgets"])
            context_summary.append(f"Total budget: {self._format_currency(total_budget)} across {len(financial_context['budgets'])} categories")
        
        if financial_context["savings_goals"]:
            total_target = sum(goal["target_amount"] for goal in financial_context["savings_goals"])
            total_current = sum(goal["current_amount"] for goal in financial_context["savings_goals"])
            context_summary.append(f"Savings goals: {self._format_currency(total_current)} saved out of {self._format_currency(total_target)} target")
        
        if financial_context["portfolio"]:
            portfolio = financial_context["portfolio"]
            context_summary.append(f"Portfolio: {self._format_currency(portfolio['current_value'])} current value from {portfolio['num_holdings']} holdings")
        
        if financial_context["recurring_expenses"]:
            total_recurring = sum(exp["amount"] for exp in financial_context["recurring_expenses"])
            context_summary.append(f"Recurring expenses: {self._format_currency(total_recurring)} monthly")
        
        context_text = "\n".join(context_summary) if context_summary else "No financial data available yet."
        
        prompt = f"""
        You are MoneyMate, a helpful financial assistant. Answer the user's question about their finances based on the provided context.

        User's Question: {question}

        Financial Context:
        {context_text}

        Instructions:
        1. Answer the question clearly and helpfully
        2. Use the financial context when relevant
        3. Provide specific insights and actionable advice
        4. Use INR currency formatting (₹ symbol, lakhs/crores)
        5. Be encouraging and supportive
        6. If the question requires more data, suggest what information would be helpful

        Response:
        """
        
        try:
            chat_completion = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "You are MoneyMate, a helpful financial assistant. Provide clear, actionable financial advice."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.7,
                max_tokens=500,
            )
            
            return chat_completion.choices[0].message.content.strip()
            
        except Exception as e:
            return f"I'm having trouble processing your question right now. Please try again later. Error: {str(e)}"

    def _categorize_question(self, question: str) -> str:
        """Categorize the type of financial question"""
        question_lower = question.lower()
        
        if any(word in question_lower for word in ["spend", "expense", "cost", "money"]):
            return "spending_analysis"
        elif any(word in question_lower for word in ["save", "goal", "target"]):
            return "savings_goals"
        elif any(word in question_lower for word in ["budget", "limit", "plan"]):
            return "budget_planning"
        elif any(word in question_lower for word in ["invest", "portfolio", "stock", "market"]):
            return "investment"
        elif any(word in question_lower for word in ["afford", "buy", "purchase"]):
            return "affordability"
        elif any(word in question_lower for word in ["tip", "advice", "how", "what"]):
            return "general_advice"
        else:
            return "general_finance"

    async def run(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        try:
            validated = BudgetQuestionAnswererInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Validate user exists
            if not self._validate_user_exists(validated.user_id):
                return {
                    "success": False,
                    "message": "Invalid user ID. Please login again.",
                    "answer": None
                }

            # Get user's financial context
            financial_context = self._get_user_financial_context(validated.user_id)
            
            # Categorize the question
            question_category = self._categorize_question(validated.question)
            
            # Generate AI response
            ai_response = self._generate_ai_response(validated.question, financial_context)
            
            # Extract key insights from financial context
            insights = []
            if financial_context["expenses"]:
                recent_total = sum(exp["amount"] for exp in financial_context["expenses"][:5])
                insights.append(f"Recent spending: {self._format_currency(recent_total)} in last 5 transactions")
            
            if financial_context["budgets"]:
                insights.append(f"Active budgets: {len(financial_context['budgets'])} categories")
            
            if financial_context["savings_goals"]:
                active_goals = len([g for g in financial_context["savings_goals"] if g["progress_percentage"] < 100])
                insights.append(f"Active savings goals: {active_goals}")
            
            return {
                "success": True,
                "message": "Question answered successfully!",
                "question": validated.question,
                "question_category": question_category,
                "answer": ai_response,
                "financial_context_summary": {
                    "total_expenses": len(financial_context["expenses"]),
                    "total_budgets": len(financial_context["budgets"]),
                    "total_savings_goals": len(financial_context["savings_goals"]),
                    "portfolio_holdings": financial_context["portfolio"].get("num_holdings", 0),
                    "recurring_expenses": len(financial_context["recurring_expenses"])
                },
                "insights": insights,
                "answered_at": datetime.now().isoformat()
            }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Question answering failed: {str(e)}"))
