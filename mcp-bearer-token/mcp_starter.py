import asyncio
from typing import Annotated
import os
from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.server.auth.providers.bearer import BearerAuthProvider, RSAKeyPair
from mcp import ErrorData, McpError
from mcp.server.auth.provider import AccessToken
from mcp.types import TextContent, ImageContent, INVALID_PARAMS, INTERNAL_ERROR
from pydantic import BaseModel, Field, AnyUrl

import markdownify
import httpx
import readabilipy

# Import finance tool classes
import json
from tools.register_user import RegisterUser
from tools.login_user import LoginUser
from tools.expense_logger import ExpenseLogger
from tools.bill_ocr_parser import BillOCRParser
from tools.monthly_summary import MonthlySummary
from tools.budget_planner import BudgetPlanner
from tools.affordability_checker import AffordabilityChecker
from tools.zerodha_portfolio_fetcher import ZerodhaPortfolioFetcher
from tools.zerodha_order_placer import ZerodhaOrderPlacer
from tools.investment_summary import InvestmentSummary
from tools.savings_goal_tracker import SavingsGoalTracker
from tools.expense_anomaly_detector import ExpenseAnomalyDetector
from tools.recurring_expense_manager import RecurringExpenseManager
from tools.budget_question_answerer import BudgetQuestionAnswerer
from tools.alert_notifier import AlertNotifier

# --- Load environment variables ---
load_dotenv()

TOKEN = os.environ.get("AUTH_TOKEN")
MY_NUMBER = os.environ.get("MY_NUMBER")
# Finance API keys for tools
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY")
ZERODHA_API_KEY = os.environ.get("ZERODHA_API_KEY")
ZERODHA_SECRET = os.environ.get("ZERODHA_SECRET")
ZERODHA_USER_ID = os.environ.get("ZERODHA_USER_ID")
ZERODHA_PASSWORD = os.environ.get("ZERODHA_PASSWORD")
ZERODHA_PIN = os.environ.get("ZERODHA_PIN")
TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY")

assert TOKEN is not None, "Please set AUTH_TOKEN in your .env file"
assert MY_NUMBER is not None, "Please set MY_NUMBER in your .env file"

# --- Auth Provider ---
class SimpleBearerAuthProvider(BearerAuthProvider):
    def __init__(self, token: str):
        k = RSAKeyPair.generate()
        super().__init__(public_key=k.public_key, jwks_uri=None, issuer=None, audience=None)
        self.token = token

    async def load_access_token(self, token: str) -> AccessToken | None:
        if token == self.token:
            return AccessToken(
                token=token,
                client_id="moneymate-client",
                scopes=["*"],
                expires_at=None,
            )
        return None

# --- Rich Tool Description model ---
class RichToolDescription(BaseModel):
    description: str
    use_when: str
    side_effects: str | None = None

# --- Fetch Utility Class ---
class Fetch:
    USER_AGENT = "MoneyMate/1.0 (Finance Assistant)"

    @classmethod
    async def fetch_url(
        cls,
        url: str,
        user_agent: str,
        force_raw: bool = False,
    ) -> tuple[str, str]:
        async with httpx.AsyncClient() as client:
            try:
                response = await client.get(
                    url,
                    follow_redirects=True,
                    headers={"User-Agent": user_agent},
                    timeout=30,
                )
            except httpx.HTTPError as e:
                raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Failed to fetch {url}: {e!r}"))

            if response.status_code >= 400:
                raise McpError(ErrorData(code=INTERNAL_ERROR, message=f"Failed to fetch {url} - status code {response.status_code}"))

            page_raw = response.text

        content_type = response.headers.get("content-type", "")
        is_page_html = "text/html" in content_type

        if is_page_html and not force_raw:
            return cls.extract_content_from_html(page_raw), ""

        return (
            page_raw,
            f"Content type {content_type} cannot be simplified to markdown, but here is the raw content:\n",
        )

    @staticmethod
    def extract_content_from_html(html: str) -> str:
        """Extract and convert HTML content to Markdown format."""
        ret = readabilipy.simple_json.simple_json_from_html_string(html, use_readability=True)
        if not ret or not ret.get("content"):
            return "<error>Page failed to be simplified from HTML</error>"
        content = markdownify.markdownify(ret["content"], heading_style=markdownify.ATX)
        return content

    @staticmethod
    async def google_search_links(query: str, num_results: int = 5) -> list[str]:
        """
        Perform a scoped DuckDuckGo search and return a list of finance-related URLs.
        (Using DuckDuckGo because Google blocks most programmatic scraping.)
        """
        ddg_url = f"https://html.duckduckgo.com/html/?q={query.replace(' ', '+')}"
        links = []

        async with httpx.AsyncClient() as client:
            resp = await client.get(ddg_url, headers={"User-Agent": Fetch.USER_AGENT})
            if resp.status_code != 200:
                return ["<error>Failed to perform search.</error>"]

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", class_="result__a", href=True):
            href = a["href"]
            if "http" in href:
                links.append(href)
            if len(links) >= num_results:
                break

        return links or ["<error>No results found.</error>"]

