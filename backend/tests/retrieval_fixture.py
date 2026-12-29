"""Synthetic code and labelled questions for measuring project search. Written by hand, no candidate data."""
CODE = {
"shop/cart.py":'''def add_item(cart, sku, quantity):
    if quantity < 1:
        raise ValueError("Quantity must be positive")
    cart[sku] = cart.get(sku, 0) + quantity
    return cart


def cart_total(cart, prices, discount=0):
    subtotal = sum(prices[sku] * n for sku, n in cart.items())
    return round(subtotal * (1 - discount), 2)
''',
"shop/stock.py":'''def reserve_stock(db, sku, quantity):
    """Lock the row so that two buyers cannot take the last unit."""
    with db.transaction():
        row = db.fetch("SELECT available FROM stock WHERE sku = %s FOR UPDATE", (sku,))
        if row["available"] < quantity:
            raise ValueError("Not enough units")
        db.execute("UPDATE stock SET available = available - %s WHERE sku = %s", (quantity, sku))


def release_expired(db, now):
    return db.execute("DELETE FROM reservations WHERE expires_at < %s", (now,))
''',
"shop/security.py":'''import hashlib
import hmac
import secrets


def hash_password(password):
    salt = secrets.token_bytes(16)
    return salt + hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def verify_signature(body, signature, key):
    expected = hmac.new(key, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
''',
"shop/client.py":'''import time

import requests


def fetch_with_retry(url, attempts=3):
    for n in range(attempts):
        try:
            response = requests.get(url, timeout=5)
            response.raise_for_status()
            return response.json()
        except requests.RequestException:
            if n == attempts - 1:
                raise
            time.sleep(2 ** n)
''',
"shop/cache.py":'''from collections import OrderedDict


class RecentCache:
    def __init__(self, size):
        self.size = size
        self.items = OrderedDict()

    def put(self, key, value):
        self.items[key] = value
        self.items.move_to_end(key)
        if len(self.items) > self.size:
            self.items.popitem(last=False)
''',
"analytics/report.py":'''import pandas as pd


def monthly_revenue(orders):
    orders = orders.assign(month=orders["created"].dt.to_period("M"))
    return orders.groupby("month")["amount"].sum()


def find_outliers(frame, column):
    low, high = frame[column].quantile([0.25, 0.75])
    spread = high - low
    return frame[(frame[column] < low - 1.5 * spread) | (frame[column] > high + 1.5 * spread)]
''',
"analytics/clean.py":'''import pandas as pd


def fill_missing_ages(frame):
    frame["age"] = frame["age"].fillna(frame["age"].median())
    return frame


def drop_repeated(frame):
    return frame.drop_duplicates(subset=["email"], keep="last")
''',
"search/ranking.py":'''import math


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def split_passages(text, size=200, overlap=40):
    words = text.split()
    return [" ".join(words[i:i + size]) for i in range(0, len(words), size - overlap)]
''',
"search/graph.py":'''from collections import deque


def shortest_path(graph, start, goal):
    queue, seen = deque([(start, [start])]), {start}
    while queue:
        node, path = queue.popleft()
        if node == goal:
            return path
        for neighbour in graph[node]:
            if neighbour not in seen:
                seen.add(neighbour)
                queue.append((neighbour, path + [neighbour]))
''',
"jobs/mailer.py":'''def send_reminders(users, today, send):
    for user in users:
        if user.due == today and not user.unsubscribed:
            send(user.address, "Your plan ends today")


def parse_schedule(text):
    hour, minute = text.split(":")
    if not 0 <= int(hour) < 24:
        raise ValueError("Hour out of range")
    return int(hour), int(minute)
'''}
# (question, function). Half share words with the code and half describe it in other words.
QUESTIONS = [("What does cart_total return?","cart_total"),("Where is the discount applied?","cart_total"),("How do I put a product in the basket?","add_item"),
    ("How are two customers prevented from buying the same last piece?","reserve_stock"),("Which code cleans up reservations that expired?","release_expired"),
    ("How are passwords stored safely?","hash_password"),("How is a webhook checked for tampering?","verify_signature"),("What happens when the remote service is temporarily down?","fetch_with_retry"),
    ("Where is exponential backoff implemented?","fetch_with_retry"),("How is the oldest entry evicted?","RecentCache"),("How does find_outliers choose its limits?","find_outliers"),
    ("Where are sales summed per month?","monthly_revenue"),("Which step replaces empty values with the median?","fill_missing_ages"),("How are records with the same email removed?","drop_repeated"),
    ("How is similarity between two vectors calculated?","cosine"),("How are documents cut into overlapping chunks?","split_passages"),("Where is breadth-first search used?","shortest_path"),
    ("Who gets a notification on the last day?","send_reminders"),("How is the time of day validated?","parse_schedule"),("Which function uses a database transaction?","reserve_stock")]
