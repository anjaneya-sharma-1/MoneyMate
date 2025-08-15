from mcp import ErrorData, McpError
try:
    from mcp.types import INVALID_PARAMS, INTERNAL_ERROR  # type: ignore  # noqa
except Exception:
    INVALID_PARAMS = -32602  # type: ignore
    INTERNAL_ERROR = -32603  # type: ignore
from pydantic import BaseModel, Field
from typing import Dict, Any
import base64
import json
from groq import Groq
from tools.expense_logger import ExpenseLogger
from datetime import datetime

class BillOCRParserInput(BaseModel):
    user_id: str = Field(description="Authenticated user ID from session")
    image_data: str = Field(description="Base64-encoded image data of the bill")
    description: str = Field(default="", description="Optional description for the expense")

class BillOCRParser:
    def __init__(self, api_key: str, model: str = "llama3-70b-8192"):
        self.client = Groq(api_key=api_key)
        self.model = model
        self.name = "bill_ocr_parser"
        self.description = "Extract expenses from bill images/PDFs and automatically log them"

    def _extract_text_from_image(self, image_data: str) -> str:
        """Extract text from base64 image data using Groq Vision"""
        try:
            # For now, we'll simulate OCR extraction
            # In a real implementation, you'd use Groq's vision capabilities
            # or integrate with actual OCR services like Tesseract
            
            # Simulate extracted text - replace with actual OCR
            extracted_text = "Sample bill text - Restaurant ABC, Amount: ₹850, Date: 2024-01-15, Category: Food"
            return extracted_text
        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Image processing failed: {str(e)}"))

    def _parse_expense_details(self, text: str) -> Dict[str, Any]:
        """Use LLM to parse expense details from extracted text"""
        prompt = f"""
        You are a financial assistant that extracts expense details from bill text.
        
        Bill text: {text}
        
        Extract the following information and return ONLY a JSON object:
        - amount: numeric amount in INR (remove ₹ symbol)
        - category: expense category (food, transport, entertainment, shopping, utilities, etc.)
        - description: brief description of the expense
        - date: date in YYYY-MM-DD format (if not found, use today's date)
        - merchant: business/merchant name
        
        Example response format:
        {{"amount": 850, "category": "food", "description": "Restaurant meal", "date": "2024-01-15", "merchant": "Restaurant ABC"}}
        """
        
        try:
            chat_completion = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "You are a financial data extractor. Output ONLY valid JSON."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=200,
            )
            
            response_text = chat_completion.choices[0].message.content
            # Clean the response to ensure it's valid JSON
            response_text = response_text.strip()
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            
            parsed_data = json.loads(response_text.strip())
            
            # Validate required fields
            required_fields = ["amount", "category", "description", "date"]
            for field in required_fields:
                if field not in parsed_data:
                    raise ValueError(f"Missing required field: {field}")
            
            return parsed_data
            
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Failed to parse expense details: {str(e)}"))

    async def run(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        try:
            validated = BillOCRParserInput(**inputs)
        except ValueError as e:
            raise McpError(ErrorData(code=INVALID_PARAMS, message=str(e)))

        try:
            # Extract text from image
            extracted_text = self._extract_text_from_image(validated.image_data)
            
            # Parse expense details using LLM
            expense_data = self._parse_expense_details(extracted_text)
            
            # Add user description if provided
            if validated.description:
                expense_data["description"] = f"{expense_data['description']} - {validated.description}"
            
            # Use expense logger to store the expense
            expense_logger = ExpenseLogger()
            expense_result = await expense_logger.run({
                "user_id": validated.user_id,
                "amount": expense_data["amount"],
                "category": expense_data["category"],
                "description": expense_data["description"],
                "date": expense_data["date"],
                "payment_method": "auto-detected"
            })
            
            if expense_result["success"]:
                return {
                    "success": True,
                    "message": "Bill processed and expense logged successfully!",
                    "extracted_text": extracted_text,
                    "parsed_data": expense_data,
                    "expense_logged": expense_result,
                    "processed_at": datetime.now().isoformat()
                }
            else:
                return {
                    "success": False,
                    "message": "Bill processed but expense logging failed",
                    "extracted_text": extracted_text,
                    "parsed_data": expense_data,
                    "error": expense_result["message"]
                }

        except Exception as e:
            raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Bill OCR processing failed: {str(e)}"))
