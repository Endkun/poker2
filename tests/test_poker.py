import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from poker import evaluate, hand_name, compare_hands

def c(rank, suit="♠"): return (rank, suit)

def test_categories():
    assert hand_name(evaluate([c(14,"♠"),c(13,"♠"),c(12,"♠"),c(11,"♠"),c(10,"♠")])) == "ストレートフラッシュ"
    assert hand_name(evaluate([c(9,"♠"),c(9,"♥"),c(9,"♦"),c(9,"♣"),c(2,"♠")])) == "フォーカード"
    assert hand_name(evaluate([c(8,"♠"),c(8,"♥"),c(8,"♦"),c(2,"♣"),c(2,"♠")])) == "フルハウス"
    assert hand_name(evaluate([c(2,"♠"),c(5,"♠"),c(8,"♠"),c(11,"♠"),c(13,"♠")])) == "フラッシュ"
    assert hand_name(evaluate([c(14,"♠"),c(2,"♥"),c(3,"♦"),c(4,"♣"),c(5,"♠")])) == "ストレート"

def test_comparison():
    pair = [c(14,"♠"),c(14,"♥"),c(9,"♦"),c(7,"♣"),c(2,"♠")]
    two_pair = [c(13,"♠"),c(13,"♥"),c(8,"♦"),c(8,"♣"),c(2,"♠")]
    assert compare_hands(two_pair, pair) > 0

if __name__ == "__main__":
    test_categories()
    test_comparison()
    print("Poker tests passed")
