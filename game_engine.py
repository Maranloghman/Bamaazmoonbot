# -*- coding: utf-8 -*-
"""Game-first educational adventure generator for Bamaazmoonbot."""
import html
import json
import re


ALLOWED_TYPES = {"match", "order", "classify", "puzzle"}


def _clean(value, limit=500):
    return str(value or "").strip()[:limit]


def _grade_guidance(grade):
    label = _clean(grade, 80)
    if "اول" in label or "دوم" in label:
        return "پایه اول و دوم: واژه‌های ساده، جمله‌های کوتاه، فعالیت‌های عینی و بازی‌های دست‌ورزی؛ از انتزاع پرهیز کن."
    if "سوم" in label or "چهارم" in label:
        return "پایه سوم و چهارم: توضیح مرحله‌ای، مثال‌های روزمره و دسته‌بندی یا مرتب‌سازی قابل مشاهده."
    if "پنجم" in label or "ششم" in label:
        return "پایه پنجم و ششم: استدلال و مسئله‌های چندمرحله‌ای متناسب با کتاب، بدون ورود به مطالب متوسطه."
    return "زبان و پیچیدگی فعالیت را با پایه اعلام‌شده هماهنگ کن و از مطالب دوره متوسطه پرهیز کن."


def generate_game_package(grade, subject, chapter, source_text, call_ai, parse_json_safe):
    source = _clean(source_text, 6500)
    if not source:
        raise ValueError("متن منبع آموزشی بازی خالی است.")
    prompt = f"""تو طراح بازی آموزشی حرفه‌ای برای دانش‌آموزان {grade} هستی.
درس: {subject}
مبحث: {chapter}
راهنمای تناسب پایه: {_grade_guidance(grade)}

یک بازی ماجراجویی آموزشی واقعی بساز، نه آزمون و نه مجموعه سؤال.
بازی باید ۵ مرحله مستقل و پیوسته داشته باشد. هر مرحله یک مأموریت عملی و تعاملی است.
از محتوای منبع استفاده کن و هیچ مفهوم خارج از سطح کتاب نساز.
فعالیت‌ها باید متنوع باشند و تا حد امکان از این قالب‌ها استفاده کنند:
- match: وصل‌کردن جفت‌های مرتبط
- order: مرتب‌کردن مراحل/واژه‌ها/رویدادها
- classify: دسته‌بندی موارد در گروه درست
- puzzle: حل رمز یا معمای کوتاه با واردکردن پاسخ

قواعد مهم:
- هیچ مرحله‌ای را به سؤال چهارگزینه‌ای تبدیل نکن.
- متن‌ها کوتاه، روشن، کودک‌پسند و فارسی باشند.
- هر مرحله یک هدف آموزشی روشن و بازخورد تشویقی داشته باشد.
- داده‌ها باید پاسخ یکتا و قابل ارزیابی داشته باشند.
- در match دقیقاً ۳ تا ۵ جفت بساز.
- در order دقیقاً ۴ تا ۶ آیتم بساز و answer همان آیتم‌ها به ترتیب درست باشد.
- در classify دقیقاً ۲ یا ۳ دسته بساز؛ هر دسته ۲ تا ۴ مورد داشته باشد.
- در puzzle یک clue و یک answer کوتاه و دقیق بساز.
- عنوان داستانی و نام یک راهنمای خیالی جذاب انتخاب کن.

فقط JSON معتبر با این ساختار برگردان:
{{
 "story_title":"عنوان ماجراجویی",
 "guide":"نام راهنما",
 "intro":"داستان آغاز بازی در دو جمله",
 "missions":[
  {{"title":"نام مرحله","story":"متن کوتاه مأموریت","type":"match","instruction":"راهنمای انجام","pairs":[{{"left":"...","right":"..."}}],"success":"بازخورد موفقیت","hint":"راهنمایی کوتاه"}},
  {{"title":"...","story":"...","type":"order","instruction":"...","items":["..."],"answer":["..."],"success":"...","hint":"..."}},
  {{"title":"...","story":"...","type":"classify","instruction":"...","categories":[{{"name":"...","items":["..."]}}],"success":"...","hint":"..."}},
  {{"title":"...","story":"...","type":"puzzle","instruction":"...","clue":"...","answer":"...","success":"...","hint":"..."}},
  {{"title":"...","story":"...","type":"match","instruction":"...","pairs":[{{"left":"...","right":"..."}}],"success":"...","hint":"..."}}
 ]
}}
متن منبع:
{source}
"""
    raw = call_ai(prompt, json_mode=True)
    data = parse_json_safe(raw)
    if not isinstance(data, dict):
        raise ValueError("ساختار بازی تولیدشده معتبر نیست.")
    missions = data.get("missions")
    if not isinstance(missions, list) or len(missions) != 5:
        raise ValueError("بسته بازی باید دقیقاً ۵ مرحله داشته باشد.")
    clean_missions = []
    for mission in missions:
        if not isinstance(mission, dict):
            raise ValueError("ساختار یکی از مرحله‌ها معتبر نیست.")
        kind = _clean(mission.get("type"), 20).lower()
        if kind not in ALLOWED_TYPES:
            raise ValueError("نوع فعالیت یکی از مرحله‌ها پشتیبانی نمی‌شود.")
        item = {
            "title": _clean(mission.get("title"), 90),
            "story": _clean(mission.get("story"), 240),
            "type": kind,
            "instruction": _clean(mission.get("instruction"), 180),
            "success": _clean(mission.get("success"), 180) or "آفرین! مأموریت با موفقیت انجام شد.",
            "hint": _clean(mission.get("hint"), 180),
        }
        if not all(item[k] for k in ("title", "story", "instruction")):
            raise ValueError("اطلاعات یکی از مرحله‌ها ناقص است.")
        if kind == "match":
            pairs = mission.get("pairs")
            if not isinstance(pairs, list) or not 3 <= len(pairs) <= 5:
                raise ValueError("مرحله وصل‌کردنی باید ۳ تا ۵ جفت داشته باشد.")
            item["pairs"] = [{"left": _clean(p.get("left"), 100), "right": _clean(p.get("right"), 100)}
                             for p in pairs if isinstance(p, dict)]
            if len(item["pairs"]) != len(pairs) or any(not p["left"] or not p["right"] for p in item["pairs"]):
                raise ValueError("جفت‌های مرحله وصل‌کردنی ناقص‌اند.")
            if (len({p["left"] for p in item["pairs"]}) != len(item["pairs"])
                    or len({p["right"] for p in item["pairs"]}) != len(item["pairs"])):
                raise ValueError("عبارت‌های هر ستون در مرحله وصل‌کردنی باید یکتا باشند.")
        elif kind == "order":
            items, answer = mission.get("items"), mission.get("answer")
            if not isinstance(items, list) or not isinstance(answer, list) or not 4 <= len(items) <= 6 or len(items) != len(answer):
                raise ValueError("مرحله مرتب‌سازی ساختار درستی ندارد.")
            item["items"] = [_clean(x, 100) for x in items]
            item["answer"] = [_clean(x, 100) for x in answer]
            if (any(not value for value in item["items"] + item["answer"])
                    or sorted(item["items"]) != sorted(item["answer"])
                    or len(set(item["items"])) != len(item["items"])):
                raise ValueError("پاسخ مرحله مرتب‌سازی با آیتم‌ها سازگار نیست.")
        elif kind == "classify":
            cats = mission.get("categories")
            if not isinstance(cats, list) or not 2 <= len(cats) <= 3:
                raise ValueError("مرحله دسته‌بندی باید ۲ یا ۳ دسته داشته باشد.")
            item["categories"] = []
            all_items = []
            for cat in cats:
                if not isinstance(cat, dict) or not _clean(cat.get("name")) or not isinstance(cat.get("items"), list):
                    raise ValueError("اطلاعات دسته‌بندی ناقص است.")
                vals = [_clean(x, 100) for x in cat["items"]]
                if not 2 <= len(vals) <= 4 or any(not x for x in vals):
                    raise ValueError("تعداد موارد هر دسته باید بین ۲ تا ۴ باشد.")
                all_items.extend(vals)
                item["categories"].append({"name": _clean(cat["name"], 70), "items": vals})
            category_names = [category["name"] for category in item["categories"]]
            if len(set(category_names)) != len(category_names):
                raise ValueError("نام دسته‌های بازی باید یکتا باشد.")
            if len(set(all_items)) != len(all_items):
                raise ValueError("موارد دسته‌بندی نباید تکراری باشند.")
        else:
            clue, answer = _clean(mission.get("clue"), 300), _clean(mission.get("answer"), 100)
            if not clue or not answer:
                raise ValueError("معمای مرحله پاسخ یا راهنما ندارد.")
            item.update({"clue": clue, "answer": answer})
        clean_missions.append(item)
    if len({mission["type"] for mission in clean_missions}) < 3:
        raise ValueError("بازی باید دست‌کم از ۳ نوع فعالیت متفاوت تشکیل شود.")
    return {
        "story_title": _clean(data.get("story_title"), 100) or "ماجراجویی دانایی",
        "guide": _clean(data.get("guide"), 50) or "همراه دانا",
        "intro": _clean(data.get("intro"), 300) or "برای کشف گنج دانایی، مأموریت‌ها را کامل کن.",
        "missions": clean_missions,
    }