# --- MCP Server Setup ---
mcp = FastMCP(
    "MoneyMate Finance MCP Server",
    auth=SimpleBearerAuthProvider(TOKEN),
)

# --- Tool: validate (required by Puch) ---
@mcp.tool
async def validate() -> str:
    return MY_NUMBER

# --- Tool: finance_assistant (main entry point) ---
# Helper to convert any tool result dict (and optional image) to MCP contents

def _to_contents(tool_name: str, result: dict) -> list[TextContent | ImageContent]:
    contents: list[TextContent | ImageContent] = []
    # Extract image-like payloads if present (e.g., charts, receipts)
    if isinstance(result, dict):
        img_keys = [k for k, v in result.items() if isinstance(v, ImageContent)]
        for k in img_keys:
            contents.append(result[k])
        # Prepare a compact JSON for text
        try:
            text_result = {k: v for k, v in result.items() if k not in img_keys}
            text = json.dumps(text_result, ensure_ascii=False, indent=2)
        except TypeError:
            # Fallback if non-serializable objects are present
            text = str(result)
        contents.append(TextContent(type="text", text=f"{tool_name} result:\n\n{text}"))
        return contents
    # If it's already a list of content items or plain text
    if isinstance(result, list):
        return result  # type: ignore[return-value]
    return [TextContent(type="text", text=str(result))]

# --- Tool wrappers for finance tools ---

# User Registration
RegisterUserDescription = RichToolDescription(
    description="Register a new finance user with username, hashed password, and WhatsApp number",
    use_when="New user wants to create an account for financial tracking.",
)

@mcp.tool(description=RegisterUserDescription.model_dump_json())
async def register_user(
    username: Annotated[str, Field(min_length=3, max_length=50, description="Unique username for the account")],
    password: Annotated[str, Field(min_length=8, description="Secure password (will be hashed)")],
    whatsapp_number: Annotated[str, Field(description="WhatsApp number for notifications")],
) -> list[TextContent | ImageContent]:
    tool = RegisterUser()
    result = await tool.run({"username": username, "password": password, "whatsapp_number": whatsapp_number})
    return _to_contents("register_user", result)

# User Login
LoginUserDescription = RichToolDescription(
    description="Authenticate finance user and return user_id for session context",
    use_when="User wants to log in and get authenticated session.",
)

@mcp.tool(description=LoginUserDescription.model_dump_json())
async def login_user(
    username: Annotated[str, Field(description="Registered username")],
    password: Annotated[str, Field(description="User's password")],
) -> list[TextContent | ImageContent]:
    tool = LoginUser()
    result = await tool.run({"username": username, "password": password})
    return _to_contents("login_user", result)

# Expense Logger
ExpenseLoggerDescription = RichToolDescription(
    description="Log expenses into database with user_id context",
    use_when="User wants to record a new expense transaction.",
)

