from mcp import ErrorData, McpError
try:
    from mcp.types import INVALID_PARAMS, INTERNAL_ERROR  # type: ignore  # noqa
except Exception:
    INVALID_PARAMS = -32602  # type: ignore
    INTERNAL_ERROR = -32603  # type: ignore
from pydantic import BaseModel, Field
from typing import Dict, Any
import hashlib
import uuid
import json
import sqlite3
from datetime import datetime

class RegisterUserInput(BaseModel):
    username: str = Field(min_length=3, max_length=50, description="Unique username for the account")
    password: str = Field(min_length=8, description="Secure password (will be hashed)")
    whatsapp_number: str = Field(description="WhatsApp number for notifications")

class RegisterUser:
    def __init__(self):
        self.name = "register_user"
        self.description = "Register a new finance user with username, hashed password, and WhatsApp number"
        self.db_path = "moneymate.db"

    def _init_database(self):
        """Initialize SQLite database with users table"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                whatsapp_number TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_login TIMESTAMP
            )
        ''')
        conn.commit()
        conn.close()

    def _hash_password(self, password: str) -> str:
        """Hash password using SHA-256"""
        return hashlib.sha256(password.encode()).hexdigest()

    def _check_username_exists(self, username: str) -> bool:
        """Check if username already exists in database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM users WHERE username = ?", (username,))
        result = cursor.fetchone()
        conn.close()
        return result is not None

    async def run(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        try:
            validated = RegisterUserInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Initialize database
            self._init_database()

            # Check if username already exists
            if self._check_username_exists(validated.username):
                return {
                    "success": False,
                    "message": "Username already exists. Please choose a different username.",
                    "user_id": None
                }

            # Generate unique user ID
            user_id = str(uuid.uuid4())
            
            # Hash password
            password_hash = self._hash_password(validated.password)
            
            # Store user in database
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO users (user_id, username, password_hash, whatsapp_number)
                VALUES (?, ?, ?, ?)
            ''', (user_id, validated.username, password_hash, validated.whatsapp_number))
            conn.commit()
            conn.close()

            return {
                "success": True,
                "message": f"User '{validated.username}' registered successfully!",
                "user_id": user_id,
                "username": validated.username,
                "whatsapp_number": validated.whatsapp_number,
                "created_at": datetime.now().isoformat()
            }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Registration failed: {str(e)}"))
