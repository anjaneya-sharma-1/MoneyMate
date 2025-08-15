from mcp import ErrorData, McpError
try:
    from mcp.types import INVALID_PARAMS, INTERNAL_ERROR  # type: ignore  # noqa
except Exception:
    INVALID_PARAMS = -32602  # type: ignore
    INTERNAL_ERROR = -32603  # type: ignore
from pydantic import BaseModel, Field
from typing import Dict, Any
import hashlib
import sqlite3
from datetime import datetime

class LoginUserInput(BaseModel):
    username: str = Field(description="Registered username")
    password: str = Field(description="User's password")

class LoginUser:
    def __init__(self):
        self.name = "login_user"
        self.description = "Authenticate finance user and return user_id for session context"
        self.db_path = "moneymate.db"

    def _hash_password(self, password: str) -> str:
        """Hash password using SHA-256"""
        return hashlib.sha256(password.encode()).hexdigest()

    def _authenticate_user(self, username: str, password_hash: str) -> Dict[str, Any]:
        """Authenticate user and return user data"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT user_id, username, whatsapp_number, created_at, last_login
            FROM users 
            WHERE username = ? AND password_hash = ?
        ''', (username, password_hash))
        result = cursor.fetchone()
        conn.close()
        
        if result:
            user_id, username, whatsapp_number, created_at, last_login = result
            
            # Update last login time
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE users 
                SET last_login = CURRENT_TIMESTAMP 
                WHERE user_id = ?
            ''', (user_id,))
            conn.commit()
            conn.close()
            
            return {
                "user_id": user_id,
                "username": username,
                "whatsapp_number": whatsapp_number,
                "created_at": created_at,
                "last_login": datetime.now().isoformat()
            }
        return None

    async def run(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        try:
            validated = LoginUserInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Hash the provided password
            password_hash = self._hash_password(validated.password)
            
            # Authenticate user
            user_data = self._authenticate_user(validated.username, password_hash)
            
            if user_data:
                return {
                    "success": True,
                    "message": f"Welcome back, {validated.username}!",
                    "user_id": user_data["user_id"],
                    "username": user_data["username"],
                    "whatsapp_number": user_data["whatsapp_number"],
                    "session_start": datetime.now().isoformat(),
                    "note": "Use this user_id for all subsequent API calls"
                }
            else:
                return {
                    "success": False,
                    "message": "Invalid username or password. Please try again.",
                    "user_id": None
                }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Authentication failed: {str(e)}"))