@mcp.tool(description=ExpenseLoggerDescription.model_dump_json())
async def expense_logger(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
    amount: Annotated[float, Field(gt=0, description="Expense amount in INR")],
    category: Annotated[str, Field(description="Expense category (e.g., food, transport, entertainment)")],
    description: Annotated[str, Field(description="Brief description of the expense")],
    date: Annotated[str, Field(description="Date of expense (YYYY-MM-DD format)")],
    payment_method: Annotated[str, Field(description="Payment method used")] = "cash",
) -> list[TextContent | ImageContent]:
    tool = ExpenseLogger()
    result = await tool.run({
        "user_id": user_id,
        "amount": amount,
        "category": category,
        "description": description,
        "date": date,
        "payment_method": payment_method
    })
    return _to_contents("expense_logger", result)

# Bill OCR Parser
BillOCRParserDescription = RichToolDescription(
    description="Extract expenses from bill images/PDFs and automatically log them",
    use_when="User sends a bill image/PDF to automatically extract and log expenses.",
)

@mcp.tool(description=BillOCRParserDescription.model_dump_json())
async def bill_ocr_parser(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
    image_data: Annotated[str, Field(description="Base64-encoded image data of the bill")],
    description: Annotated[str, Field(description="Optional description for the expense")] = "",
) -> list[TextContent | ImageContent]:
    if not GROQ_API_KEY:
        raise McpError(ErrorData(code=INTERNAL_ERROR, message="Missing GROQ_API_KEY"))
    tool = BillOCRParser(api_key=GROQ_API_KEY)
    result = await tool.run({
        "user_id": user_id,
        "image_data": image_data,
        "description": description
    })
    return _to_contents("bill_ocr_parser", result)

# Monthly Summary
MonthlySummaryDescription = RichToolDescription(
    description="Return categorized expense breakdown and spending trends",
    use_when="User wants to see monthly spending analysis and trends.",
)

@mcp.tool(description=MonthlySummaryDescription.model_dump_json())
async def monthly_summary(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
    month: Annotated[str, Field(description="Month to analyze (YYYY-MM format)")],
    year: Annotated[int, Field(description="Year to analyze")],
) -> list[TextContent | ImageContent]:
    tool = MonthlySummary()
    result = await tool.run({"user_id": user_id, "month": month, "year": year})
    return _to_contents("monthly_summary", result)

# Budget Planner
BudgetPlannerDescription = RichToolDescription(
    description="Set or update budgets per category or total monthly budget",
    use_when="User wants to set spending limits or modify existing budgets.",
)

@mcp.tool(description=BudgetPlannerDescription.model_dump_json())
async def budget_planner(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
    category: Annotated[str, Field(description="Budget category (or 'total' for overall budget)")],
    amount: Annotated[float, Field(gt=0, description="Budget amount in INR")],
    period: Annotated[str, Field(description="Budget period (monthly, weekly, yearly)")] = "monthly",
) -> list[TextContent | ImageContent]:
    tool = BudgetPlanner()
    result = await tool.run({
        "user_id": user_id,
        "category": category,
        "amount": amount,
        "period": period
    })
    return _to_contents("budget_planner", result)

# Affordability Checker
AffordabilityCheckerDescription = RichToolDescription(
    description="Check if a planned purchase fits within budget and financial goals",
    use_when="User wants to know if they can afford a specific purchase.",
)

@mcp.tool(description=AffordabilityCheckerDescription.model_dump_json())
async def affordability_checker(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
    purchase_amount: Annotated[float, Field(gt=0, description="Amount of planned purchase in INR")],
    category: Annotated[str, Field(description="Purchase category")],
    urgency: Annotated[str, Field(description="Purchase urgency (low, medium, high)")] = "medium",
) -> list[TextContent | ImageContent]:
    tool = AffordabilityChecker()
    result = await tool.run({
        "user_id": user_id,
        "purchase_amount": purchase_amount,
        "category": category,
        "urgency": urgency
    })
    return _to_contents("affordability_checker", result)

