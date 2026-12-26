import asyncio
import json
import secrets
import string
import sys
from pathlib import Path

import websockets
from websockets.exceptions import ConnectionClosed

from deck import new_deck, deal, card_name
from poker import evaluate, hand_name, compare_hands

HOST = "0.0.0.0"
PORT = 8765
STARTING_CHIPS = 10000
SMALL_BLIND = 50
BIG_BLIND = 100

rooms = {}

def make_id():
    return "".join(secrets.choice(string.digits) for _ in range(4))

def public_room_list():
    return [
        {"id": r["id"], "players": len(r["players"]), "status": r["phase"],
         "private": r["private"]}
        for r in rooms.values()
        if not r["private"] and r["phase"] == "WAITING" and len(r["players"]) < 2
    ]

def send_json(ws, data):
    return ws.send(json.dumps(data, ensure_ascii=False))

async def safe_send(ws, data):
    try:
        await ws.send(json.dumps(data, ensure_ascii=False))
    except Exception:
        pass

def card_json(card):
    return {"rank": card[0], "suit": card[1], "name": card_name(card)}

def player_by_id(room, pid):
    return next((p for p in room["players"] if p["id"] == pid), None)

def current_player(room):
    return player_by_id(room, room.get("turn"))

def take_chips(player, amount):
    amount = max(0, min(int(amount), player["chips"]))
    player["chips"] -= amount
    player["round_bet"] += amount
    room_amount = amount
    return room_amount

def fresh_player(ws, name):
    return {
        "id": secrets.token_hex(8), "ws": ws,
        "name": (name or "Player")[:16],
        "chips": STARTING_CHIPS, "hand": [],
        "round_bet": 0, "folded": False, "all_in": False,
        "draw_done": False, "acted": False
    }

def reset_round_player(p):
    p["hand"] = []
    p["round_bet"] = 0
    p["folded"] = False
    p["all_in"] = False
    p["draw_done"] = False
    p["acted"] = False

def room_state(room, viewer=None):
    players = []
    for p in room["players"]:
        own = p["id"] == viewer
        players.append({
            "id": p["id"], "name": p["name"], "chips": p["chips"],
            "round_bet": p["round_bet"], "folded": p["folded"],
            "all_in": p["all_in"], "is_me": own,
            "hand": [card_json(c) for c in p["hand"]] if own or room["phase"] in ("SHOWDOWN", "RESULT") else None,
            "draw_done": p["draw_done"]
        })
    me = player_by_id(room, viewer) if viewer else None
    return {
        "type": "state", "room_id": room["id"], "private": room["private"],
        "phase": room["phase"], "players": players,
        "pot": room["pot"], "current_bet": room["current_bet"],
        "turn": room.get("turn"), "my_id": viewer,
        "my_hand": [card_json(c) for c in me["hand"]] if me else [],
        "message": room.get("message", ""),
        "small_blind": SMALL_BLIND, "big_blind": BIG_BLIND,
        "last_result": room.get("last_result"),
        "can_act": bool(me and room.get("turn") == viewer and room["phase"] in ("BETTING_1", "BETTING_2"))
    }

async def broadcast(room):
    for p in list(room["players"]):
        await safe_send(p["ws"], room_state(room, p["id"]))

async def broadcast_lobbies():
    payload = json.dumps({"type": "rooms", "rooms": public_room_list()}, ensure_ascii=False)
    for r in list(rooms.values()):
        for p in list(r["players"]):
            await safe_send(p["ws"], payload)

def next_active(room, after_id=None, require_action=True):
    ps = room["players"]
    if not ps:
        return None
    start = next((i for i,p in enumerate(ps) if p["id"] == after_id), -1)
    for offset in range(1, len(ps)+1):
        p = ps[(start + offset) % len(ps)]
        if not p["folded"] and not p["all_in"] and (not require_action or not p["acted"]):
            return p
    return None

def live_players(room):
    return [p for p in room["players"] if not p["folded"]]

def betting_complete(room):
    alive = live_players(room)
    if len(alive) <= 1:
        return True
    if all(p["all_in"] for p in alive):
        return True
    return all(p["acted"] and p["round_bet"] == room["current_bet"] for p in alive if not p["all_in"])

async def award_uncontested(room):
    winner = next((p for p in room["players"] if not p["folded"]), None)
    if winner:
        winner["chips"] += room["pot"]
        room["last_result"] = {"winner": winner["name"], "reason": "相手がフォールドしました", "pot": room["pot"]}
    room["pot"] = 0
    room["phase"] = "RESULT"
    room["turn"] = None
    room["message"] = "勝負が終了しました"

