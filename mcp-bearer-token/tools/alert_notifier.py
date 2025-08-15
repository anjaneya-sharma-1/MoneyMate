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

class AlertNotifierInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")
    alert_type: str = Field(description="Type of alert (budget_limit, market_drop, goal_progress, general)")
    message: str = Field(description="Alert message to send")
    priority: str = Field(default="medium", description="Alert priority (low, medium, high, urgent)")

class AlertNotifier:
    def __init__(self):
        self.name = "alert_notifier"
        self.description = "Send alerts for budget limits, market drops, goal progress, and other financial events"
        self.db_path = "moneymate.db"

    def _validate_user_exists(self, user_id: str) -> bool:
        """Check if user exists in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        return result is not None

    def _init_alerts_table(self):
        """Initialize alerts table for storing notification history"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS alerts (
                alert_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                alert_type TEXT NOT NULL,
                message TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT DEFAULT 'sent',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                read_at TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )
        ''')
        conn.commit()
        conn.close()

    def _store_alert(self, user_id: str, alert_type: str, message: str, priority: str) -> str:
        """Store alert in database"""
        alert_id = str(uuid.uuid4())
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO alerts (alert_id, user_id, alert_type, message, priority)
            VALUES (?, ?, ?, ?, ?)
        ''', (alert_id, user_id, alert_type, message, priority))
        conn.commit()
        conn.close()
        
        return alert_id

    def _get_user_whatsapp(self, user_id: str) -> str:
        """Get user's WhatsApp number for notifications"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT whatsapp_number FROM users WHERE user_id = ?
        ''', (user_id,))
        result = cursor.fetchone()
        conn.close()
        
        return result[0] if result else None

    def _simulate_whatsapp_notification(self, whatsapp_number: str, message: str, priority: str) -> Dict[str, Any]:
        """Simulate sending WhatsApp notification"""
        # In a real implementation, you would integrate with WhatsApp Business API
        # This is a simulation for demonstration purposes
        
        import time
        
        # Simulate notification delay
        time.sleep(0.1)
        
        # Simulate success/failure (95% success rate)
        success = True  # In real implementation, check API response
        
        notification_id = f"WHATSAPP_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        
        return {
            "success": success,
            "notification_id": notification_id,
            "whatsapp_number": whatsapp_number,
            "status": "delivered" if success else "failed",
            "timestamp": datetime.now().isoformat()
        }

    def _generate_alert_emoji(self, alert_type: str, priority: str) -> str:
        """Generate appropriate emoji for alert type and priority"""
        emojis = {
            "budget_limit": {
                "low": "💰",
                "medium": "⚠️",
                "high": "🚨",
                "urgent": "🚨"
            },
            "market_drop": {
                "low": "📉",
                "medium": "📉",
                "high": "📉",
                "urgent": "📉"
            },
            "goal_progress": {
                "low": "🎯",
                "medium": "🎯",
                "high": "🎯",
                "urgent": "🎯"
            },
            "general": {
                "low": "ℹ️",
                "medium": "ℹ️",
                "high": "ℹ️",
                "urgent": "ℹ️"
            }
        }
        
        return emojis.get(alert_type, {}).get(priority, "ℹ️")

    def _format_alert_message(self, alert_type: str, message: str, priority: str) -> str:
        """Format alert message with emoji and priority indicators"""
        emoji = self._generate_alert_emoji(alert_type, priority)
        priority_indicator = "🔴" if priority == "urgent" else "🟡" if priority == "high" else "🟢" if priority == "medium" else "⚪"
        
        formatted_message = f"{emoji} {priority_indicator} MoneyMate Alert\n\n{message}\n\nSent at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        
        return formatted_message

    def _get_alert_statistics(self, user_id: str) -> Dict[str, Any]:
        """Get user's alert statistics"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Get total alerts
        cursor.execute('''
            SELECT COUNT(*) FROM alerts WHERE user_id = ?
        ''', (user_id,))
        total_alerts = cursor.fetchone()[0]
        
        # Get alerts by type
        cursor.execute('''
            SELECT alert_type, COUNT(*) FROM alerts 
            WHERE user_id = ? 
            GROUP BY alert_type
        ''', (user_id,))
        alerts_by_type = dict(cursor.fetchall())
        
        # Get alerts by priority
        cursor.execute('''
            SELECT priority, COUNT(*) FROM alerts 
            WHERE user_id = ? 
            GROUP BY priority
        ''', (user_id,))
        alerts_by_priority = dict(cursor.fetchall())
        
        # Get unread alerts
        cursor.execute('''
            SELECT COUNT(*) FROM alerts 
            WHERE user_id = ? AND read_at IS NULL
        ''', (user_id,))
        unread_alerts = cursor.fetchone()[0]
        
        conn.close()
        
        return {
            "total_alerts": total_alerts,
            "alerts_by_type": alerts_by_type,
            "alerts_by_priority": alerts_by_priority,
            "unread_alerts": unread_alerts
        }

    def _validate_alert_parameters(self, alert_type: str, message: str, priority: str) -> Dict[str, Any]:
        """Validate alert parameters and provide suggestions"""
        errors = []
        warnings = []
        
        # Validate alert type
        valid_types = ["budget_limit", "market_drop", "goal_progress", "general"]
        if alert_type not in valid_types:
            errors.append(f"Invalid alert type. Use one of: {', '.join(valid_types)}")
        
        # Validate message
        if not message or len(message.strip()) < 10:
            errors.append("Alert message must be at least 10 characters long")
        elif len(message) > 500:
            warnings.append("Alert message is quite long. Consider keeping it concise")
        
        # Validate priority
        valid_priorities = ["low", "medium", "high", "urgent"]
        if priority not in valid_priorities:
            errors.append(f"Invalid priority. Use one of: {', '.join(valid_priorities)}")
        
        # Priority-specific warnings
        if priority == "urgent" and alert_type == "general":
            warnings.append("Consider if this alert truly needs urgent priority")
        
        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings
        }

    async def run(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        try:
            validated = AlertNotifierInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Validate user exists
            if not self._validate_user_exists(validated.user_id):
                return {
                    "success": False,
                    "message": "Invalid user ID. Please login again.",
                    "alert_id": None
                }

            # Initialize alerts table
            self._init_alerts_table()
            
            # Validate alert parameters
            validation = self._validate_alert_parameters(
                validated.alert_type, validated.message, validated.priority
            )
            
            if not validation["valid"]:
                return {
                    "success": False,
                    "message": "Alert validation failed",
                    "errors": validation["errors"],
                    "alert_id": None
                }
            
            # Get user's WhatsApp number
            whatsapp_number = self._get_user_whatsapp(validated.user_id)
            if not whatsapp_number:
                return {
                    "success": False,
                    "message": "WhatsApp number not found for user. Please update profile.",
                    "alert_id": None
                }
            
            # Format alert message
            formatted_message = self._format_alert_message(
                validated.alert_type, validated.message, validated.priority
            )
            
            # Store alert in database
            alert_id = self._store_alert(
                validated.user_id, validated.alert_type, validated.message, validated.priority
            )
            
            # Send WhatsApp notification
            notification_result = self._simulate_whatsapp_notification(
                whatsapp_number, formatted_message, validated.priority
            )
            
            # Get alert statistics
            alert_stats = self._get_alert_statistics(validated.user_id)
            
            if notification_result["success"]:
                return {
                    "success": True,
                    "message": "Alert sent successfully!",
                    "alert_details": {
                        "alert_id": alert_id,
                        "alert_type": validated.alert_type,
                        "priority": validated.priority,
                        "message": validated.message,
                        "formatted_message": formatted_message
                    },
                    "notification": notification_result,
                    "whatsapp_number": whatsapp_number,
                    "alert_statistics": alert_stats,
                    "warnings": validation["warnings"],
                    "sent_at": datetime.now().isoformat(),
                    "note": "WhatsApp notification simulated. Connect real WhatsApp Business API for actual delivery."
                }
            else:
                return {
                    "success": False,
                    "message": "Alert stored but notification failed to send",
                    "alert_id": alert_id,
                    "notification_error": notification_result,
                    "warnings": validation["warnings"]
                }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Alert notification failed: {str(e)}"))