# Zerodha Portfolio Fetcher
ZerodhaPortfolioFetcherDescription = RichToolDescription(
    description="Fetch live holdings and P&L from Zerodha API",
    use_when="User wants to see current portfolio status and performance.",
)

@mcp.tool(description=ZerodhaPortfolioFetcherDescription.model_dump_json())
async def zerodha_portfolio_fetcher(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
) -> list[TextContent | ImageContent]:
    if not all([ZERODHA_API_KEY, ZERODHA_SECRET, ZERODHA_USER_ID, ZERODHA_PASSWORD, ZERODHA_PIN]):
        raise McpError(ErrorData(code=INTERNAL_ERROR, message="Missing Zerodha API credentials"))
    tool = ZerodhaPortfolioFetcher(
        api_key=ZERODHA_API_KEY,
        secret=ZERODHA_SECRET,
        user_id=ZERODHA_USER_ID,
        password=ZERODHA_PASSWORD,
        pin=ZERODHA_PIN
    )
    result = await tool.run({"user_id": user_id})
    return _to_contents("zerodha_portfolio_fetcher", result)

# Zerodha Order Placer
ZerodhaOrderPlacerDescription = RichToolDescription(
    description="Place buy/sell orders via Zerodha API",
    use_when="User wants to execute stock trades through Zerodha.",
)

@mcp.tool(description=ZerodhaOrderPlacerDescription.model_dump_json())
async def zerodha_order_placer(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
    symbol: Annotated[str, Field(description="Stock symbol (e.g., RELIANCE, TCS)")],
    quantity: Annotated[int, Field(gt=0, description="Number of shares to trade")],
    order_type: Annotated[str, Field(description="Order type (BUY, SELL)")],
    price: Annotated[float, Field(gt=0, description="Order price in INR")] = 0,
    order_variety: Annotated[str, Field(description="Order variety (MARKET, LIMIT)")] = "MARKET",
) -> list[TextContent | ImageContent]:
    if not all([ZERODHA_API_KEY, ZERODHA_SECRET, ZERODHA_USER_ID, ZERODHA_PASSWORD, ZERODHA_PIN]):
        raise McpError(ErrorData(code=INTERNAL_ERROR, message="Missing Zerodha API credentials"))
    tool = ZerodhaOrderPlacer(
        api_key=ZERODHA_API_KEY,
        secret=ZERODHA_SECRET,
        user_id=ZERODHA_USER_ID,
        password=ZERODHA_PASSWORD,
        pin=ZERODHA_PIN
    )
    result = await tool.run({
        "user_id": user_id,
        "symbol": symbol,
        "quantity": quantity,
        "order_type": order_type,
        "price": price,
        "order_variety": order_variety
    })
    return _to_contents("zerodha_order_placer", result)

# Investment Summary
InvestmentSummaryDescription = RichToolDescription(
    description="Combine portfolio data with other assets for comprehensive net worth",
    use_when="User wants to see total financial picture including investments and assets.",
)

@mcp.tool(description=InvestmentSummaryDescription.model_dump_json())
async def investment_summary(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
) -> list[TextContent | ImageContent]:
    tool = InvestmentSummary()
    result = await tool.run({"user_id": user_id})
    return _to_contents("investment_summary", result)

# Savings Goal Tracker
SavingsGoalTrackerDescription = RichToolDescription(
    description="Track progress toward savings goals and provide motivation",
    use_when="User wants to check progress on savings targets or set new goals.",
)

@mcp.tool(description=SavingsGoalTrackerDescription.model_dump_json())
async def savings_goal_tracker(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
    action: Annotated[str, Field(description="Action to perform (check, set, update, add_progress)")],
    goal_name: Annotated[str, Field(description="Name of the savings goal")] = "",
    target_amount: Annotated[float, Field(gt=0, description="Target amount in INR")] = 0,
    progress_amount: Annotated[float, Field(ge=0, description="Progress amount to add in INR")] = 0,
) -> list[TextContent | ImageContent]:
    tool = SavingsGoalTracker()
    result = await tool.run({
        "user_id": user_id,
        "action": action,
        "goal_name": goal_name,
        "target_amount": target_amount,
        "progress_amount": progress_amount
    })
    return _to_contents("savings_goal_tracker", result)

