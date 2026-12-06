"""Web nhắn tin (có gửi ảnh + thông báo). Chạy thử trên máy: python app.py  |  Trên hosting: dùng biến `application`."""
import hashlib, hmac, json, re, secrets, sqlite3, time
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs, quote
from wsgiref.simple_server import make_server, WSGIServer

INVITE_CODE = "quan9999@"          # mã mời cố định: chỉ người biết mã mới đăng ký được
BASE = Path(__file__).resolve().parent
DB = BASE / "chat.db"
UPLOAD_DIR = BASE / "uploads"    # thư mục lưu ảnh (tự tạo)
SESSION_SECONDS = 7 * 24 * 3600  # đăng nhập có hiệu lực 7 ngày
MAX_FAILS, LOCK_SECONDS = 5, 300 # sai 5 lần thì khóa 5 phút
MAX_IMAGE = 6 * 1024 * 1024      # ảnh tối đa 6 MB (trình duyệt đã tự nén trước khi gửi)
IMAGE_TYPES = {"jpg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}
IMG_NAME = re.compile(r"[0-9a-f]{32}\.(jpg|png|gif|webp)")
MAX_FILE = 20 * 1024 * 1024      # tệp đính kèm tối đa 20 MB (đổi ở đây và MAX_FILE_MB trong giao diện)
FILE_NAME = re.compile(r"[0-9a-f]{32}")

# Giao diện web
PAGE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TròChuyện</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:system-ui,sans-serif;height:100vh;height:100dvh;color:#17211f;background:#fff}
input,button{font:inherit;padding:10px 14px;border-radius:20px;border:1px solid #cfd9d7}
button{background:#0f8a78;color:#fff;border:0;cursor:pointer}
[hidden]{display:none!important}
#auth{max-width:320px;margin:15vh auto;padding:16px;display:flex;flex-direction:column;gap:10px}
#app{display:flex;height:100%}
aside{width:30%;max-width:280px;border-right:1px solid #dfe6e4;display:flex;flex-direction:column;padding:8px;gap:8px}
aside .ghost{background:#e3efed;color:#17211f;font-size:13px;padding:6px 10px}
#users{flex:1;overflow-y:auto}
#users button{display:flex;align-items:center;justify-content:space-between;gap:6px;width:100%;text-align:left;background:none;color:inherit;border-radius:8px}
#users button.active{background:#e3efed}
.nm{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.badge{flex:none;background:#e53935;color:#fff;border-radius:10px;font-size:12px;padding:1px 7px}
main{flex:1;display:flex;flex-direction:column;min-width:0}
main.drop{outline:3px dashed #0f8a78;outline-offset:-6px}
h2{padding:12px;border-bottom:1px solid #dfe6e4;font-size:18px}
#box{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:8px}
.msg{align-self:flex-start;max-width:75%;background:#f1f4f3;padding:8px 12px;border-radius:16px;white-space:pre-wrap;overflow-wrap:anywhere}
.msg.me{align-self:flex-end;background:#0f8a78;color:#fff}
.msg small{display:block;font-size:11px;opacity:.7}
.msg img{display:block;max-width:100%;max-height:320px;margin-top:4px;border-radius:10px;background:#dfe6e4;min-width:120px;min-height:80px;cursor:zoom-in}
.msg img.ld{min-width:0;min-height:0}
.msg.gone{background:none;border:1px dashed #b8c4c1;color:#7a8785;font-style:italic}
.rc{display:block;margin-top:2px;font-size:11px;opacity:.7;cursor:pointer;text-align:right}
.rc:hover{opacity:1;text-decoration:underline}
.fl{display:flex;align-items:center;gap:8px;margin-top:4px;padding:8px 10px;border-radius:10px;background:#0001;cursor:pointer;max-width:100%}
.msg.me .fl{background:#fff3}
.fl .ic{font-size:22px;flex:none}
.fl .fn{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:600;font-size:14px}
.fl small{opacity:.7}
.pv .chip{display:flex;align-items:center;gap:6px;height:64px;max-width:180px;padding:0 10px;border-radius:8px;background:#e3efed;font-size:13px}
.pv .chip span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#preview{display:flex;gap:10px;padding:8px 10px 0;overflow-x:auto}
.pv{position:relative;flex:none}
.pv img{display:block;height:64px;border-radius:8px}
.pv b{position:absolute;top:-6px;right:-6px;width:20px;height:20px;border-radius:50%;background:#333;color:#fff;font-size:12px;line-height:20px;text-align:center;cursor:pointer}
#form{display:flex;gap:8px;padding:10px;align-items:center}
#form .icon{cursor:pointer;font-size:22px;line-height:1;padding:4px}
#text{flex:1;min-width:0}
#error{color:#c0392b;text-align:center}
.chk{display:flex;align-items:center;gap:8px;font-size:14px;cursor:pointer}
.chk input{width:auto;padding:0;margin:0}
#toasts{position:fixed;top:10px;right:10px;z-index:20;display:flex;flex-direction:column;gap:8px;max-width:300px}
.toast{background:#17211f;color:#fff;padding:10px 14px;border-radius:12px;cursor:pointer;box-shadow:0 4px 12px #0004;overflow-wrap:anywhere}
.toast b{display:block;font-size:13px}
#lightbox{position:fixed;inset:0;z-index:30;background:#000d;display:flex;align-items:center;justify-content:center;cursor:zoom-out}
#lightbox img{max-width:95vw;max-height:95vh}
</style>
</head>
<body>
<form id="auth">
  <h1>TròChuyện</h1>
  <input id="name" placeholder="Tên đăng nhập" required>
  <input id="password" type="password" placeholder="Mật khẩu (từ 6 ký tự)" required>
  <input id="invite" placeholder="Mã mời (chỉ cần khi đăng ký)" autocomplete="off">
  <label class="chk"><input id="remInvite" type="checkbox"> Nhớ mã mời trên thiết bị này</label>
  <button value="login">Đăng nhập</button>
  <button value="register">Đăng ký</button>
  <p id="error"></p>
</form>
<div id="app" hidden>
  <aside>
    <b id="me"></b>
    <button id="bell" class="ghost" hidden>🔔 Bật thông báo trình duyệt</button>
    <button id="snd" class="ghost"></button>
    <div id="users"></div>
    <button id="logout">Đăng xuất</button>
  </aside>
  <main id="main">
    <h2 id="title"></h2>
    <div id="box"></div>
    <div id="preview" hidden></div>
    <form id="form">
      <label class="icon" title="Gửi ảnh">🖼️<input id="file" type="file" accept="image/*" multiple hidden></label>
      <label class="icon" title="Gửi tệp (tối đa 20 MB)">📎<input id="doc" type="file" multiple hidden></label>
      <input id="text" placeholder="Nhập tin nhắn..." maxlength="1000" autocomplete="off">
      <button>Gửi</button>
    </form>
  </main>
</div>
<div id="toasts"></div>
<div id="lightbox" hidden><img alt=""></div>
<script>
const $ = id => document.getElementById(id);
// sessionStorage: mỗi tab đăng nhập một tài khoản riêng
let token = sessionStorage.getItem("token"), me = sessionStorage.getItem("name");
let other = "", last = "", timer, pinned = true, sending = false, firstPoll = true, unreadMap = {};
const notified = {}, pending = [], blobs = new Map();
const MAX_PENDING = 5, MAX_SIDE = 1600, MAX_FILE_MB = 20;
const pref = {
  get(k){ try { return localStorage.getItem(k); } catch(e) { return null; } },
  set(k, v){ try { localStorage.setItem(k, v); } catch(e) {} },
  del(k){ try { localStorage.removeItem(k); } catch(e) {} }
};
let soundOn = pref.get("sound") !== "off";
// Nhớ mã mời: lưu trên thiết bị (localStorage) nếu người dùng tick; tự điền lại ở lần sau
const savedInvite = pref.get("invite");
if(savedInvite){ $("invite").value = savedInvite; $("remInvite").checked = true; }

async function api(path, body){
  const res = await fetch(path, {method: body ? "POST" : "GET", headers: {"X-Token": token || ""}, body: body && JSON.stringify(body)});
  const data = await res.json();
  if(!res.ok){ if(res.status === 401 && token) logout(); throw new Error(data.error); }
  return data;
}
function el(tag, text, cls){ const e = document.createElement(tag); e.textContent = text; if(cls) e.className = cls; return e; }
async function logout(){
  const t = token; token = null; sessionStorage.clear();
  if(t) await fetch("/api/logout", {method:"POST", headers:{"X-Token":t}}).catch(() => {});
  location.reload();
}
const visible = () => document.visibilityState === "visible" && document.hasFocus();
const scrollDown = () => { $("box").scrollTop = $("box").scrollHeight; };
$("box").onscroll = () => { const b = $("box"); pinned = b.scrollHeight - b.scrollTop - b.clientHeight < 150; };

// ---------- Ảnh ----------
// Ảnh cần đăng nhập mới xem được, nên tải bằng fetch kèm token rồi tạo blob URL
function imageUrl(name){
  if(!blobs.has(name)){
    blobs.set(name, fetch("/img/" + name, {headers: {"X-Token": token || ""}})
      .then(r => { if(!r.ok) throw new Error("img"); return r.blob(); })
      .then(b => URL.createObjectURL(b))
      .catch(e => { blobs.delete(name); throw e; }));
  }
  return blobs.get(name);
}
function zoom(src){ $("lightbox").firstElementChild.src = src; $("lightbox").hidden = false; }
$("lightbox").onclick = () => { $("lightbox").hidden = true; };
document.addEventListener("keydown", e => { if(e.key === "Escape") $("lightbox").hidden = true; });

// Thu nhỏ ảnh (tối đa 1600px, JPEG) trước khi gửi để nhanh và nhẹ; GIF giữ nguyên
async function prepare(file){
  if(file.type === "image/gif"){
    if(file.size > 5 * 1024 * 1024) throw new Error("Ảnh GIF quá lớn (tối đa 5 MB)");
    return file;
  }
  let bmp;
  try { bmp = await createImageBitmap(file); }
  catch(e) { throw new Error("Không đọc được ảnh " + (file.name || "")); }
  const k = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
  const c = document.createElement("canvas");
  c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
  const g = c.getContext("2d");
  g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);
  g.drawImage(bmp, 0, 0, c.width, c.height);
  if(bmp.close) bmp.close();
  const blob = await new Promise(r => c.toBlob(r, "image/jpeg", 0.82));
  if(!blob) throw new Error("Không xử lý được ảnh");
  return blob;
}
const fmtSize = n => n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(0) + " KB" : (n / 1048576).toFixed(1) + " MB";
async function addFiles(files){
  for(const f of files){
    if(pending.length >= MAX_PENDING){ alert("Tối đa " + MAX_PENDING + " tệp mỗi lần gửi"); break; }
    try {
      if(f.type.startsWith("image/")){      // ảnh: thu nhỏ rồi gửi như ảnh
        const blob = await prepare(f);
        pending.push({kind: "image", blob, url: URL.createObjectURL(blob)});
      } else {                              // tệp khác: gửi nguyên bản
        if(f.size > MAX_FILE_MB * 1024 * 1024) throw new Error("Tệp \"" + f.name + "\" quá lớn (tối đa " + MAX_FILE_MB + " MB)");
        if(f.size === 0) throw new Error("Tệp \"" + f.name + "\" rỗng");
        pending.push({kind: "file", blob: f, name: f.name || "tep", size: f.size});
      }
      renderPending();
    } catch(err) { alert(err.message); }
  }
}
function dropPending(p){ if(p.url) URL.revokeObjectURL(p.url); pending.splice(pending.indexOf(p), 1); }
function renderPending(){
  $("preview").hidden = !pending.length;
  $("preview").replaceChildren(...pending.map(p => {
    const w = document.createElement("div"); w.className = "pv";
    let thumb;
    if(p.kind === "image"){ thumb = document.createElement("img"); thumb.src = p.url; }
    else { thumb = document.createElement("div"); thumb.className = "chip"; thumb.append(el("i", "📎"), el("span", p.name + " (" + fmtSize(p.size) + ")")); }
    const x = el("b", "✕");
    x.onclick = () => { if(!sending){ dropPending(p); renderPending(); } };
    w.append(thumb, x);
    return w;
  }));
}
async function upload(p, to){
  const url = p.kind === "image"
    ? "/api/upload?to=" + encodeURIComponent(to)
    : "/api/upload-file?to=" + encodeURIComponent(to) + "&name=" + encodeURIComponent(p.name);
  const res = await fetch(url, {method: "POST", headers: {"X-Token": token || ""}, body: p.blob});
  const data = await res.json().catch(() => ({}));
  if(!res.ok){
    if(res.status === 401) logout();
    throw new Error(data.error || "Không gửi được (mã " + res.status + ")");
  }
}
$("file").onchange = e => { const f = [...e.target.files]; e.target.value = ""; addFiles(f); };
$("doc").onchange = e => { const f = [...e.target.files]; e.target.value = ""; addFiles(f); };
$("text").addEventListener("paste", e => {
  const f = [...(e.clipboardData ? e.clipboardData.files : [])];
  if(f.length){ e.preventDefault(); addFiles(f); }
});
const main = $("main");
main.addEventListener("dragover", e => { e.preventDefault(); main.classList.add("drop"); });
main.addEventListener("dragleave", e => { if(e.target === main) main.classList.remove("drop"); });
main.addEventListener("drop", e => { e.preventDefault(); main.classList.remove("drop"); addFiles([...e.dataTransfer.files]); });

// ---------- Thông báo ----------
let actx;
function audio(){
  try { actx = actx || new (window.AudioContext || window.webkitAudioContext)(); if(actx.state === "suspended") actx.resume(); }
  catch(e) { actx = null; }
  return actx;
}
document.addEventListener("click", audio, {once: true});   // trình duyệt chỉ cho phát âm sau khi người dùng bấm
function beep(){
  if(!soundOn) return;
  const a = audio(); if(!a) return;
  try {
    const o = a.createOscillator(), g = a.createGain(), t = a.currentTime;
    o.frequency.value = 880;
    g.gain.setValueAtTime(0.001, t);
    g.gain.exponentialRampToValueAtTime(0.2, t + 0.02);
    g.gain.exponentialRampToValueAtTime(0.001, t + 0.35);
    o.connect(g); g.connect(a.destination); o.start(t); o.stop(t + 0.4);
  } catch(e) {}
}
function toast(title, body, peer){
  const t = document.createElement("div"); t.className = "toast";
  t.append(el("b", title), el("span", body));
  t.onclick = () => { t.remove(); openChat(peer); };
  $("toasts").append(t);
  setTimeout(() => t.remove(), 6000);
}
function systemNotify(title, body, peer){
  if(!("Notification" in window) || Notification.permission !== "granted") return;
  try {
    const n = new Notification(title, {body, tag: "chat-" + peer});
    n.onclick = () => { window.focus(); openChat(peer); n.close(); };
  } catch(e) {}   // một số trình duyệt di động không cho tạo thông báo trực tiếp
}
function syncButtons(){
  $("bell").hidden = !("Notification" in window) || Notification.permission !== "default";
  $("snd").textContent = soundOn ? "🔊 Âm thanh: bật" : "🔇 Âm thanh: tắt";
}
$("bell").onclick = async () => { try { await Notification.requestPermission(); } catch(e) {} syncButtons(); };
$("snd").onclick = () => { soundOn = !soundOn; pref.set("sound", soundOn ? "on" : "off"); syncButtons(); beep(); };
function markRead(peer, id){ api("/api/read", {peer, id}).catch(() => {}); }

function handleUnread(list){
  const seen = visible();
  const counts = {};
  let total = 0, fresh = false;
  for(const u of list){
    const viewing = u.peer === other && seen;
    if(viewing) markRead(u.peer, u.id);
    else {
      counts[u.peer] = u.count; total += u.count;
      if(!firstPoll && u.id > (notified[u.peer] || 0)){
        const title = u.peer ? u.sender : "Phòng chung · " + u.sender;
        if(seen) toast(title, u.preview, u.peer); else systemNotify(title, u.preview, u.peer);
        fresh = true;
      }
    }
    notified[u.peer] = Math.max(notified[u.peer] || 0, u.id);
  }
  if(firstPoll && total) toast("Tin nhắn chưa đọc", "Bạn có " + total + " tin nhắn mới", other);
  if(fresh) beep();
  firstPoll = false;
  unreadMap = counts;
  document.title = (total ? "(" + (total > 99 ? "99+" : total) + ") " : "") + "TròChuyện";
}

// ---------- Hiển thị chat ----------
async function download(m){
  try {
    const r = await fetch("/file/" + m.file, {headers: {"X-Token": token || ""}});
    if(!r.ok) throw new Error("dl");
    const u = URL.createObjectURL(await r.blob());
    const a = document.createElement("a"); a.href = u; a.download = m.fname || "tep";
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(u), 10000);
  } catch(e) { alert("Không tải được tệp (có thể đã bị thu hồi)"); }
}
async function recall(id){
  if(!confirm("Thu hồi tin nhắn này? Mọi người sẽ không còn xem được nội dung.")) return;
  try { await api("/api/recall", {id}); last = ""; start(); }
  catch(err) { alert(err.message); }
}
function bubble(m){
  const d = document.createElement("div");
  d.className = "msg" + (m.sender === me ? " me" : "");
  d.append(el("small", m.sender + " · " + m.time.slice(5, 16)));
  if(m.recalled){
    d.classList.add("gone");
    d.append(el("div", m.sender === me ? "Bạn đã thu hồi một tin nhắn" : "Tin nhắn đã được thu hồi"));
    return d;
  }
  if(m.file){
    const f = document.createElement("div"); f.className = "fl"; f.title = "Bấm để tải về";
    const info = document.createElement("div"); info.style.minWidth = "0";
    info.append(el("div", m.fname, "fn"), el("small", fmtSize(m.fsize)));
    f.append(el("span", "📄", "ic"), info);
    f.onclick = () => download(m);
    d.append(f);
  }
  if(m.image){
    const img = document.createElement("img"); img.alt = "Ảnh";
    img.onload = () => { img.classList.add("ld"); if(pinned) scrollDown(); };
    img.onclick = () => zoom(img.src);
    imageUrl(m.image).then(u => { img.src = u; }).catch(() => img.replaceWith(el("em", "Không tải được ảnh")));
    d.append(img);
  }
  if(m.text) d.append(el("div", m.text));
  if(m.sender === me){
    const rc = el("span", "↩ Thu hồi", "rc");
    rc.onclick = () => recall(m.id);
    d.append(rc);
  }
  return d;
}
function openChat(peer){
  other = peer; last = ""; $("box").replaceChildren();
  start();
}
async function refresh(){
  const room = other;
  const [users, msgs, unread] = await Promise.all([
    api("/api/users"), api("/api/messages?with=" + encodeURIComponent(room)), api("/api/unread")]);
  if(room !== other) return;
  handleUnread(unread);
  $("users").replaceChildren(...["", ...users].map(u => {
    const b = document.createElement("button");
    b.append(el("span", u || "👥 Phòng chung", "nm"));
    if(unreadMap[u]) b.append(el("span", unreadMap[u] > 99 ? "99+" : String(unreadMap[u]), "badge"));
    if(u === other) b.className = "active";
    b.onclick = () => openChat(u);
    return b;
  }));
  $("title").textContent = other || "Phòng chung";
  const sig = JSON.stringify(msgs);
  if(sig === last) return;
  last = sig;
  $("box").replaceChildren(...msgs.map(bubble));
  pinned = true; scrollDown();
}
async function start(){
  clearTimeout(timer);
  $("auth").hidden = true; $("app").hidden = false;
  $("me").textContent = "Bạn: " + me;
  try { await refresh(); } catch(e) { console.error(e); }
  clearTimeout(timer);
  timer = setTimeout(start, 3000);   // tự cập nhật tin mới
}
$("auth").onsubmit = async e => {
  e.preventDefault();
  try {
    const r = await api("/api/" + e.submitter.value, {name: $("name").value, password: $("password").value, invite: $("invite").value});
    token = r.token; me = r.name;
    sessionStorage.setItem("token", token); sessionStorage.setItem("name", me);
    // chỉ lưu mã khi đăng ký thành công (lúc đó server đã xác nhận mã đúng); bỏ tick thì xóa mã đã lưu
    const inv = $("invite").value.trim();
    if(!$("remInvite").checked) pref.del("invite");
    else if(e.submitter.value === "register" && inv) pref.set("invite", inv);
    syncButtons(); start();
  } catch(err) { $("error").textContent = err.message; }
};
$("form").onsubmit = async e => {
  e.preventDefault();
  if(sending) return;
  const text = $("text").value.trim();
  if(!text && !pending.length) return;
  sending = true;
  const to = other;
  try {
    for(const p of pending.slice()){ await upload(p, to); dropPending(p); renderPending(); }
    if(text){ await api("/api/messages", {to, text}); $("text").value = ""; }
    start();
  } catch(err) { alert(err.message); }
  finally { sending = false; }
};
$("logout").onclick = logout;
document.addEventListener("visibilitychange", () => { if(token && visible()) start(); });
window.addEventListener("focus", () => { if(token) start(); });
syncButtons();
if(token) start();
</script>
</body>
</html>
"""

def query(sql, args=()):
    con = sqlite3.connect(DB, timeout=10)
    try:
        with con:
            return con.execute(sql, args).fetchall()
    finally:
        con.close()

def init_db():
    UPLOAD_DIR.mkdir(exist_ok=True)
    query("CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, salt BLOB, hash BLOB)")
    query("""CREATE TABLE IF NOT EXISTS messages(
        id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT, receiver TEXT, text TEXT,
        time TEXT DEFAULT (datetime('now','+7 hours')), image TEXT DEFAULT '')""")   # giờ Việt Nam
    have = [r[1] for r in query("PRAGMA table_info(messages)")]
    for col, decl in (("image", "TEXT DEFAULT ''"), ("file", "TEXT DEFAULT ''"), ("fname", "TEXT DEFAULT ''"),
                      ("fsize", "INTEGER DEFAULT 0"), ("recalled", "INTEGER DEFAULT 0")):   # nâng cấp DB cũ
        if col not in have:
            query(f"ALTER TABLE messages ADD COLUMN {col} {decl}")
    query("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, name TEXT, expires REAL)")
    query("CREATE TABLE IF NOT EXISTS fails(key TEXT, time REAL)")
    # reads: mỗi người đã đọc tới tin số mấy trong từng cuộc trò chuyện (peer='' là phòng chung)
    query("CREATE TABLE IF NOT EXISTS reads(name TEXT, peer TEXT, last_id INTEGER, PRIMARY KEY(name, peer))")
    if not query("SELECT 1 FROM reads LIMIT 1") and query("SELECT 1 FROM messages LIMIT 1"):
        top = query("SELECT MAX(id) FROM messages")[0][0]   # DB cũ: coi tin hiện có là đã đọc
        query("INSERT INTO reads SELECT name,'',? FROM users", (top,))
        query("INSERT INTO reads SELECT a.name,b.name,? FROM users a, users b WHERE a.name<>b.name", (top,))

def hash_pw(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)

def locked(key):
    query("DELETE FROM fails WHERE time<?", (time.time() - LOCK_SECONDS,))
    return query("SELECT COUNT(*) FROM fails WHERE key=?", (key,))[0][0] >= MAX_FAILS

def fail(key, message):
    query("INSERT INTO fails VALUES(?,?)", (key, time.time()))
    return 401, {"error": message}

def sniff(raw):
    """Nhận dạng loại ảnh theo nội dung thật của file, không tin phần đuôi/tên do người dùng gửi."""
    if raw[:3] == b"\xff\xd8\xff": return "jpg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n": return "png"
    if raw[:6] in (b"GIF87a", b"GIF89a"): return "gif"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP": return "webp"
    return None

def clean_name(name):
    """Tên tệp hiển thị: bỏ ký tự điều khiển và ký tự đường dẫn, giới hạn độ dài."""
    name = re.sub(r'[\x00-\x1f\x7f\\/:*?"<>|]', "_", name).strip(" .")
    return name[:100] or "tep"

def remove_upload(name):
    """Xóa tệp đã lưu trên đĩa (chỉ nhận đúng tên do server tạo)."""
    if name and (IMG_NAME.fullmatch(name) or FILE_NAME.fullmatch(name)):
        try:
            (UPLOAD_DIR / name).unlink()
        except OSError:
            pass

def unread(me):
    """Số tin chưa đọc của từng cuộc trò chuyện + tin mới nhất (để hiện thông báo)."""
    rows = query("""SELECT CASE WHEN m.receiver='' THEN '' ELSE m.sender END AS p, COUNT(*), MAX(m.id)
        FROM messages m
        WHERE m.sender<>?1 AND m.recalled=0 AND (m.receiver='' OR m.receiver=?1)
          AND m.id > COALESCE((SELECT r.last_id FROM reads r WHERE r.name=?1
                AND r.peer=CASE WHEN m.receiver='' THEN '' ELSE m.sender END), 0)
        GROUP BY p""", (me,))
    out = []
    for peer, count, top in rows:
        sender, text, image, fname = query("SELECT sender,text,image,fname FROM messages WHERE id=?", (top,))[0]
        preview = text[:80] if text else ("📷 Đã gửi một ảnh" if image else "📎 " + (fname or "Đã gửi một tệp")[:60])
        out.append({"peer": peer, "count": count, "id": top, "sender": sender, "preview": preview})
    return out

def handle(env):
    method, path = env["REQUEST_METHOD"], env.get("PATH_INFO", "/")
    token = env.get("HTTP_X_TOKEN", "")
    row = query("SELECT name FROM sessions WHERE token=? AND expires>?", (token, time.time()))
    me = row[0][0] if row else None
    expired = (401, {"error": "Vui lòng đăng nhập lại"})

    if method == "GET":
        if path == "/":
            return 200, PAGE
        if not me:
            return expired
        if path == "/api/users":
            return 200, [r[0] for r in query("SELECT name FROM users WHERE name<>? ORDER BY name", (me,))]
        if path == "/api/unread":
            return 200, unread(me)
        if path == "/api/messages":
            qs = env.get("QUERY_STRING", "")
            other = parse_qs(qs).get("with", [""])[0]
            if other:
                where, args = "(sender=? AND receiver=?) OR (sender=? AND receiver=?)", (me, other, other, me)
            else:
                where, args = "receiver=''", ()
            rows = query(f"SELECT id,sender,text,time,image,file,fname,fsize,recalled FROM (SELECT * FROM messages WHERE {where} ORDER BY id DESC LIMIT 200) ORDER BY id", args)
            return 200, [{"id": i, "sender": s, "text": t or "", "time": m, "image": g or "", "file": f or "",
                          "fname": fn or "", "fsize": fs or 0, "recalled": bool(rc)}
                         for i, s, t, m, g, f, fn, fs, rc in rows]
        if path.startswith("/img/"):
            name = path[5:]
            # chỉ người trong cuộc trò chuyện (hoặc phòng chung) mới xem được ảnh
            if not IMG_NAME.fullmatch(name) or not query(
                    "SELECT 1 FROM messages WHERE image=? AND (receiver='' OR sender=? OR receiver=?)", (name, me, me)):
                return 404, {"error": "Không tìm thấy"}
            try:
                raw = (UPLOAD_DIR / name).read_bytes()
            except OSError:
                return 404, {"error": "Không tìm thấy"}
            return 200, (raw, IMAGE_TYPES[name.rsplit(".", 1)[1]])
        if path.startswith("/file/"):
            name = path[6:]
            row = query("SELECT fname FROM messages WHERE file=? AND recalled=0 AND (receiver='' OR sender=? OR receiver=?)",
                        (name, me, me)) if FILE_NAME.fullmatch(name) else None
            if not row:
                return 404, {"error": "Không tìm thấy"}
            try:
                raw = (UPLOAD_DIR / name).read_bytes()
            except OSError:
                return 404, {"error": "Không tìm thấy"}
            return 200, (raw, "application/octet-stream", row[0][0] or "tep")   # luôn ép tải về, không cho trình duyệt mở/chạy
    if method != "POST":
        return 404, {"error": "Không tìm thấy"}

    if path == "/api/logout":
        query("DELETE FROM sessions WHERE token=?", (token,))
        return 200, {"ok": True}

    if path == "/api/upload":      # gửi ảnh: nội dung ảnh là body của request
        if not me:
            return expired
        try:
            size = int(env.get("CONTENT_LENGTH") or 0)
        except ValueError:
            size = 0
        if size <= 0:
            return 400, {"error": "Không có dữ liệu ảnh"}
        if size > MAX_IMAGE:
            return 413, {"error": "Ảnh quá lớn (tối đa 6 MB)"}
        raw = env["wsgi.input"].read(size)
        ext = sniff(raw)
        if not ext:
            return 400, {"error": "Chỉ nhận ảnh JPG, PNG, GIF hoặc WEBP"}
        to = parse_qs(env.get("QUERY_STRING", "")).get("to", [""])[0].strip()
        if to and not query("SELECT 1 FROM users WHERE name=?", (to,)):
            return 400, {"error": "Người nhận không tồn tại"}
        name = secrets.token_hex(16) + "." + ext
        (UPLOAD_DIR / name).write_bytes(raw)
        query("INSERT INTO messages(sender,receiver,text,image) VALUES(?,?,?,?)", (me, to, "", name))
        return 200, {"ok": True}

    if path == "/api/upload-file":  # gửi tệp bất kỳ: nội dung tệp là body, tên gốc nằm trong ?name=
        if not me:
            return expired
        try:
            size = int(env.get("CONTENT_LENGTH") or 0)
        except ValueError:
            size = 0
        if size <= 0:
            return 400, {"error": "Không có dữ liệu tệp"}
        if size > MAX_FILE:
            return 413, {"error": f"Tệp quá lớn (tối đa {MAX_FILE // 1024 // 1024} MB)"}
        qs = parse_qs(env.get("QUERY_STRING", ""))
        to = qs.get("to", [""])[0].strip()
        if to and not query("SELECT 1 FROM users WHERE name=?", (to,)):
            return 400, {"error": "Người nhận không tồn tại"}
        raw = env["wsgi.input"].read(size)
        name = secrets.token_hex(16)    # tên lưu trên đĩa là chuỗi ngẫu nhiên, không có đuôi
        (UPLOAD_DIR / name).write_bytes(raw)
        query("INSERT INTO messages(sender,receiver,text,file,fname,fsize) VALUES(?,?,?,?,?,?)",
              (me, to, "", name, clean_name(qs.get("name", [""])[0]), len(raw)))
        return 200, {"ok": True}

    try:
        size = int(env.get("CONTENT_LENGTH") or 0)
        if not 0 < size <= 10_000:
            raise ValueError
        data = json.loads(env["wsgi.input"].read(size))
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        return 400, {"error": "Dữ liệu không hợp lệ"}
    field = lambda k: str(data.get(k, "")).strip()

    if path in ("/api/register", "/api/login"):
        name, pw = field("name"), field("password")
        if not 2 <= len(name) <= 20 or not 6 <= len(pw) <= 100:
            return 400, {"error": "Tên 2-20 ký tự, mật khẩu từ 6 ký tự"}
        key = "register" if path == "/api/register" else "login:" + name
        if locked(key):
            return 429, {"error": "Sai quá nhiều lần, hãy thử lại sau 5 phút"}
        if path == "/api/register":
            if not hmac.compare_digest(field("invite").encode(), INVITE_CODE.encode()):
                return fail(key, "Sai mã mời")
            salt = secrets.token_bytes(16)
            try:
                query("INSERT INTO users VALUES(?,?,?)", (name, salt, hash_pw(pw, salt)))
            except sqlite3.IntegrityError:
                return 400, {"error": "Tên đã có người dùng"}
            # người mới không bị báo "chưa đọc" cho các tin cũ trong phòng chung
            query("INSERT OR IGNORE INTO reads SELECT ?,'',COALESCE(MAX(id),0) FROM messages", (name,))
        user = query("SELECT salt,hash FROM users WHERE name=?", (name,))
        if not user or not hmac.compare_digest(hash_pw(pw, user[0][0]), user[0][1]):
            return fail(key, "Sai tên hoặc mật khẩu")
        token = secrets.token_hex(32)
        query("DELETE FROM sessions WHERE expires<?", (time.time(),))
        query("INSERT INTO sessions VALUES(?,?,?)", (token, name, time.time() + SESSION_SECONDS))
        return 200, {"token": token, "name": name}

    if not me:
        return expired
    if path == "/api/messages":
        to, text = field("to"), field("text")
        if not text or len(text) > 1000:
            return 400, {"error": "Tin nhắn từ 1-1000 ký tự"}
        if to and not query("SELECT 1 FROM users WHERE name=?", (to,)):
            return 400, {"error": "Người nhận không tồn tại"}
        query("INSERT INTO messages(sender,receiver,text) VALUES(?,?,?)", (me, to, text))
        return 200, {"ok": True}
    if path == "/api/recall":      # thu hồi tin của chính mình: xóa nội dung + xóa ảnh/tệp trên đĩa
        try:
            mid = int(field("id"))
        except ValueError:
            return 400, {"error": "Dữ liệu không hợp lệ"}
        row = query("SELECT sender,image,file,recalled FROM messages WHERE id=?", (mid,))
        if not row:
            return 404, {"error": "Không tìm thấy tin nhắn"}
        sender, image, file, recalled = row[0]
        if sender != me:
            return 403, {"error": "Chỉ thu hồi được tin nhắn của chính bạn"}
        if not recalled:
            query("UPDATE messages SET text='',image='',file='',fname='',fsize=0,recalled=1 WHERE id=?", (mid,))
            remove_upload(image)
            remove_upload(file)
        return 200, {"ok": True}
    if path == "/api/read":        # đánh dấu đã đọc tới tin số `id` trong cuộc trò chuyện với `peer`
        try:
            mid = int(field("id"))
        except ValueError:
            return 400, {"error": "Dữ liệu không hợp lệ"}
        peer = field("peer")
        query("INSERT OR IGNORE INTO reads VALUES(?,?,0)", (me, peer))
        query("UPDATE reads SET last_id=MAX(last_id,?) WHERE name=? AND peer=?", (mid, me, peer))
        return 200, {"ok": True}
    return 404, {"error": "Không tìm thấy"}

def application(env, start_response):
    code, data = handle(env)
    extra = []
    if isinstance(data, tuple):                      # ảnh: (bytes, mime) | tệp: (bytes, mime, tên tệp)
        body, ctype = data[0], data[1]
        if len(data) == 3:
            extra.append(("Content-Disposition", "attachment; filename=\"tep\"; filename*=UTF-8''" + quote(data[2])))
    elif isinstance(data, str):                      # trang web
        body, ctype = data.encode("utf-8"), "text/html; charset=utf-8"
    else:
        body, ctype = json.dumps(data).encode("utf-8"), "application/json; charset=utf-8"
    names = {200: "OK", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
             413: "Payload Too Large", 429: "Too Many Requests"}
    start_response(f"{code} {names[code]}", [
        ("Content-Type", ctype),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        *extra,
        ("X-Frame-Options", "DENY"),
        ("Content-Security-Policy", "default-src 'self'; img-src 'self' blob: data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'"),
    ])
    return [body]

init_db()

class Server(ThreadingMixIn, WSGIServer):
    daemon_threads = True

if __name__ == "__main__":
    print("Mở trình duyệt: http://localhost:8000  (Ctrl+C để dừng)")
    make_server("127.0.0.1", 8000, application, server_class=Server).serve_forever()