async def start_round(room):
    if len(room["players"]) != 2:
        room["phase"] = "WAITING"
        room["message"] = "2人揃うとゲームを開始できます"
        return
    if any(p["chips"] <= 0 for p in room["players"]):
        room["phase"] = "WAITING"
        room["message"] = "チップが0のプレイヤーがいます。新しいルームを作成してください"
        return
    room["deck"] = new_deck()
    room["pot"] = 0
    room["current_bet"] = BIG_BLIND
    room["last_result"] = None
    for p in room["players"]:
        reset_round_player(p)
        p["hand"] = deal(room["deck"], 5)

    # 2人戦：ディーラーがSB、もう一方がBB。ラウンドごとに交代。
    room["dealer_index"] = room.get("dealer_index", 0)
    sb = room["players"][room["dealer_index"]]
    bb = room["players"][1 - room["dealer_index"]]
    for p, amount in ((sb, SMALL_BLIND), (bb, BIG_BLIND)):
        paid = take_chips(p, amount)
        room["pot"] += paid
        if p["chips"] == 0:
            p["all_in"] = True
    sb["acted"] = False
    bb["acted"] = False
    room["phase"] = "BETTING_1"
    room["turn"] = sb["id"]
    room["message"] = f"{sb['name']} がスモールブラインド、{bb['name']} がビッグブラインドです"

async def finish_showdown(room):
    alive = live_players(room)
    if len(alive) == 1:
        await award_uncontested(room)
        return
    a, b = room["players"]
    result = compare_hands(a["hand"], b["hand"])
    if result > 0:
        winners = [a]
    elif result < 0:
        winners = [b]
    else:
        winners = [a, b]
    # 2人戦。両者の投入額が異なる場合の未対抗分は返却する。
    low = min(p["round_bet"] for p in room["players"])
    for p in room["players"]:
        excess = p["round_bet"] - low
        if excess > 0:
            p["chips"] += excess
            room["pot"] -= excess
    share = room["pot"] // len(winners)
    remainder = room["pot"] - share * len(winners)
    for p in winners:
        p["chips"] += share
    if remainder:
        winners[0]["chips"] += remainder
    room["last_result"] = {
        "winner": " / ".join(p["name"] for p in winners),
        "reason": "引き分け" if len(winners) == 2 else "ショーダウン",
        "pot": room["pot"],
        "hands": [{"name": p["name"], "hand": [card_json(c) for c in p["hand"]], "rank": hand_name(evaluate(p["hand"]))} for p in room["players"]]
    }
    room["phase"] = "RESULT"
    room["turn"] = None
    room["message"] = "ショーダウン終了"

async def advance_after_betting(room):
    if len(live_players(room)) == 1:
        await award_uncontested(room)
        return
    if room["phase"] == "BETTING_1":
        if all(p["all_in"] or p["folded"] for p in room["players"]):
            await finish_showdown(room)
            return
        room["phase"] = "DRAWING"
        room["turn"] = None
        room["message"] = "交換するカードを選択してください"
        for p in room["players"]:
            p["draw_done"] = p["folded"] or p["all_in"]
        return
    if room["phase"] == "BETTING_2":
        await finish_showdown(room)

async def handle_action(room, player, msg):
    phase = room["phase"]
    action = msg.get("action")
    if action == "draw":
        if phase != "DRAWING" or player["draw_done"]:
            return "今はカード交換できません"
        indexes = msg.get("indexes", [])
        if not isinstance(indexes, list) or len(indexes) > 5 or any(type(i) is not int or i < 0 or i > 4 for i in indexes):
            return "交換指定が不正です"
        indexes = sorted(set(indexes))
        for i in indexes:
            player["hand"][i] = room["deck"].pop()
        player["draw_done"] = True
        if all(p["draw_done"] for p in room["players"]):
            # 交換後は第2ベッティング用に各プレイヤーの投入額をリセットする。
            # 既にポットへ入ったチップは room["pot"] に残る。
            for p in room["players"]:
                p["round_bet"] = 0
                p["acted"] = p["folded"] or p["all_in"]
            eligible = [p for p in room["players"] if not p["folded"] and not p["all_in"]]
            if len(eligible) < 2:
                await finish_showdown(room)
            else:
                room["phase"] = "BETTING_2"
                room["turn"] = eligible[0]["id"]
                room["current_bet"] = 0
                room["message"] = "第2ベッティングを開始します"
        else:
            room["message"] = f"{player['name']} がカード交換を完了しました"
        return None

    if phase not in ("BETTING_1", "BETTING_2") or room.get("turn") != player["id"]:
        return "あなたのターンではありません"
    if player["folded"] or player["all_in"]:
        return "この操作はできません"

    to_call = max(0, room["current_bet"] - player["round_bet"])
    if action == "fold":
        player["folded"] = True
        await award_uncontested(room)
        return None
    if action == "check":
        if to_call != 0:
            return "ベットがあるためチェックできません"
        player["acted"] = True
    elif action in ("call", "bet", "raise", "allin"):
        if action == "call":
            amount = to_call
            if amount == 0:
                return "コールするベットがありません"
        elif action == "allin":
            amount = player["chips"]
        else:
            try:
                target = int(msg.get("amount", 0))
            except (TypeError, ValueError):
                return "金額が不正です"
            # amountは今回追加するチップ額
            if target <= 0:
                return "金額は1以上にしてください"
            amount = min(target, player["chips"])
            if action == "bet" and room["current_bet"] != 0:
                return "既にベットがあります。レイズを選んでください"
            if action == "raise" and room["current_bet"] == 0:
                return "まだベットがありません。ベットを選んでください"
            if action == "raise" and player["round_bet"] + amount <= room["current_bet"]:
                return "レイズ後の合計額が現在のベットを上回る必要があります"
            if action == "bet" and amount < BIG_BLIND and amount != player["chips"]:
                return f"最低ベットは{BIG_BLIND}です"
            if action == "raise" and amount < max(BIG_BLIND, room["current_bet"] - player["round_bet"] + BIG_BLIND) and amount != player["chips"]:
                return "レイズ額が小さすぎます"
        paid = take_chips(player, amount)
        room["pot"] += paid
        if player["chips"] == 0:
            player["all_in"] = True
        if player["round_bet"] > room["current_bet"]:
            room["current_bet"] = player["round_bet"]
            for p in room["players"]:
                if p["id"] != player["id"] and not p["folded"] and not p["all_in"]:
                    p["acted"] = False
        player["acted"] = True
    else:
        return "不明な操作です"

    if betting_complete(room):
        await advance_after_betting(room)
    else:
        nxt = next_active(room, player["id"], require_action=True)
        if nxt:
            room["turn"] = nxt["id"]
        else:
            # 相手がオールイン等でアクション不要なら次フェーズへ
            if room["phase"] == "BETTING_1":
                room["phase"] = "DRAWING"
                room["turn"] = None
                for p in room["players"]:
                    p["draw_done"] = p["folded"] or p["all_in"]
            else:
                await finish_showdown(room)
    return None