# Expense Anomaly Detector
ExpenseAnomalyDetectorDescription = RichToolDescription(
    description="Detect unusual spending patterns and flag potential issues",
    use_when="User wants to identify unusual expenses or spending anomalies.",
)

@mcp.tool(description=ExpenseAnomalyDetectorDescription.model_dump_json())
async def expense_anomaly_detector(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
    time_period: Annotated[str, Field(description="Time period to analyze (week, month, quarter)")] = "month",
) -> list[TextContent | ImageContent]:
    tool = ExpenseAnomalyDetector()
    result = await tool.run({"user_id": user_id, "time_period": time_period})
    return _to_contents("expense_anomaly_detector", result)

# Recurring Expense Manager
RecurringExpenseManagerDescription = RichToolDescription(
    description="Track and remind about recurring payments and subscriptions",
    use_when="User wants to manage recurring expenses or get reminders.",
)

@mcp.tool(description=RecurringExpenseManagerDescription.model_dump_json())
async def recurring_expense_manager(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
    action: Annotated[str, Field(description="Action to perform (add, list, update, delete)")],
    expense_name: Annotated[str, Field(description="Name of recurring expense")] = "",
    amount: Annotated[float, Field(gt=0, description="Amount in INR")] = 0,
    frequency: Annotated[str, Field(description="Frequency (monthly, weekly, yearly)")] = "monthly",
    next_due: Annotated[str, Field(description="Next due date (YYYY-MM-DD)")] = "",
) -> list[TextContent | ImageContent]:
    tool = RecurringExpenseManager()
    result = await tool.run({
        "user_id": user_id,
        "action": action,
        "expense_name": expense_name,
        "amount": amount,
        "frequency": frequency,
        "next_due": next_due
    })
    return _to_contents("recurring_expense_manager", result)

# Budget Question Answerer
BudgetQuestionAnswererDescription = RichToolDescription(
    description="Answer natural language budget and expense questions using AI",
    use_when="User asks questions about their finances in natural language.",
)

@mcp.tool(description=BudgetQuestionAnswererDescription.model_dump_json())
async def budget_question_answerer(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
    question: Annotated[str, Field(min_length=1, description="Natural language question about finances")],
) -> list[TextContent | ImageContent]:
    if not GROQ_API_KEY:
        raise McpError(ErrorData(code=INTERNAL_ERROR, message="Missing GROQ_API_KEY"))
    tool = BudgetQuestionAnswerer(api_key=GROQ_API_KEY)
    result = await tool.run({"user_id": user_id, "question": question})
    return _to_contents("budget_question_answerer", result)

# Alert Notifier
AlertNotifierDescription = RichToolDescription(
    description="Send alerts for budget limits, market drops, goal progress, and other financial events",
    use_when="System needs to notify user about important financial events or alerts.",
)

@mcp.tool(description=AlertNotifierDescription.model_dump_json())
async def alert_notifier(
    user_id: Annotated[str, Field(description="Authenticated user ID from session")],
    alert_type: Annotated[str, Field(description="Type of alert (budget_limit, market_drop, goal_progress, general)")],
    message: Annotated[str, Field(description="Alert message to send")],
    priority: Annotated[str, Field(description="Alert priority (low, medium, high, urgent)")] = "medium",
) -> list[TextContent | ImageContent]:
    tool = AlertNotifier()
    result = await tool.run({
        "user_id": user_id,
        "alert_type": alert_type,
        "message": message,
        "priority": priority
    })
    return _to_contents("alert_notifier", result)

# --- Run MCP Server ---
async def main():
    port = int(os.environ.get("PORT", "8086"))
    print(f"💰 Starting MoneyMate Finance MCP server on http://0.0.0.0:{port}")
    await mcp.run_async("streamable-http", host="0.0.0.0", port=port)

if __name__ == "__main__":
    asyncio.run(main())
