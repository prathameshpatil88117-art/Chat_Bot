import os

import requests
from dotenv import load_dotenv
from langchain_community.tools import DuckDuckGoSearchRun
from langchain_core.tools import tool

load_dotenv()

ALPHA_VANTAGE_API_KEY = os.getenv("ALPHA_VANTAGE_API_KEY")

HEADERS = {"User-Agent": "langgraph-chatbot/1.0"}


def _get_json(url, params=None):
    response = requests.get(url, params=params, headers=HEADERS, timeout=10)
    response.raise_for_status()
    return response.json()


search_tool = DuckDuckGoSearchRun()


@tool
def calculator(first_num: float, second_num: float, operation: str) -> dict:
    """
    A simple calculator tool that performs basic arithmetic on two numbers.
    `operation` must be one of: add, sub, mul, div.
    Returns the result, or an error message.
    """
    try:
        if operation == "add":
            result = first_num + second_num
        elif operation == "sub":
            result = first_num - second_num
        elif operation == "mul":
            result = first_num * second_num
        elif operation == "div":
            if second_num == 0:
                return {"error": "Division by zero is not allowed."}
            result = first_num / second_num
        else:
            return {"error": "Invalid operation. Please use 'add', 'sub', 'mul', or 'div'."}

        return {
            "first_num": first_num,
            "second_num": second_num,
            "operation": operation,
            "result": result,
        }
    except Exception as e:
        return {"error": str(e)}


@tool
def get_stock_price(symbol: str) -> dict:
    """
    Fetch the latest stock price for a ticker symbol such as 'AAPL' or 'TSLA'.
    """
    if not ALPHA_VANTAGE_API_KEY:
        return {"error": "ALPHA_VANTAGE_API_KEY is missing from .env"}
    try:
        data = _get_json(
            "https://www.alphavantage.co/query",
            params={
                "function": "GLOBAL_QUOTE",
                "symbol": symbol,
                "apikey": ALPHA_VANTAGE_API_KEY,
            },
        )
        quote = data.get("Global Quote")
        if not quote:
            return {"error": data.get("Note") or data.get("Information") or "No data for this symbol."}
        return quote
    except Exception as e:
        return {"error": str(e)}


@tool
def get_weather(city: str) -> dict:
    """
    Get the current weather (temperature in Celsius, humidity, wind speed)
    for a city name such as 'Mumbai' or 'London'.
    """
    try:
        geo = _get_json(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1},
        )
        if not geo.get("results"):
            return {"error": f"City '{city}' not found."}
        place = geo["results"][0]

        weather = _get_json(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m",
            },
        )
        current = weather["current"]
        return {
            "city": place["name"],
            "country": place.get("country"),
            "temperature_c": current["temperature_2m"],
            "humidity_percent": current["relative_humidity_2m"],
            "wind_speed_kmh": current["wind_speed_10m"],
        }
    except Exception as e:
        return {"error": str(e)}


@tool
def convert_currency(amount: float, from_currency: str, to_currency: str) -> dict:
    """
    Convert an amount of money from one currency to another using the latest
    exchange rate. Use 3-letter codes such as 'USD', 'INR', 'EUR'.
    """
    try:
        from_code = from_currency.upper()
        to_code = to_currency.upper()
        if from_code == to_code:
            return {"amount": amount, "currency": to_code, "converted": amount, "rate": 1.0}

        data = _get_json(
            "https://api.frankfurter.dev/v1/latest",
            params={"base": from_code, "symbols": to_code},
        )
        rate = data["rates"][to_code]
        return {
            "amount": amount,
            "from": from_code,
            "to": to_code,
            "rate": rate,
            "converted": round(amount * rate, 2),
            "date": data.get("date"),
        }
    except Exception as e:
        return {"error": str(e)}


@tool
def wikipedia_summary(topic: str) -> dict:
    """
    Get a short factual summary of a topic, person, place or concept from
    Wikipedia. Use it for definitions and background facts.
    """
    try:
        title = topic.strip().replace(" ", "_")
        data = _get_json(f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}")
        return {
            "title": data.get("title"),
            "summary": data.get("extract"),
            "url": data.get("content_urls", {}).get("desktop", {}).get("page"),
        }
    except Exception as e:
        return {"error": f"Could not find '{topic}' on Wikipedia ({e})"}


tools = [
    search_tool,
    calculator,
    get_stock_price,
    get_weather,
    convert_currency,
    wikipedia_summary,
]
