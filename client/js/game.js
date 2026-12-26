const WS_URL = `ws://${location.hostname}:8765`;
const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const roomId = params.get("room") || sessionStorage.getItem("roomId");
let ws, myId=null, latest=null, selected=new Set();
$("tableId").textContent = roomId || "----";
$("selfName").textContent = sessionStorage.getItem("playerName") || "あなた";

function connect(){
  ws=new WebSocket(WS_URL);
  ws.onopen=()=>{
    $("connectionStatus").textContent="● 接続済み";
    $("connectionStatus").classList.remove("offline");
    const pending = sessionStorage.getItem("pendingAction");
    if (pending) {
      const action = JSON.parse(pending);
      sessionStorage.removeItem("pendingAction");
      ws.send(JSON.stringify({...action, name:sessionStorage.getItem("playerName")||"Player"}));
    } else {
      ws.send(JSON.stringify({type:"join_room",room_id:roomId,name:sessionStorage.getItem("playerName")||"Player"}));
    }
  };
  ws.onmessage=ev=>{
    const m=JSON.parse(ev.data);
    if(m.type==="joined"){myId=m.player_id;return;}
    if(m.type==="state"){latest=m;render(m);}
    if(m.type==="error"){$("errorMessage").textContent=m.message;}
  };
  ws.onclose=()=>{$("connectionStatus").textContent="● 切断";$("connectionStatus").classList.add("offline");};
}
function send(data){if(ws&&ws.readyState===WebSocket.OPEN){$("errorMessage").textContent="";ws.send(JSON.stringify(data));}}
function cardHTML(c,back=false,selectable=false,selectedCard=false,index=0){
  if(back)return '<div class="playing-card back"></div>';
  const red=c.suit==="♥"||c.suit==="♦";
  return `<div class="playing-card ${red?"red":""} ${selectable?"selectable":""} ${selectedCard?"selected":""}" data-index="${index}">
    <span class="card-corner">${c.name}</span><span class="card-center">${c.suit}</span><span class="card-corner" style="transform:rotate(180deg)">${c.name}</span></div>`;
}
function renderCards(container,cards,hidden=false,selectable=false){
  container.innerHTML="";
  if(!cards){for(let i=0;i<5;i++)container.insertAdjacentHTML("beforeend",cardHTML(null,true));return;}
  cards.forEach((c,i)=>container.insertAdjacentHTML("beforeend",cardHTML(c,false,selectable,selected.has(i),i)));
  if(selectable)container.querySelectorAll(".playing-card").forEach(el=>el.onclick=()=>{
    const i=Number(el.dataset.index);
    if(selected.has(i))selected.delete(i);else if(selected.size<5)selected.add(i);
    render(latest);
  });
}
function render(s){
  $("tableId").textContent=s.room_id;
  $("pot").textContent=Number(s.pot).toLocaleString();
  $("phase").textContent=s.phase;
  $("tableMessage").textContent=s.message||"";
  const me=s.players.find(p=>p.id===s.my_id);
  const opp=s.players.find(p=>p.id!==s.my_id);
  if(me){$("selfName").textContent=me.name;$("selfChips").textContent=`${me.chips.toLocaleString()} chips`;$("selfBet").textContent=me.round_bet?`投入 ${me.round_bet}`:"";}
  if(opp){$("opponentName").textContent=opp.name;$("opponentChips").textContent=`${opp.chips.toLocaleString()} chips`;$("opponentBet").textContent=opp.round_bet?`投入 ${opp.round_bet}`:"";renderCards($("opponentCards"),opp.hand,true);}
  else{$("opponentName").textContent="対戦相手";$("opponentChips").textContent="接続待ち";renderCards($("opponentCards"),null,true);}
  const canDraw=s.phase==="DRAWING"&&me&&!me.draw_done;
  renderCards($("selfCards"),s.my_hand,false,canDraw);
  $("drawControls").classList.toggle("hidden",!canDraw);
  $("betControls").classList.toggle("hidden",!(s.can_act));
  $("resultControls").classList.toggle("hidden",s.phase!=="RESULT");
  $("turnText").textContent=s.can_act?"あなたのターン":s.phase==="DRAWING"?"カード交換中":"相手の操作を待っています";
  $("checkBtn").classList.toggle("hidden",s.current_bet>(me?.round_bet||0));
  $("callBtn").classList.toggle("hidden",s.current_bet<=(me?.round_bet||0));
  $("betBtn").classList.toggle("hidden",s.current_bet!==0);
  $("raiseBtn").classList.toggle("hidden",s.current_bet===0);
  if(s.last_result){
    const hands=(s.last_result.hands||[]).map(h=>`${h.name}: ${h.rank}`).join("<br>");
    $("resultText").innerHTML=`<strong>${escapeHTML(s.last_result.winner)} の勝利</strong><br>${escapeHTML(s.last_result.reason)} · ポット ${s.last_result.pot.toLocaleString()}<br>${hands}`;
  }
}
function escapeHTML(s){return String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
$("confirmDraw").onclick=()=>{send({type:"action",action:"draw",indexes:[...selected]});selected.clear();};
$("checkBtn").onclick=()=>send({type:"action",action:"check"});
$("callBtn").onclick=()=>send({type:"action",action:"call"});
$("betBtn").onclick=()=>send({type:"action",action:"bet",amount:Number($("betAmount").value)});
$("raiseBtn").onclick=()=>send({type:"action",action:"raise",amount:Number($("betAmount").value)});
$("allinBtn").onclick=()=>send({type:"action",action:"allin"});
$("foldBtn").onclick=()=>{if(confirm("フォールドしますか？"))send({type:"action",action:"fold"});};
$("nextRound").onclick=()=>send({type:"next_round"});
connect();
