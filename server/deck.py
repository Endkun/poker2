import random

SUITS = ["♠", "♥", "♦", "♣"]
RANKS = list(range(2, 15))
RANK_NAMES = {11: "J", 12: "Q", 13: "K", 14: "A"}

def card_name(card):
    rank, suit = card
    return f"{RANK_NAMES.get(rank, rank)}{suit}"

def new_deck():
    deck = [(rank, suit) for suit in SUITS for rank in RANKS]
    random.shuffle(deck)
    return deck

def deal(deck, count=5):
    if count < 0 or count > len(deck):
        raise ValueError("配布枚数が不正です")
    return [deck.pop() for _ in range(count)]
