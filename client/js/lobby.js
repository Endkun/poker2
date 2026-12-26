const WS_URL = `ws://${location.hostname}:8765`;
let ws;
let joined = false;
const $ = id => document.getElementById(id);
function connect() {
  ws = new WebSocket(WS_URL);
  ws.onopen = () => { $("lobbyMessage").textContent = "サーバーに接続しました"; ws.send(JSON.stringify({type:"list_rooms"})); };
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.type === "rooms") renderRooms(m.rooms);
    if (m.type === "joined") {
      joined = true;
      sessionStorage.setItem("playerName", $("playerName").value.trim() || "Player");
      sessionStorage.setItem("roomId", m.room_id);
      sessionStorage.setItem("playerId", m.player_id);
      location.href = `game.html?room=${encodeURIComponent(m.room_id)}`;
    }
    if (m.type === "error") showMessage(m.message, true);
  };
  ws.onclose = () => { $("lobbyMessage").textContent = "サーバーに接続できません。start.batを確認してください。"; $("lobbyMessage").classList.add("error"); };
}
function showMessage(t, error=false) { $("lobbyMessage").textContent=t; $("lobbyMessage").classList.toggle("error",error); }
function send(data) { if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(data)); else showMessage("サーバーに接続されていません",true); }
function name() { return $("playerName").value.trim() || "Player"; }
function renderRooms(rooms) {
  const el=$("roomList");
  if (!rooms.length) { el.innerHTML='<p class="muted">現在、公開ルームはありません。</p>'; return; }
  el.innerHTML="";
  rooms.forEach(r=>{
    const row=document.createElement("div"); row.className="room-row";
    const info=document.createElement("div");
    const title=document.createElement("strong"); title.textContent=`TABLE ${r.id}`;
    const sub=document.createElement("div"); sub.className="muted"; sub.textContent=`参加人数 ${r.players}/2`;
    info.append(title,sub);
    const btn=document.createElement("button"); btn.className="outline-button"; btn.textContent="参加";
    btn.onclick=()=>enterGame({type:"join_room",room_id:r.id});
    row.append(info,btn); el.append(row);
  });
}
function enterGame(action) {
  sessionStorage.setItem("playerName", name());
  sessionStorage.setItem("pendingAction", JSON.stringify(action));
  location.href = "game.html";
}
$("createPublic").onclick=()=>enterGame({type:"create_room",private:false});
$("createPrivate").onclick=()=>enterGame({type:"create_room",private:true});
$("joinRoom").onclick=()=>enterGame({type:"join_room",room_id:$("roomId").value.trim()});
$("refreshRooms").onclick=()=>send({type:"list_rooms"});
connect();