async def handler(ws):
    player = None
    room = None
    try:
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await safe_send(ws, {"type": "error", "message": "JSON形式が不正です"})
                continue
            if not isinstance(msg, dict):
                continue
            kind = msg.get("type")

            if kind == "list_rooms":
                await safe_send(ws, {"type": "rooms", "rooms": public_room_list()})
                continue

            if kind == "create_room":
                if player:
                    await safe_send(ws, {"type": "error", "message": "既にルームに参加しています"})
                    continue
                private = bool(msg.get("private", False))
                rid = make_id()
                while rid in rooms:
                    rid = make_id()
                room = {
                    "id": rid, "private": private, "players": [],
                    "phase": "WAITING", "pot": 0, "current_bet": 0,
                    "turn": None, "message": "対戦相手を待っています",
                    "dealer_index": 0, "last_result": None
                }
                rooms[rid] = room
                player = fresh_player(ws, msg.get("name"))
                room["players"].append(player)
                await safe_send(ws, {"type": "joined", "player_id": player["id"], "room_id": rid})
                await broadcast(room)
                await broadcast_lobbies()
                continue

            if kind == "join_room":
                if player:
                    await safe_send(ws, {"type": "error", "message": "既にルームに参加しています"})
                    continue
                rid = str(msg.get("room_id", ""))
                candidate = rooms.get(rid)
                if not candidate or len(candidate["players"]) >= 2 or candidate["phase"] != "WAITING":
                    await safe_send(ws, {"type": "error", "message": "ルームが見つからないか、満員です"})
                    continue
                room = candidate
                player = fresh_player(ws, msg.get("name"))
                room["players"].append(player)
                await safe_send(ws, {"type": "joined", "player_id": player["id"], "room_id": rid})
                await start_round(room)
                await broadcast(room)
                await broadcast_lobbies()
                continue

            if kind == "action":
                if not player or not room or player not in room["players"]:
                    await safe_send(ws, {"type": "error", "message": "先にルームへ参加してください"})
                    continue
                error = await handle_action(room, player, msg)
                if error:
                    await safe_send(ws, {"type": "error", "message": error})
                await broadcast(room)
                await broadcast_lobbies()
                continue

            if kind == "next_round":
                if not player or not room or room["phase"] != "RESULT" or len(room["players"]) != 2:
                    await safe_send(ws, {"type": "error", "message": "次のラウンドを開始できません"})
                    continue
                # どちらか一方のクリックで開始。二重開始を防ぐためフェーズを即時変更。
                room["dealer_index"] = 1 - room.get("dealer_index", 0)
                await start_round(room)
                await broadcast(room)
                continue

            if kind == "leave":
                break
    except ConnectionClosed:
        pass
    finally:
        if player and room and player in room["players"]:
            room["players"].remove(player)
            if room["players"]:
                room["phase"] = "WAITING"
                room["pot"] = 0
                room["turn"] = None
                room["message"] = "相手が切断しました。新しい対戦相手を待っています"
                await broadcast(room)
            else:
                rooms.pop(room["id"], None)
            await broadcast_lobbies()

async def main():
    print(f"Online Poker WebSocket server: ws://{HOST}:{PORT}")
    async with websockets.serve(handler, HOST, PORT, max_size=64 * 1024):
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())