def create_game_html(out_path, grade_label, subject_label, chapter, game):
    payload = json.dumps(game, ensure_ascii=False).replace("</", "<\\/")
    title = html.escape(f"{subject_label} | {grade_label} | {chapter}")
    page = r'''<!doctype html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#172554"><title>__TITLE__</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=Vazirmatn:wght@400;500;600;700;800;900&display=swap');
:root{--navy:#172554;--blue:#2563eb;--cyan:#06b6d4;--gold:#fbbf24;--ink:#172554;--muted:#64748b;--paper:#fff;--line:#dbeafe;--green:#059669;--rose:#e11d48}
*{box-sizing:border-box}body{margin:0;min-height:100vh;font-family:Vazirmatn,Tahoma,sans-serif;color:var(--ink);background:radial-gradient(circle at 10% 5%,#dbeafe 0,transparent 28%),radial-gradient(circle at 90% 20%,#cffafe 0,transparent 25%),linear-gradient(145deg,#eff6ff,#f8fafc 55%,#ecfeff);padding:18px}
button,input{font:inherit}.shell{max-width:760px;margin:auto}.hero{position:relative;overflow:hidden;padding:24px;border-radius:26px;color:white;background:linear-gradient(125deg,#172554,#1d4ed8 62%,#0891b2);box-shadow:0 18px 45px #1e3a8a30}.hero:after{content:"✦";position:absolute;left:25px;top:8px;font-size:90px;color:#ffffff20}.eyebrow{font-size:12px;color:#bfdbfe;font-weight:800}.hero h1{font-size:clamp(22px,5vw,32px);margin:7px 0}.hero p{color:#dbeafe;margin:0;max-width:570px}.guide{display:inline-flex;margin-top:16px;padding:7px 13px;border:1px solid #ffffff50;border-radius:30px;background:#ffffff18;font-size:13px}.panel{margin-top:16px;padding:22px;border:1px solid #dbeafe;border-radius:23px;background:#ffffffed;box-shadow:0 10px 28px #1e3a8a0d}.intro{text-align:center}.mascot{font-size:58px}.intro h2{margin:5px 0 8px}.muted{color:var(--muted);line-height:1.9}.primary{border:0;border-radius:15px;padding:13px 22px;color:white;font-weight:800;background:linear-gradient(110deg,#2563eb,#0891b2);box-shadow:0 8px 18px #2563eb30;cursor:pointer}.primary:disabled{opacity:.5}.wide{width:100%;margin-top:15px}.hud{display:flex;justify-content:space-between;gap:8px;align-items:center;margin-bottom:12px;flex-wrap:wrap}.chip{padding:7px 12px;border-radius:30px;background:#eff6ff;color:#1d4ed8;font-size:13px;font-weight:800}.progress{height:10px;background:#e2e8f0;border-radius:20px;overflow:hidden;margin:12px 0 20px}.progress span{display:block;height:100%;width:0;background:linear-gradient(90deg,#2563eb,#06b6d4,#fbbf24);transition:width .35s}.mission-title{font-size:23px;margin:0 0 6px}.story{background:#f0f9ff;border-right:4px solid #06b6d4;border-radius:13px;padding:12px 14px;line-height:1.9;margin:14px 0}.instruction{font-weight:800;margin:16px 0}.work{display:grid;gap:10px}.tile{border:1.5px solid #bfdbfe;background:#f8fbff;color:#1e3a8a;border-radius:14px;padding:13px;text-align:center;cursor:pointer;font-weight:700;min-height:52px}.tile.selected{border-color:#2563eb;background:#dbeafe;box-shadow:0 0 0 3px #2563eb18}.tile.done{background:#dcfce7;border-color:#86efac;color:#166534}.tile:disabled{cursor:default}.columns{display:grid;grid-template-columns:1fr 1fr;gap:10px}.categories{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}.category{border:2px dashed #93c5fd;border-radius:15px;padding:12px;background:#eff6ff;min-height:100px}.category h3{margin:0 0 8px;font-size:15px;color:#1d4ed8}.category button{display:block;width:100%;margin:5px 0}.answer-input{width:100%;border:1.5px solid #bfdbfe;border-radius:14px;padding:14px;text-align:center;outline:none}.answer-input:focus{border-color:#2563eb;box-shadow:0 0 0 3px #2563eb18}.feedback{display:none;margin-top:15px;padding:13px;border-radius:14px;line-height:1.9}.feedback.show{display:block}.feedback.good{background:#ecfdf5;color:#065f46}.feedback.retry{background:#fff7ed;color:#9a3412}.hint{border:0;background:none;color:#2563eb;text-decoration:underline;cursor:pointer;margin-top:12px}.hidden{display:none!important}.stars{font-size:25px;letter-spacing:5px;color:#d97706}.final{text-align:center}.final .mascot{font-size:72px}.score{font-size:38px;font-weight:900;color:#1d4ed8;margin:8px}.mission-list{display:grid;gap:8px;text-align:right;margin:18px 0}.mission-list div{background:#f1f5f9;padding:10px 12px;border-radius:12px}.small{font-size:12px;color:#64748b}button:focus-visible,input:focus-visible{outline:3px solid #f59e0b;outline-offset:3px}@media(prefers-reduced-motion:reduce){*,*::before,*::after{scroll-behavior:auto!important;transition:none!important;animation:none!important}}
@media(max-width:520px){body{padding:10px}.hero{padding:20px}.panel{padding:16px}.columns{grid-template-columns:1fr}.mission-title{font-size:20px}}
</style></head><body><main class="shell">
<header class="hero"><div class="eyebrow">BA MA AZMOON • بازی یادگیری</div><h1 id="gameTitle"></h1><p id="gameIntro"></p><span class="guide" id="guide"></span></header>
<section id="welcome" class="panel intro"><div class="mascot">🧭</div><h2>گنج دانایی منتظر توست!</h2><p class="muted">در پنج مأموریت متفاوت پیش برو، مهارت‌هایت را به کار بگیر و نشان قهرمان دانایی را به دست بیاور.</p><button class="primary wide" onclick="begin()">شروع ماجراجویی ✨</button></section>
<section id="play" class="panel hidden"><div class="hud"><span class="chip" id="stage" aria-live="polite"></span><span class="chip" id="points">⭐ ۰ امتیاز</span></div><div class="progress" role="progressbar" aria-label="پیشرفت مأموریت‌ها" aria-valuemin="0" aria-valuemax="5" aria-valuenow="0"><span id="bar"></span></div><h2 class="mission-title" id="missionTitle" tabindex="-1"></h2><div class="story" id="story"></div><div class="instruction" id="instruction"></div><div id="work" class="work"></div><button id="check" class="primary wide hidden" onclick="checkTask()">بررسی مأموریت</button><button id="hint" class="hint" onclick="showHint()">💡 راهنمایی می‌خواهم</button><div id="feedback" class="feedback" role="status" aria-live="polite" aria-atomic="true"></div><button id="next" class="primary wide hidden" onclick="advance()">رفتن به مرحله بعد ←</button></section>
<section id="finish" class="panel final hidden"><div class="mascot">🏆</div><h2 id="finishTitle" tabindex="-1">قهرمان ماجراجویی شدی!</h2><div class="stars">★★★★★</div><div class="score" id="finalScore"></div><p class="muted" id="finalText"></p><div class="mission-list" id="summary"></div><button class="primary wide" onclick="location.reload()">بازی دوباره 🔄</button></section>
</main>
<script>
const GAME=__DATA__;let index=0,score=0,selection=null,solved=false,taskState={};
const fa=n=>String(n).replace(/[0-9]/g,d=>"۰۱۲۳۴۵۶۷۸۹"[d]);
const norm=s=>String(s||"").trim().toLowerCase().replace(/[يى]/g,"ی").replace(/ك/g,"ک").replace(/[\s‌]+/g,"");
document.getElementById("gameTitle").textContent=GAME.story_title;
document.getElementById("gameIntro").textContent=GAME.intro;
document.getElementById("guide").textContent="🧙 راهنمای تو: "+GAME.guide;
function begin(){document.getElementById("welcome").classList.add("hidden");document.getElementById("play").classList.remove("hidden");render();document.getElementById("missionTitle").focus();}
function render(){solved=false;selection=null;taskState={};const m=GAME.missions[index];document.getElementById("stage").textContent="مرحله "+fa(index+1)+" از "+fa(GAME.missions.length);document.getElementById("points").textContent="⭐ "+fa(score)+" امتیاز";document.getElementById("bar").style.width=(index/GAME.missions.length*100)+"%";document.querySelector(".progress").setAttribute("aria-valuenow",String(index));document.getElementById("missionTitle").textContent=m.title;document.getElementById("story").textContent=m.story;document.getElementById("instruction").textContent=m.instruction;document.getElementById("feedback").className="feedback";document.getElementById("feedback").textContent="";document.getElementById("next").classList.add("hidden");document.getElementById("check").classList.add("hidden");const w=document.getElementById("work");w.innerHTML="";
if(m.type==="match")drawMatch(m,w);else if(m.type==="order")drawOrder(m,w);else if(m.type==="classify")drawClassify(m,w);else drawPuzzle(m,w);document.getElementById("missionTitle").focus();
}
function drawMatch(m,w){const cols=document.createElement("div");cols.className="columns";const left=document.createElement("div"),right=document.createElement("div");left.className=right.className="work";taskState.matches={};taskState.used=[];const a=m.pairs.map((p,i)=>({...p,id:i}));const b=[...a].sort(()=>Math.random()-.5);a.forEach(p=>{const x=tile(p.left,()=>pickMatch("l",p.id,x));left.appendChild(x);});b.forEach(p=>{const x=tile(p.right,()=>pickMatch("r",p.id,x));right.appendChild(x);});cols.append(left,right);w.appendChild(cols);}
function tile(label,fn){const b=document.createElement("button");b.className="tile";b.textContent=label;b.onclick=fn;return b;}
function pickMatch(side,id,el){if(solved||el.disabled)return;if(selection&&selection.side!==side){const first=selection;const ok=first.id===id;if(ok){first.el.classList.add("done");el.classList.add("done");first.el.disabled=el.disabled=true;taskState.matches[id]=true;}else{first.el.classList.remove("selected");el.classList.add("selected");selection={side,id,el};const feedback=document.getElementById("feedback");feedback.className="feedback show retry";feedback.textContent="این دو مورد با هم جور نیستند؛ دوباره تلاش کن.";return;}selection=null;if(Object.keys(taskState.matches).length===GAME.missions[index].pairs.length)complete(true);}else{if(selection)selection.el.classList.remove("selected");selection={side,id,el};el.classList.add("selected");}}
function drawOrder(m,w){taskState.order=[];const shuffled=[...m.items].sort(()=>Math.random()-.5);const note=document.createElement("div");note.className="small";note.textContent="روی موارد به ترتیب درست بزن:";w.appendChild(note);const pool=document.createElement("div");pool.className="work";const chosen=document.createElement("div");chosen.className="work";chosen.id="chosen";const reset= document.createElement("button");reset.className="hint";reset.textContent="↺ پاک کردن ترتیب و تلاش دوباره";reset.onclick=()=>{if(solved)return;taskState.order=[];chosen.innerHTML="";pool.querySelectorAll("button").forEach(button=>{button.disabled=false;button.classList.remove("done")});document.getElementById("check").classList.add("hidden");const feedback=document.getElementById("feedback");feedback.className="feedback";feedback.textContent="";};shuffled.forEach(v=>{const b=tile(v,()=>{if(solved||b.disabled)return;taskState.order.push(v);b.disabled=true;b.classList.add("done");const n=document.createElement("div");n.className="tile done";n.textContent=fa(taskState.order.length)+" ـ "+v;chosen.appendChild(n);if(taskState.order.length===m.items.length)document.getElementById("check").classList.remove("hidden");});pool.appendChild(b);});w.append(pool,chosen,reset);}
function drawClassify(m,w){taskState.placed={};taskState.itemButtons={};const items=m.categories.flatMap((c,i)=>c.items.map(v=>({v,cat:i}))).sort(()=>Math.random()-.5);const pool=document.createElement("div");pool.className="categories";items.forEach((it,i)=>{const b=tile(it.v,()=>{if(solved)return;selection={item:it,el:b};document.querySelectorAll(".tile.selected").forEach(x=>x.classList.remove("selected"));b.classList.add("selected");});pool.appendChild(b);taskState.itemButtons[it.v]=b;});w.appendChild(pool);const cats=document.createElement("div");cats.className="categories";m.categories.forEach((c,i)=>{const box=document.createElement("div");box.className="category";const h=document.createElement("h3");h.textContent=c.name;box.appendChild(h);const b=tile("قرار دادن اینجا",()=>{if(!selection||solved)return;const it=selection.item;if(it.cat===i){taskState.placed[it.v]=true;const label=document.createElement("div");label.className="small";label.textContent="✓ "+it.v;box.appendChild(label);selection.el.disabled=true;selection.el.classList.add("done");selection=null;if(Object.keys(taskState.placed).length===items.length)complete(true);}else{box.style.borderColor="#fb7185";const feedback=document.getElementById("feedback");feedback.className="feedback show retry";feedback.textContent="این مورد در این دسته قرار نمی‌گیرد؛ دسته دیگری را امتحان کن.";setTimeout(()=>box.style.borderColor="#93c5fd",500);}});box.appendChild(b);cats.appendChild(box);});w.appendChild(cats);}
function drawPuzzle(m,w){const clue=document.createElement("div");clue.className="story";clue.textContent=m.clue;const input=document.createElement("input");input.className="answer-input";input.placeholder="پاسخ رمز را بنویس...";input.id="puzzleAnswer";w.append(clue,input);document.getElementById("check").classList.remove("hidden");}
function checkTask(){if(solved)return;const m=GAME.missions[index];let ok=false;if(m.type==="order")ok=taskState.order.length===m.answer.length&&taskState.order.every((v,i)=>norm(v)===norm(m.answer[i]));else if(m.type==="puzzle")ok=norm(document.getElementById("puzzleAnswer").value)===norm(m.answer);if(ok)complete(true);else{const f=document.getElementById("feedback");f.className="feedback show retry";f.textContent="هنوز درست نشده؛ یک بار دیگر تلاش کن یا از راهنمایی کمک بگیر."}}
function complete(ok){if(solved)return;solved=true;score+=20;document.getElementById("points").textContent="⭐ "+fa(score)+" امتیاز";const f=document.getElementById("feedback");f.className="feedback show good";f.textContent="🌟 "+GAME.missions[index].success+"  +۲۰ امتیاز";document.getElementById("check").classList.add("hidden");document.getElementById("hint").classList.add("hidden");document.getElementById("next").classList.remove("hidden");}
function showHint(){const m=GAME.missions[index],f=document.getElementById("feedback");f.className="feedback show";f.textContent="💡 "+m.hint;}
function advance(){index++;document.getElementById("hint").classList.remove("hidden");if(index<GAME.missions.length)render();else finish();}
function finish(){document.getElementById("play").classList.add("hidden");document.getElementById("finish").classList.remove("hidden");document.getElementById("bar").style.width="100%";document.querySelector(".progress").setAttribute("aria-valuenow",String(GAME.missions.length));document.getElementById("finalScore").textContent=fa(score)+" از "+fa(GAME.missions.length*20)+" امتیاز";document.getElementById("finalText").textContent="پنج مأموریت را پشت سر گذاشتی؛ آفرین به تلاش و پشتکارت!";const s=document.getElementById("summary");GAME.missions.forEach((m,i)=>{const d=document.createElement("div");d.textContent="🏅 مرحله "+fa(i+1)+" ـ "+m.title;s.appendChild(d);});document.getElementById("finishTitle").focus();}
</script></body></html>'''
    page = page.replace("__TITLE__", title).replace("__DATA__", payload)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(page)
    return out_path
