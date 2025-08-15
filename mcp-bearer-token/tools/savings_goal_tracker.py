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
import uuid

class SavingsGoalTrackerInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")
    action: str = Field(description="Action to perform (check, set, update, add_progress)")
    goal_name: str = Field(default="", description="Name of the savings goal")
    target_amount: float = Field(gt=0, description="Target amount in INR", default=0)
    progress_amount: float = Field(ge=0, description="Progress amount to add in INR", default=0)

class SavingsGoalTracker:
    def __init__(self):
        self.name = "savings_goal_tracker"
        self.description = "Track progress toward savings goals and provide motivation"
        self.db_path = "moneymate.db"

    def _validate_user_exists(self, user_id: str) -> bool:
        """Check if user exists in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        return result is not None

    def _init_savings_goals_table(self):
        """Initialize savings goals table"""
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
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )
        ''')
        conn.commit()
        conn.close()

    def _get_all_goals(self, user_id: str) -> List[Dict[str, Any]]:
        """Get all savings goals for a user"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT goal_id, goal_name, target_amount, current_amount, target_date, priority, created_at, last_updated
            FROM savings_goals 
            WHERE user_id = ?
            ORDER BY priority DESC, target_date ASC
        ''', (user_id,))
        
        goals = []
        for row in cursor.fetchall():
            goal = {
                "goal_id": row[0],
                "goal_name": row[1],
                "target_amount": row[2],
                "current_amount": row[3],
                "target_date": row[4],
                "priority": row[5],
                "created_at": row[6],
                "last_updated": row[7]
            }
            
            # Calculate progress metrics
            goal["progress_percentage"] = (goal["current_amount"] / goal["target_amount"] * 100) if goal["target_amount"] > 0 else 0
            goal["remaining_amount"] = goal["target_amount"] - goal["current_amount"]
            goal["status"] = self._get_goal_status(goal["progress_percentage"], goal["target_date"])
            
            goals.append(goal)
        
        conn.close()
        return goals

    def _get_goal_status(self, progress_percentage: float, target_date: str) -> str:
        """Determine goal status based on progress and target date"""
        if progress_percentage >= 100:
            return "completed"
        elif progress_percentage >= 80:
            return "near_completion"
        elif progress_percentage >= 50:
            return "good_progress"
        elif progress_percentage >= 25:
            return "moderate_progress"
        else:
            return "early_stage"

    def _create_goal(self, user_id: str, goal_name: str, target_amount: float, target_date: str = None, priority: str = "medium") -> str:
        """Create a new savings goal"""
        goal_id = str(uuid.uuid4())
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO savings_goals (goal_id, user_id, goal_name, target_amount, target_date, priority)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (goal_id, user_id, goal_name, target_amount, target_date, priority))
        conn.commit()
        conn.close()
        
        return goal_id

    def _update_goal_progress(self, goal_id: str, progress_amount: float) -> bool:
        """Update goal progress by adding amount"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE savings_goals 
                SET current_amount = current_amount + ?, last_updated = CURRENT_TIMESTAMP
                WHERE goal_id = ?
            ''', (progress_amount, goal_id))
            conn.commit()
            conn.close()
            return True
        except Exception:
            return False

    def _format_currency(self, amount: float) -> str:
        """Format amount in INR style with lakhs/crores"""
        if amount >= 10000000:  # 1 crore
            return f"₹{amount/10000000:.2f} crore"
        elif amount >= 100000:  # 1 lakh
            return f"₹{amount/100000:.2f} lakh"
        else:
            return f"₹{amount:,.2f}"

    def _generate_motivational_message(self, goals: List[Dict[str, Any]]) -> str:
        """Generate motivational message based on goals progress"""
        if not goals:
            return "Start your savings journey today! Set your first goal and watch your wealth grow."
        
        completed_goals = [g for g in goals if g["status"] == "completed"]
        near_completion = [g for g in goals if g["status"] == "near_completion"]
        
        if completed_goals:
            return f"🎉 Amazing! You've completed {len(completed_goals)} goal(s). Keep up the fantastic work!"
        elif near_completion:
            goal = near_completion[0]
            remaining = goal["remaining_amount"]
            return f"🚀 You're so close to completing '{goal['goal_name']}'! Just {self._format_currency(remaining)} more to go!"
        else:
            total_progress = sum(g["progress_percentage"] for g in goals)
            avg_progress = total_progress / len(goals)
            if avg_progress >= 50:
                return "💪 Great progress! You're more than halfway to your goals. Keep pushing!"
            else:
                return "🌟 Every rupee saved brings you closer to your dreams. Stay consistent!"

    async def run(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        try:
            validated = SavingsGoalTrackerInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Validate user exists
            if not self._validate_user_exists(validated.user_id):
                return {
                    "success": False,
                    "message": "Invalid user ID. Please login again.",
                    "goals": None
                }

            # Initialize savings goals table
            self._init_savings_goals_table()
            
            action = validated.action.lower()
            
            if action == "check":
                # Get all goals
                goals = self._get_all_goals(validated.user_id)
                motivational_message = self._generate_motivational_message(goals)
                
                return {
                    "success": True,
                    "message": "Savings goals retrieved successfully!",
                    "action": "check",
                    "goals": goals,
                    "summary": {
                        "total_goals": len(goals),
                        "completed_goals": len([g for g in goals if g["status"] == "completed"]),
                        "total_target": sum(g["target_amount"] for g in goals),
                        "total_current": sum(g["current_amount"] for g in goals),
                        "overall_progress": sum(g["progress_percentage"] for g in goals) / len(goals) if goals else 0
                    },
                    "motivational_message": motivational_message
                }
            
            elif action == "set":
                # Create new goal
                if not validated.goal_name or validated.target_amount <= 0:
                    return {
                        "success": False,
                        "message": "Goal name and target amount are required for setting a new goal.",
                        "goal_id": None
                    }
                
                goal_id = self._create_goal(validated.user_id, validated.goal_name, validated.target_amount)
                
                return {
                    "success": True,
                    "message": f"New savings goal '{validated.goal_name}' created successfully!",
                    "action": "set",
                    "goal_id": goal_id,
                    "goal_details": {
                        "goal_name": validated.goal_name,
                        "target_amount": validated.target_amount,
                        "formatted_target": self._format_currency(validated.target_amount),
                        "current_amount": 0,
                        "progress_percentage": 0,
                        "status": "early_stage"
                    }
                }
            
            elif action == "add_progress":
                # Add progress to existing goal
                if not validated.goal_name or validated.progress_amount <= 0:
                    return {
                        "success": False,
                        "message": "Goal name and progress amount are required for adding progress.",
                        "updated": False
                    }
                
                # Find goal by name
                goals = self._get_all_goals(validated.user_id)
                target_goal = None
                for goal in goals:
                    if goal["goal_name"].lower() == validated.goal_name.lower():
                        target_goal = goal
                        break
                
                if not target_goal:
                    return {
                        "success": False,
                        "message": f"Goal '{validated.goal_name}' not found.",
                        "updated": False
                    }
                
                # Update progress
                if self._update_goal_progress(target_goal["goal_id"], validated.progress_amount):
                    # Get updated goal
                    updated_goals = self._get_all_goals(validated.user_id)
                    updated_goal = next((g for g in updated_goals if g["goal_id"] == target_goal["goal_id"]), None)
                    
                    return {
                        "success": True,
                        "message": f"Progress added to '{validated.goal_name}' successfully!",
                        "action": "add_progress",
                        "progress_added": validated.progress_amount,
                        "formatted_progress": self._format_currency(validated.progress_amount),
                        "updated_goal": updated_goal
                    }
                else:
                    return {
                        "success": False,
                        "message": "Failed to update goal progress.",
                        "updated": False
                    }
            
            else:
                return {
                    "success": False,
                    "message": f"Invalid action '{validated.action}'. Use 'check', 'set', or 'add_progress'.",
                    "goals": None
                }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Savings goal tracking failed: {str(e)}"))
